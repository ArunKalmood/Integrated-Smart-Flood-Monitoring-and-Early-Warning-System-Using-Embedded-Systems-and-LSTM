"""1.6 — sensor ingestion needs a per-device key; readings are range-checked."""
import pytest

from auth.device_keys import issue_device_key
from models.flood_data import FloodData
from models.sensor import Sensor


@pytest.fixture
def device(db):
    """(sensor, key) for a registered sensor with a device key."""
    sensor = Sensor(sensor_id="SN-001", name="Gauge 1", type="water_level", unit="m")
    key = issue_device_key(sensor)
    db.add(sensor)
    db.commit()
    return sensor, key


def _post(client, key=None, **reading):
    body = {"sensor_id": "SN-001", "water_level": 3.2, "humidity": 70, **reading}
    headers = {"X-Device-Key": key} if key is not None else {}
    return client.post("/api/sensors/data", json=body, headers=headers)


def test_valid_key_accepted(client, db, device):
    _, key = device
    res = _post(client, key)
    assert res.status_code == 200
    assert db.query(FloodData).count() == 1


def test_missing_key_rejected(client, db, device):
    assert _post(client).status_code == 401
    assert db.query(FloodData).count() == 0


def test_wrong_key_rejected(client, device):
    assert _post(client, "not-the-key").status_code == 401


def test_key_for_other_sensor_rejected(client, db, device):
    other = Sensor(sensor_id="SN-002", name="Gauge 2")
    other_key = issue_device_key(other)
    db.add(other)
    db.commit()
    assert _post(client, other_key).status_code == 401  # body says SN-001, key belongs to SN-002


def test_unknown_sensor_not_auto_registered(client, db, device):
    _, key = device
    res = client.post("/api/sensors/data", json={"sensor_id": "SN-FAKE"}, headers={"X-Device-Key": key})
    assert res.status_code == 401
    assert db.query(Sensor).filter(Sensor.sensor_id == "SN-FAKE").first() is None


def test_missing_key_checked_before_body_validation(client, device):
    """An unauthenticated caller learns nothing about validation rules."""
    assert _post(client, water_level=-5).status_code == 401


@pytest.mark.parametrize("field,value", [
    ("water_level", -0.1), ("water_level", 51), ("humidity", 101), ("humidity", -1),
    ("battery_level", 120), ("rainfall", -3), ("temperature", 99), ("latitude", 91), ("longitude", -181),
])
def test_out_of_range_readings_rejected(client, db, device, field, value):
    _, key = device
    assert _post(client, key, **{field: value}).status_code == 422
    assert db.query(FloodData).count() == 0


def test_register_sensor_returns_key_once_and_never_leaks_hash(client, headers_for):
    h = headers_for("operations")
    res = client.post("/api/sensors/admin/register-sensor", json={"sensor_id": "SN-NEW", "name": "New"}, headers=h)
    assert res.status_code == 201
    key = res.json()["device_key"]
    assert len(key) >= 32 and "device_key_hash" not in res.json()

    ok = client.post("/api/sensors/data", json={"sensor_id": "SN-NEW", "water_level": 1}, headers={"X-Device-Key": key})
    assert ok.status_code == 200

    for path in ["/api/sensors/", "/api/sensors/dashboard"]:
        assert "device_key_hash" not in client.get(path, headers=h).text
    assert "device_key_hash" not in client.get("/api/reports/generate/sensor", headers=h).text


def test_rotate_key_invalidates_old_key(client, device, headers_for):
    sensor, old_key = device
    res = client.post(f"/api/sensors/admin/{sensor.id}/rotate-key", headers=headers_for("super_admin"))
    new_key = res.json()["device_key"]
    assert _post(client, old_key).status_code == 401
    assert _post(client, new_key).status_code == 200


def test_sensor_telemetry_coordinates_saved_to_sensor(client, db, device, headers_for):
    sensor, key = device
    assert sensor.latitude is None and sensor.longitude is None
    res = _post(client, key, latitude=13.0827, longitude=80.2707)
    assert res.status_code == 200
    db.refresh(sensor)
    assert sensor.latitude == 13.0827 and sensor.longitude == 80.2707

    # Verify serialized sensor endpoint exposes coordinates and readings
    h = headers_for("public_user")
    item = client.get(f"/api/sensors/{sensor.id}", headers=h).json()
    assert item["latitude"] == 13.0827 and item["longitude"] == 80.2707
    assert item["water_level"] == 3.2
    assert item["is_stale"] is False


