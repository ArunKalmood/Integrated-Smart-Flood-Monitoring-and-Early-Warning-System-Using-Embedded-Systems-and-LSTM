"""
Tests for backend/services/sms_alerts.py.

What is tested
--------------
Unit-level (pure Python, no HTTP):

 1.  _valid_phone()           — phone number validation boundary cases
 2.  _eligible_users()        — DB filtering: notification_enabled, is_active,
                                flood_warnings pref, valid phone
 3.  send_flood_sms_alerts()  — non-critical levels return early
 4.  send_flood_sms_alerts()  — no recipients → no cooldown consumed
 5.  send_flood_sms_alerts()  — dispatches to every eligible user
 6.  send_flood_sms_alerts()  — missing credentials: skipped, NO cooldown consumed
 7.  send_flood_sms_alerts()  — cooldown suppresses a repeated event (inter-event)
 8.  send_flood_sms_alerts()  — cooldown expires and allows re-dispatch
 9.  send_flood_sms_alerts()  — swallowed send_sms errors counted as skipped
10.  Cooldown atomicity        — concurrent calls do not both slip through
11.  No-recipients guard       — cooldown NOT consumed when no eligible users
12.  Transition detection      — repeated "danger" readings (same event) suppressed
13.  Transition reset          — safe reading resets event state for next danger
14.  safe/warning → danger     — fires on first danger after safe or warning
15.  Credentials absent        — transition state still tracked correctly

Async calls are driven with asyncio.get_event_loop().run_until_complete()
to match the existing project pattern (see tests/test_phase2.py).
"""
import asyncio
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

# Ensure backend/ is on sys.path regardless of how pytest is invoked.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.user import User, UserRole
import services.sms_alerts as _sms_mod
from services.sms_alerts import (
    CRITICAL_RISK_LEVEL,
    SmsAlertResult,
    _ALERT_KEY,
    _last_sent,
    _lock,
    _release_cooldown,
    _valid_phone,
    _eligible_users,
    reset_alert_state,
    send_flood_sms_alerts,
)


# ── helpers ──────────────────────────────────────────────────────────────────

def _run(coro):
    """Drive an async coroutine from a synchronous test."""
    return asyncio.get_event_loop().run_until_complete(coro)


def _reset():
    """Clear ALL in-process alert state between tests."""
    reset_alert_state()


def _make_user(phone="9876543210", notification_enabled=True, is_active=True,
               flood_warnings=True):
    """Return an unsaved User ORM object (not committed to any DB)."""
    u = User(
        full_name="Test User",
        email=f"test_{phone}@example.com",
        phone=phone,
        password_hash="x",
        role=UserRole.PUBLIC,
        is_active=is_active,
        notification_enabled=notification_enabled,
    )
    if not flood_warnings:
        u.notification_prefs = {"flood_warnings": False}
    return u


def _with_creds_and_sms(mock_sms=None):
    """Patch credentials to True and optionally provide a mock for send_sms."""
    if mock_sms is None:
        mock_sms = AsyncMock()
    return (
        patch("services.sms_alerts._credentials_configured", return_value=True),
        patch("services.sms_alerts.notification_service.send_sms", mock_sms),
        mock_sms,
    )


# ── 1. Phone validation ──────────────────────────────────────────────────────

class TestValidPhone:
    @pytest.mark.parametrize("phone", [
        "9876543210",
        "+919876543210",
        "+1 (800) 555-1234",
        "0800-123-456",
        "+44 7700 900077",
    ])
    def test_valid_formats(self, phone):
        assert _valid_phone(phone) is True

    @pytest.mark.parametrize("phone", [
        None, "", "   ", "N/A", "12345", "not-a-number", "phone",
    ])
    def test_invalid_formats(self, phone):
        assert _valid_phone(phone) is False


# ── 2. Eligible user filtering ───────────────────────────────────────────────

