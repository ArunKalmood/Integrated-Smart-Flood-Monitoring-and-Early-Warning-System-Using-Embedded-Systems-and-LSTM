"""
SMS flood-alert broadcast service.

Public API — one async function:

    result = await send_flood_sms_alerts(db, risk_level)

Intended call site: AFTER db.commit() in the sensor-ingest route.
Calling before commit is safe (it returns immediately if risk_level != "danger"),
but the caller MUST commit first so that the DB session is in a clean state before
this function opens its own read query.

Duplicate-alert prevention — two independent gates
---------------------------------------------------
Gate 1 — Transition detection (in-event deduplication):
    An in-process `_current_risk` variable tracks the last risk level seen.
    SMS is only sent on a safe/warning → danger *transition*.  Repeated "danger"
    readings during the same event are silently suppressed without touching the
    cooldown.  When a non-danger reading arrives, `_current_risk` resets so
    the next danger transition fires again.

Gate 2 — Cooldown (inter-event rate limiting):
    After a genuine transition triggers an SMS broadcast, the cooldown window
    (SMS_ALERT_COOLDOWN_SECONDS, default 1800 s) prevents a second broadcast
    even if the event resolves and immediately re-triggers within that window.

The check-and-reserve for the cooldown is atomic (single lock acquisition).
Credentials are checked BEFORE the cooldown is reserved, so unconfigured Twilio
never consumes the cooldown slot.

Dispatch semantics
------------------
send_sms() on the shared notification_service instance never raises and never
returns a meaningful success signal — it swallows all Twilio / network errors
internally and always returns None.  This module counts *attempted dispatches*:
calls where Twilio credentials were configured and the call was actually made.
"Attempted" ≠ "delivered".  Delivery receipts require Twilio webhooks (out of
scope here).
"""
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from models.user import User
from notifications.notification_service import notification_service
from services.sms_service import get_sms_provider
from utils.config import settings
from utils.notification_prefs import prefs_for

log = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────

CRITICAL_RISK_LEVEL = "danger"
_ALERT_KEY = "flood_critical"

# Accepts:  +919876543210  |  09876543210  |  +1 (800) 555-1234
# Rejects:  ""  |  "   "  |  "N/A"  |  strings shorter than 7 digits
_PHONE_RE = re.compile(r"^\+?[\d][\d\s\-(). ]{5,18}[\d]$")


# ── In-process state (protected by _lock) ────────────────────────────────────

_lock = threading.Lock()
_last_sent: dict[str, datetime] = {}   # alert_key → UTC datetime of last dispatch
_current_risk: str = "safe"            # last risk level seen; resets on non-danger


# ── Return type ─────────────────────────────────────────────────────────────

@dataclass
class SmsAlertResult:
    """Outcome of a send_flood_sms_alerts() call.

    Attributes:
        attempted:      Number of send_sms() calls made (credentials present).
        skipped:        Recipients excluded: no credentials, blank phone, or pref off.
        suppressed:     True when cooldown was still active — nothing was sent.
        no_recipients:  True when no opted-in users with valid phones were found.
        not_transition: True when risk is "danger" but was already "danger" last
                        reading (same event — no SMS needed).
    """
    attempted: int = 0
    skipped: int = 0
    suppressed: bool = False
    no_recipients: bool = False
    not_transition: bool = False


# ── Helpers ──────────────────────────────────────────────────────────────────

def _valid_phone(phone: str | None) -> bool:
    """Return True if `phone` looks like a dialable number."""
    if not phone or not phone.strip():
        return False
    return bool(_PHONE_RE.match(phone.strip()))


def _credentials_configured() -> bool:
    try:
        provider = get_sms_provider()
        return provider.is_configured() if hasattr(provider, "is_configured") else True
    except Exception:
        return False


def _alert_message() -> str:
    return (
        "FLOOD ALERT — FloodMonitor has detected a critical flood risk in your "
        "area. Move to higher ground immediately. "
        "Call 112 (emergency) or 1078 (disaster helpline). "
        "Stay away from flooded roads and rivers."
    )


def _eligible_users(db: Session) -> list[User]:
    """
    Return User objects that should receive an SMS alert:
      - is_active = True
      - notification_enabled = True
      - flood_warnings pref is True (or absent, defaulting to True)
      - has a valid phone number
    """
    candidates = (
        db.query(User)
        .filter(User.is_active.is_(True), User.notification_enabled.is_(True))
        .all()
    )
    return [
        u for u in candidates
        if prefs_for(u).get("flood_warnings", True) and _valid_phone(u.phone)
    ]


# ── State management ─────────────────────────────────────────────────────────