def test_missing_coordinates_does_not_overwrite_existing(client, db, device):
    sensor, key = device
    sensor.latitude = 12.34
    sensor.longitude = 56.78
    db.commit()

    # Reading without coordinates should not wipe existing location
    res = _post(client, key, water_level=4.0)
    assert res.status_code == 200
    db.refresh(sensor)
    assert sensor.latitude == 12.34 and sensor.longitude == 56.78


def test_partial_coordinates_rejected_with_422(client, device):
    _, key = device
    assert _post(client, key, latitude=13.08).status_code == 422
    assert _post(client, key, longitude=80.27).status_code == 422


def test_sensor_serialization_fallback_to_flood_data(client, db, headers_for):
    s = Sensor(sensor_id="SN-FALLBACK", name="Fallback Sensor", type="water_level")
    db.add(s)
    db.flush()
    db.add(FloodData(sensor_id=s.id, latitude=14.05, longitude=79.95, water_level=2.8, rainfall=15.0))
    db.commit()

    h = headers_for("public_user")
    item = client.get(f"/api/sensors/{s.id}", headers=h).json()
    assert item["latitude"] == 14.05 and item["longitude"] == 79.95
    assert item["water_level"] == 2.8 and item["rainfall"] == 15.0


# ── SMS integration tests ─────────────────────────────────────────────────────
# These tests verify that the SMS hook in ingest_sensor_data behaves correctly:
#   - SMS fires after db.commit() on a danger prediction
#   - SMS is not fired for safe/warning predictions
#   - SMS failure never crashes ingestion or changes the HTTP response
#   - No prediction (insufficient data) passes "safe" to the SMS service
#
# The tests mock send_flood_sms_alerts at the services.sms_alerts module level
# so the real Twilio path and cooldown state are never touched.
# ──────────────────────────────────────────────────────────────────────────────

import asyncio
from unittest.mock import AsyncMock, patch, MagicMock

from services.sms_alerts import reset_alert_state


@pytest.fixture(autouse=False)
def _reset_sms_state():
    """Reset SMS alert state before each SMS integration test."""
    reset_alert_state()
    yield
    reset_alert_state()


def _ingest(client, key, water_level=3.2, **kwargs):
    body = {"sensor_id": "SN-001", "water_level": water_level, **kwargs}
    return client.post("/api/sensors/data", json=body, headers={"X-Device-Key": key})


class TestSmsHookIntegration:
    """Integration tests: SMS hook fires correctly from sensor ingestion."""

    def test_sms_called_after_commit_on_danger_prediction(self, client, db, device, _reset_sms_state):
        """send_flood_sms_alerts is awaited with 'danger' after a successful commit."""
        _, key = device
        mock_sms = AsyncMock(return_value=MagicMock(attempted=1, skipped=0,
                                                     suppressed=False, not_transition=False,
                                                     no_recipients=False))
        with patch("routes.sensors.send_flood_sms_alerts", mock_sms):
            with patch("services.prediction.rule_based_prediction",
                       return_value={"risk_level": "danger", "confidence": 0.9,
                                     "score": 80, "time_to_flood_hours": 1.0,
                                     "features": {"water_level": 9.5, "rainfall": 110,
                                                   "humidity": None, "temperature": None,
                                                   "river_flow": None}}):
                res = _ingest(client, key, water_level=9.5)

        assert res.status_code == 200
        assert res.json()["risk_level"] == "danger"
        mock_sms.assert_awaited_once()
        called_risk = mock_sms.call_args[0][1]
        assert called_risk == "danger"

    def test_sms_called_with_safe_on_safe_prediction(self, client, db, device, _reset_sms_state):
        """send_flood_sms_alerts is called with 'safe' for a safe reading."""
        _, key = device
        mock_sms = AsyncMock(return_value=MagicMock())
        with patch("routes.sensors.send_flood_sms_alerts", mock_sms):
            res = _ingest(client, key, water_level=1.0)
        assert res.status_code == 200
        mock_sms.assert_awaited_once()
        called_risk = mock_sms.call_args[0][1]
        assert called_risk in ("safe", "warning")  # rule-based result, not "danger"

    def test_sms_called_with_safe_when_no_prediction(self, client, db, device, _reset_sms_state):
        """When record_live_prediction returns None, SMS hook receives 'safe'."""
        _, key = device
        mock_sms = AsyncMock(return_value=MagicMock())
        with patch("routes.sensors.send_flood_sms_alerts", mock_sms):
            with patch("services.prediction.record_live_prediction", return_value=None):
                res = _ingest(client, key)
        assert res.status_code == 200
        called_risk = mock_sms.call_args[0][1]
        assert called_risk == "safe"

    def test_sms_failure_does_not_crash_ingestion(self, client, db, device, _reset_sms_state):
        """An exception inside send_flood_sms_alerts must not propagate to the caller."""
        _, key = device
        mock_sms = AsyncMock(side_effect=RuntimeError("Twilio is down"))
        with patch("routes.sensors.send_flood_sms_alerts", mock_sms):
            res = _ingest(client, key, water_level=9.5)
        # Ingestion must succeed regardless of SMS failure
        assert res.status_code == 200
        assert res.json()["status"] == "received"

    def test_sms_called_after_commit_not_before(self, client, db, device, _reset_sms_state):
        """
        Verifies post-commit ordering: data must be in DB when SMS hook is called.
        We check this by confirming FloodData exists in the DB at the moment
        send_flood_sms_alerts is called.
        """
        from models.flood_data import FloodData
        _, key = device
        db_count_at_sms_call = []

        async def _capture_db_state(session, risk_level):
            # Count rows committed to DB at the time SMS is dispatched
            count = session.query(FloodData).count()
            db_count_at_sms_call.append(count)
            return MagicMock(attempted=0, skipped=0, suppressed=False,
                             not_transition=False, no_recipients=True)

        with patch("routes.sensors.send_flood_sms_alerts", side_effect=_capture_db_state):
            res = _ingest(client, key)
        assert res.status_code == 200
        # At least one FloodData row was committed before SMS was called
        assert db_count_at_sms_call and db_count_at_sms_call[0] >= 1