class TestEligibleUsers:
    def test_returns_opted_in_active_users_with_valid_phone(self, db):
        u = _make_user()
        db.add(u); db.commit()
        assert any(r.id == u.id for r in _eligible_users(db))

    def test_excludes_notification_disabled(self, db):
        u = _make_user(notification_enabled=False)
        db.add(u); db.commit()
        assert not any(r.id == u.id for r in _eligible_users(db))

    def test_excludes_inactive_users(self, db):
        u = _make_user(is_active=False)
        db.add(u); db.commit()
        assert not any(r.id == u.id for r in _eligible_users(db))

    def test_excludes_flood_warnings_pref_off(self, db):
        u = _make_user(flood_warnings=False)
        db.add(u); db.commit()
        assert not any(r.id == u.id for r in _eligible_users(db))

    def test_excludes_blank_phone(self, db):
        u = _make_user(phone="   ")
        db.add(u); db.commit()
        assert not any(r.id == u.id for r in _eligible_users(db))

    def test_excludes_invalid_phone(self, db):
        u = _make_user(phone="N/A")
        db.add(u); db.commit()
        assert not any(r.id == u.id for r in _eligible_users(db))

    def test_multiple_users_all_eligible(self, db):
        users = [_make_user(phone=f"98765432{i:02d}") for i in range(3)]
        db.add_all(users); db.commit()
        ids = {u.id for u in users}
        assert ids.issubset({r.id for r in _eligible_users(db)})


# ── 3. Non-critical levels bypass everything ─────────────────────────────────

class TestNonCriticalLevels:
    @pytest.mark.parametrize("risk_level", ["safe", "warning", "unknown", ""])
    def test_returns_empty_result_immediately(self, db, risk_level):
        _reset()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, risk_level))
        assert result.attempted == 0
        assert result.suppressed is False
        assert result.not_transition is False
        mock_sms.assert_not_called()

    def test_does_not_touch_cooldown(self, db):
        _reset()
        creds_p, sms_p, _ = _with_creds_and_sms()
        with creds_p, sms_p:
            _run(send_flood_sms_alerts(db, "safe"))
        with _lock:
            assert _ALERT_KEY not in _last_sent


# ── 4. No recipients guard ───────────────────────────────────────────────────

class TestNoRecipientsGuard:
    def test_no_recipients_does_not_consume_cooldown(self, db):
        _reset()
        creds_p, sms_p, _ = _with_creds_and_sms()
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.no_recipients is True
        assert result.attempted == 0
        with _lock:
            assert _ALERT_KEY not in _last_sent

    def test_second_call_can_proceed_after_no_recipients(self, db):
        _reset()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            # Reset transition so the second call is also a genuine first transition
            _reset()
            u = _make_user(); db.add(u); db.commit()
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 1
        assert result.suppressed is False


# ── 5. Dispatches to every eligible user ────────────────────────────────────

class TestDispatch:
    def test_attempted_equals_eligible_count(self, db):
        _reset()
        users = [_make_user(phone=f"98765432{i:02d}") for i in range(3)]
        db.add_all(users); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 3
        assert result.skipped == 0
        assert mock_sms.call_count == 3

    def test_send_sms_receives_correct_phone_and_message(self, db):
        _reset()
        u = _make_user(phone="+919876543210"); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        call_args = mock_sms.call_args
        assert call_args[0][0] == "+919876543210"
        assert "FLOOD ALERT" in call_args[0][1]
        assert "112" in call_args[0][1]


# ── 6. Missing credentials — no cooldown consumed ────────────────────────────