def _update_risk_and_check_transition(risk_level: str) -> bool:
    """
    Update `_current_risk` and return True only on a genuine danger transition.

    Thread-safe: called under _lock by the caller.

    Returns True  — risk_level is "danger" AND previous level was not "danger"
                    (safe/warning → danger transition).
    Returns False — risk_level is not "danger" (resets state, no SMS).
                    OR risk_level is "danger" but was already "danger" (same event).
    """
    global _current_risk
    if risk_level != CRITICAL_RISK_LEVEL:
        # Any non-danger reading resets the event state.
        _current_risk = risk_level
        return False
    # risk_level IS "danger":
    if _current_risk == CRITICAL_RISK_LEVEL:
        # Already in a danger event — this is a repeated reading, not a transition.
        return False
    # Genuine transition: previous state was safe or warning.
    _current_risk = CRITICAL_RISK_LEVEL
    return True


def _try_reserve_cooldown(cooldown_seconds: int) -> bool:
    """
    Atomically check whether the cooldown has expired and, if so, reserve the slot.

    Returns True  — slot was reserved; caller should proceed with dispatch.
    Returns False — cooldown is still active; caller should suppress.

    Called under _lock by the caller.
    """
    now = datetime.now(timezone.utc)
    last = _last_sent.get(_ALERT_KEY)
    if last is not None:
        elapsed = (now - last).total_seconds()
        if elapsed < cooldown_seconds:
            return False
    _last_sent[_ALERT_KEY] = now
    return True


def _release_cooldown() -> None:
    """
    Release (remove) a previously reserved cooldown slot.

    Called when no eligible recipients were found after a reservation was made,
    so that the next call can retry immediately rather than waiting out the full
    cooldown for a dispatch that never happened.
    """
    with _lock:
        _last_sent.pop(_ALERT_KEY, None)


def reset_alert_state() -> None:
    """
    Reset all in-process alert state to initial values.

    Exposed for testing only.  Not part of the production call path.
    """
    global _current_risk
    with _lock:
        _last_sent.clear()
        _current_risk = "safe"


# ── Core ─────────────────────────────────────────────────────────────────────

async def send_flood_sms_alerts(db: Session, risk_level: str) -> SmsAlertResult:
    """
    Broadcast a critical flood alert SMS to all opted-in users with a valid phone.

    Must be called AFTER db.commit() so that:
      - the caller's DB transaction is fully committed before we read user data, and
      - a Twilio failure cannot roll back any sensor or prediction data.

    Args:
        db:         An open SQLAlchemy Session (read-only from this function's perspective).
        risk_level: The prediction risk level string ("safe", "warning", or "danger").

    Returns:
        SmsAlertResult describing what happened.
    """
    # ── 0. Credential pre-check ──────────────────────────────────────────────
    # Must be first so that unconfigured Twilio never consumes the cooldown or
    # touches the transition state.
    if not _credentials_configured():
        # Still update the transition state so we track danger/safe correctly
        # even when credentials are absent (prevents false "first transition"
        # the moment credentials are added while a danger event is in progress).
        with _lock:
            _update_risk_and_check_transition(risk_level)
        log.debug("SMS flood alert: SMS provider not configured; skipped without consuming cooldown.")
        return SmsAlertResult()

    cooldown = settings.SMS_ALERT_COOLDOWN_SECONDS

    # ── 1. Atomically: check transition + check/reserve cooldown ────────────
    # Both checks run under a single lock acquisition so they are always
    # consistent with each other.
    with _lock:
        is_transition = _update_risk_and_check_transition(risk_level)
        if not is_transition:
            if risk_level != CRITICAL_RISK_LEVEL:
                return SmsAlertResult()   # safe/warning — nothing to do
            return SmsAlertResult(not_transition=True)   # already in danger event

        # Genuine transition: now check the cooldown.
        if not _try_reserve_cooldown(cooldown):
            log.debug(
                "SMS flood alert suppressed — cooldown active (%ds window).", cooldown
            )
            return SmsAlertResult(suppressed=True)
        # Cooldown slot is now reserved.

    # ── 2. Find eligible recipients (cooldown slot is reserved) ─────────────
    try:
        recipients = _eligible_users(db)
    except Exception as exc:
        # DB error while reading users — release the slot so the next call retries.
        _release_cooldown()
        log.error("SMS flood alert: failed to query eligible users: %s", exc, exc_info=True)
        return SmsAlertResult()

    if not recipients:
        # Nobody to send to — release the slot so we don't waste the cooldown.
        _release_cooldown()
        log.info(
            "SMS flood alert: no opted-in users with valid phones; not consuming cooldown."
        )
        return SmsAlertResult(no_recipients=True)

    # ── 3. Dispatch ──────────────────────────────────────────────────────────
    message = _alert_message()
    attempted = 0
    skipped = 0

    for user in recipients:
        phone = user.phone.strip()
        try:
            await notification_service.send_sms(phone, message)
            attempted += 1
        except Exception as exc:
            # send_sms is documented as never-raising, but guard anyway.
            skipped += 1
            log.error(
                "Unexpected exception dispatching SMS to %s: %s", phone, exc, exc_info=True
            )

    log.info(
        "SMS flood alert complete — attempted=%d  skipped=%d  total_eligible=%d.",
        attempted, skipped, len(recipients),
    )
    return SmsAlertResult(attempted=attempted, skipped=skipped)