# ── is_offline field tests ────────────────────────────────────────────────────
# Verify that serialize_sensor() populates `is_offline` using
# SENSOR_OFFLINE_AFTER_MINUTES (5 min), independently of `is_stale` which uses
# LIVE_READING_WINDOW_MINUTES (60 min).
# ──────────────────────────────────────────────────────────────────────────────

from datetime import datetime, timedelta, timezone
from unittest.mock import patch


class TestIsOfflineField:
    """GET /api/sensors/{id} must return is_offline and is_stale as separate fields."""

    def _register_and_get(self, client, db, headers_for, recorded_at):
        """Helper: create a sensor + FloodData row, then GET /api/sensors/{id}."""
        s = Sensor(sensor_id="SN-OFFLINE-TEST", name="Offline Test", type="water_level", is_active=True)
        db.add(s)
        db.flush()
        db.add(FloodData(sensor_id=s.id, water_level=3.5, recorded_at=recorded_at))
        db.commit()
        h = headers_for("public_user")
        return client.get(f"/api/sensors/{s.id}", headers=h).json()

    def test_fresh_reading_is_neither_offline_nor_stale(self, client, db, headers_for):
        """A reading that just arrived: is_offline=False, is_stale=False."""
        now = datetime.now(timezone.utc)
        item = self._register_and_get(client, db, headers_for, recorded_at=now)
        assert item["is_offline"] is False, "Fresh reading must not be offline"
        assert item["is_stale"] is False,   "Fresh reading must not be stale"

    def test_reading_older_than_5_min_is_offline_but_not_stale(self, client, db, headers_for):
        """
        A reading 10 minutes old is older than SENSOR_OFFLINE_AFTER_MINUTES (5 min)
        but younger than LIVE_READING_WINDOW_MINUTES (60 min).
        Expected: is_offline=True, is_stale=False — this is the key threshold distinction.
        """
        ten_min_ago = datetime.now(timezone.utc) - timedelta(minutes=10)
        item = self._register_and_get(client, db, headers_for, recorded_at=ten_min_ago)
        assert item["is_offline"] is True,  "10-min-old reading must be offline (> 5 min threshold)"
        assert item["is_stale"] is False,   "10-min-old reading must NOT be stale (< 60 min threshold)"

    def test_no_reading_sets_both_offline_and_stale(self, client, db, headers_for):
        """A sensor with no FloodData rows at all: is_offline=True, is_stale=True."""
        s = Sensor(sensor_id="SN-NO-DATA", name="No Data Sensor", type="water_level", is_active=True)
        db.add(s)
        db.commit()
        h = headers_for("public_user")
        item = client.get(f"/api/sensors/{s.id}", headers=h).json()
        assert item["is_offline"] is True, "Sensor with no readings must be offline"
        assert item["is_stale"] is True,   "Sensor with no readings must be stale"