class TestNoCredentials:
    def test_skipped_when_credentials_absent(self, db):
        _reset()
        u = _make_user(); db.add(u); db.commit()
        with patch("services.sms_alerts._credentials_configured", return_value=False):
            with patch("services.sms_alerts.notification_service.send_sms",
                       new_callable=AsyncMock) as mock_sms:
                result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 0
        mock_sms.assert_not_called()

    def test_cooldown_NOT_consumed_when_credentials_absent(self, db):
        """Core fix: missing Twilio credentials must not burn the 30-min cooldown."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        with patch("services.sms_alerts._credentials_configured", return_value=False):
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        with _lock:
            assert _ALERT_KEY not in _last_sent, (
                "Cooldown was reserved even though Twilio credentials are absent"
            )

    def test_adding_credentials_after_no_creds_still_dispatches(self, db):
        """After credentials are added mid-event, the next danger transition fires."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        # First call: no credentials — danger state is tracked but no cooldown set
        with patch("services.sms_alerts._credentials_configured", return_value=False):
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        # Event resolves to safe
        with patch("services.sms_alerts._credentials_configured", return_value=False):
            _run(send_flood_sms_alerts(db, "safe"))
        # Now credentials are added and danger fires again (new transition)
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 1


# ── 7. Cooldown suppresses a repeated event (inter-event) ───────────────────

class TestCooldownSuppression:
    def test_second_danger_event_suppressed_within_cooldown(self, db):
        """After SMS sent, event resolves, re-triggers quickly → cooldown blocks."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            # First event
            first = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            # Resolve event
            _run(send_flood_sms_alerts(db, "safe"))
            # Immediately re-trigger — should be suppressed by cooldown
            second = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert first.suppressed is False
        assert first.attempted == 1
        assert second.suppressed is True
        assert second.attempted == 0


# ── 8. Cooldown expires and allows re-dispatch ───────────────────────────────

class TestCooldownExpiry:
    def test_expired_cooldown_allows_redispatch(self, db):
        _reset()
        u = _make_user(); db.add(u); db.commit()
        # Manually backdate the last-sent timestamp to 2 seconds ago
        past = datetime.now(timezone.utc) - timedelta(seconds=2)
        with _lock:
            _last_sent[_ALERT_KEY] = past
        # Use 1-second cooldown so our 2-second-old timestamp is expired
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            with patch("services.sms_alerts.settings") as mock_settings:
                mock_settings.SMS_ALERT_COOLDOWN_SECONDS = 1
                result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.suppressed is False
        assert result.attempted == 1


# ── 9. send_sms errors counted as skipped ────────────────────────────────────

class TestSendSmsFailure:
    def test_exception_in_send_sms_counts_as_skipped(self, db):
        _reset()
        u = _make_user(); db.add(u); db.commit()
        mock_sms = AsyncMock(side_effect=RuntimeError("simulated Twilio error"))
        creds_p, sms_p, _ = _with_creds_and_sms(mock_sms)
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 0
        assert result.skipped == 1

    def test_one_failure_does_not_prevent_others(self, db):
        _reset()
        good = _make_user(phone="+911111111111")
        bad  = _make_user(phone="+922222222222")
        db.add_all([good, bad]); db.commit()

        calls: list[str] = []

        async def _sometimes_raises(to, message):
            calls.append(to)
            if to == "+922222222222":
                raise RuntimeError("simulated failure for bad number")

        mock_sms = AsyncMock(side_effect=_sometimes_raises)
        creds_p, sms_p, _ = _with_creds_and_sms(mock_sms)
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))

        assert mock_sms.call_count == 2
        assert result.attempted == 1
        assert result.skipped == 1


# ── 10. Cooldown atomicity — concurrent calls ────────────────────────────────

class TestCooldownAtomicity:
    def test_only_one_concurrent_call_proceeds(self, db):
        _reset()
        u = _make_user(); db.add(u); db.commit()
        results = []
        barrier = threading.Barrier(2)

        def _worker():
            barrier.wait()
            creds_p, sms_p, mock_sms = _with_creds_and_sms()
            with creds_p, sms_p:
                r = asyncio.new_event_loop().run_until_complete(
                    send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL)
                )
            results.append(r)

        t1 = threading.Thread(target=_worker)
        t2 = threading.Thread(target=_worker)
        t1.start(); t2.start()
        t1.join(); t2.join()

        assert len(results) == 2
        # Exactly one genuine dispatch; the other must be suppressed or not_transition
        dispatched   = sum(1 for r in results if not r.suppressed and not r.not_transition and not r.no_recipients)
        not_first    = sum(1 for r in results if r.suppressed or r.not_transition)
        assert dispatched == 1
        assert not_first  == 1


# ── 11. No-recipients — cooldown guard ───────────────────────────────────────

class TestSmsAlertResultDefaults:
    def test_default_values(self):
        r = SmsAlertResult()
        assert r.attempted == 0
        assert r.skipped == 0
        assert r.suppressed is False
        assert r.no_recipients is False
        assert r.not_transition is False


# ── 12. Transition detection — in-event deduplication ───────────────────────

class TestTransitionDetection:
    def test_repeated_danger_readings_do_not_send_sms(self, db):
        """Second and subsequent danger readings in the same event → not_transition."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            first  = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            second = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            third  = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert first.not_transition is False
        assert first.attempted == 1
        assert second.not_transition is True
        assert second.attempted == 0
        assert third.not_transition is True
        assert mock_sms.call_count == 1   # exactly one SMS for the whole event

    def test_not_transition_does_not_consume_or_renew_cooldown(self, db):
        """In-event suppression must not alter the cooldown timestamp."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, _ = _with_creds_and_sms()
        with creds_p, sms_p:
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            # Record the cooldown timestamp after the first real dispatch
            with _lock:
                ts_after_first = _last_sent.get(_ALERT_KEY)
            # Repeated danger reading
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
            with _lock:
                ts_after_second = _last_sent.get(_ALERT_KEY)
        assert ts_after_first == ts_after_second   # timestamp must not change


# ── 13. Transition reset — safe reading resets state ─────────────────────────

class TestTransitionReset:
    def test_safe_reading_resets_event_so_next_danger_fires(self, db):
        """safe/warning → danger → safe → danger must fire twice."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            with patch("services.sms_alerts.settings") as ms:
                ms.SMS_ALERT_COOLDOWN_SECONDS = 0  # disable cooldown for this test
                r1 = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))  # first event
                _run(send_flood_sms_alerts(db, "safe"))                     # resolves
                r2 = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))  # second event
        assert r1.attempted == 1
        assert r2.attempted == 1
        assert mock_sms.call_count == 2

    def test_warning_reading_also_resets_event_state(self, db):
        """warning counts as a non-danger reading that resets the event state."""
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            with patch("services.sms_alerts.settings") as ms:
                ms.SMS_ALERT_COOLDOWN_SECONDS = 0
                _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
                _run(send_flood_sms_alerts(db, "warning"))   # resolves via warning
                result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 1
        assert mock_sms.call_count == 2


# ── 14. safe/warning → danger fires immediately ──────────────────────────────

class TestFirstTransition:
    @pytest.mark.parametrize("prior_level", ["safe", "warning"])
    def test_first_danger_after_prior_fires(self, db, prior_level):
        _reset()
        u = _make_user(); db.add(u); db.commit()
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            # Establish prior state without SMS (non-danger)
            _run(send_flood_sms_alerts(db, prior_level))
            # Now trigger danger — should fire
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        assert result.attempted == 1
        assert result.not_transition is False
        mock_sms.assert_called_once()


# ── 15. Credentials absent — transition state still tracked ──────────────────

class TestCredentialsAbsentTransitionTracking:
    def test_transition_state_tracked_when_credentials_absent(self, db):
        """
        When credentials are absent the transition state must still be updated
        correctly so that adding credentials mid-event doesn't trigger a false
        'first transition'.
        """
        _reset()
        u = _make_user(); db.add(u); db.commit()
        # Danger fires without credentials — state should become "danger"
        with patch("services.sms_alerts._credentials_configured", return_value=False):
            _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        # Now credentials appear — but we're still mid-event
        creds_p, sms_p, mock_sms = _with_creds_and_sms()
        with creds_p, sms_p:
            result = _run(send_flood_sms_alerts(db, CRITICAL_RISK_LEVEL))
        # Still in the same danger event → not a transition → no SMS
        assert result.not_transition is True
        assert result.attempted == 0
        mock_sms.assert_not_called()
