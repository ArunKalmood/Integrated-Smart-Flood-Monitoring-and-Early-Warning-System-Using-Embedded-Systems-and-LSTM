"""
Comprehensive test suite for AI-Powered Emergency SMS Broadcasting and Admin Control System.
"""
import pytest
from unittest.mock import patch, MagicMock

from models.admin import Admin, AdminRole
from models.user import User, UserRole
from models.emergency_sms import (
    EmergencySMSSetting,
    EmergencySMSTemplate,
    EmergencyAlert,
    SMSLog,
    EmergencySMSAuditLog,
    BroadcastSeverity,
    BroadcastStatus,
    SMSDeliveryStatus,
)
from auth.jwt_handler import create_access_token
from utils.geo_utils import calculate_haversine_distance_km, is_within_radius, is_valid_coordinates
from utils.message_validator import (
    calculate_sms_segments,
    substitute_placeholders,
    validate_placeholders,
    sanitize_phone_number,
)
from services.recipient_service import resolve_recipients_for_alert
from services.sms_service import get_sms_provider, MockSMSProvider, estimate_sms_cost, ExotelSMSProvider


@pytest.fixture
def admin_token(db):
    admin = db.query(Admin).filter(Admin.email == "test.sms.admin@example.com").first()
    if not admin:
        admin = Admin(
            name="SMS Admin",
            email="test.sms.admin@example.com",
            password_hash="mockhash",
            role=AdminRole.SUPER_ADMIN,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
    token = create_access_token({"sub": str(admin.id), "user_type": "admin", "role": admin.role.value})
    return token


@pytest.fixture
def admin_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def public_user_token(db):
    user = db.query(User).filter(User.email == "citizen.sms@example.com").first()
    if not user:
        user = User(
            full_name="Citizen User",
            email="citizen.sms@example.com",
            phone="9876543210",
            password_hash="mockhash",
            role=UserRole.PUBLIC,
            notification_enabled=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    token = create_access_token({"sub": str(user.id), "user_type": "user", "role": user.role.value})
    return token


# ── 1. Geospatial & Boundary Validation Tests ──

def test_haversine_distance_calculation():
    # Distance between Chennai Central (13.0827, 80.2707) and Guindy (13.0067, 80.2025) is ~11.1 km
    dist = calculate_haversine_distance_km(13.0827, 80.2707, 13.0067, 80.2025)
    assert 10.0 <= dist <= 12.0
    assert is_within_radius(13.0827, 80.2707, 13.0067, 80.2025, 15.0) is True
    assert is_within_radius(13.0827, 80.2707, 13.0067, 80.2025, 5.0) is False


def test_coordinate_validation():
    assert is_valid_coordinates(13.0827, 80.2707) is True
    assert is_valid_coordinates(-91.0, 50.0) is False
    assert is_valid_coordinates(45.0, 185.0) is False
    assert is_valid_coordinates(None, 80.0) is False


# ── 2. Message Validator & Segment Calculation Tests ──

def test_sms_segments_gsm7():
    short_msg = "FLOOD ALERT: High risk detected near Adyar. Follow instructions."
    info = calculate_sms_segments(short_msg)
    assert info["segments"] == 1
    assert info["is_unicode"] is False
    assert info["char_count"] == len(short_msg)

    # Long message (> 160 chars)
    long_msg = "A" * 170
    long_info = calculate_sms_segments(long_msg)
    assert long_info["segments"] == 2
    assert long_info["is_unicode"] is False


def test_placeholder_validation_and_substitution():
    tpl = "FLOOD ALERT: {severity} risk in {location}. ID: {alert_id}"
    is_valid, unsupported = validate_placeholders(tpl)
    assert is_valid is True
    assert len(unsupported) == 0

    rendered, missing = substitute_placeholders(tpl, {
        "severity": "CRITICAL",
        "location": "Adyar",
        "alert_id": "EMG-101"
    })
    assert rendered == "FLOOD ALERT: CRITICAL risk in Adyar. ID: EMG-101"
    assert len(missing) == 0

    # Test unsupported placeholder
    bad_tpl = "ALERT: {fake_variable} detected."
    is_valid_bad, unsupported_bad = validate_placeholders(bad_tpl)
    assert is_valid_bad is False
    assert "fake_variable" in unsupported_bad


def test_phone_sanitization():
    assert sanitize_phone_number("+919876543210") == "9876543210"
    assert sanitize_phone_number("09876543210") == "9876543210"
    assert sanitize_phone_number("9876543210") == "9876543210"
    assert sanitize_phone_number("invalid") is None
    assert sanitize_phone_number("123") is None


# ── 3. Recipient Targeting Tests ──

def test_resolve_recipients_targeting(db):
    # Set up test users:
    # User A: in radius, opted in, valid phone
    user_a = User(
        full_name="Target In Radius",
        email="in.radius@example.com",
        phone="9876500001",
        password_hash="hash",
        latitude=13.0830,
        longitude=80.2710,
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    # User B: out of radius, opted in
    user_b = User(
        full_name="Target Out Radius",
        email="out.radius@example.com",
        phone="9876500002",
        password_hash="hash",
        latitude=13.5000,
        longitude=80.5000,
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    # User C: in radius but opted out
    user_c = User(
        full_name="Target Opted Out",
        email="opted.out@example.com",
        phone="9876500003",
        password_hash="hash",
        latitude=13.0830,
        longitude=80.2710,
        role=UserRole.PUBLIC,
        notification_enabled=False,
    )
    db.add_all([user_a, user_b, user_c])
    db.commit()

    # Query recipients within 5 km of (13.0827, 80.2707)
    res = resolve_recipients_for_alert(db, 13.0827, 80.2707, radius_km=5.0)
    user_ids = [r["user_id"] for r in res["recipients"]]

    assert user_a.id in user_ids
    assert user_b.id not in user_ids
    assert user_c.id not in user_ids
    assert res["opted_out_count"] >= 1

    # Query with user_b explicitly as affected_user_id (included even outside radius)
    res_affected = resolve_recipients_for_alert(
        db, 13.0827, 80.2707, radius_km=5.0, affected_user_id=user_b.id
    )
    affected_ids = [r["user_id"] for r in res_affected["recipients"]]
    assert user_b.id in affected_ids


# ── 4. API Endpoints & Master Control Tests ──

def test_emergency_sms_rbac(client, public_user_token):
    # Public user must be forbidden from accessing admin emergency SMS
    res = client.get("/api/admin/emergency-sms/status", headers={"Authorization": f"Bearer {public_user_token}"})
    assert res.status_code == 403

    # Unauthenticated request returns 401
    res_noauth = client.get("/api/admin/emergency-sms/status")
    assert res_noauth.status_code == 401


def test_master_switch_and_settings(client, admin_headers):
    # Read status
    res = client.get("/api/admin/emergency-sms/status", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "master_enabled" in data
    assert "provider_connection" in data

    # Toggle Master OFF
    res_off = client.post(
        "/api/admin/emergency-sms/toggle-master",
        json={"enabled": False},
        headers=admin_headers,
    )
    assert res_off.status_code == 200
    assert res_off.json()["master_enabled"] is False

    # Attempt broadcast while master is OFF -> 403 Forbidden
    res_blocked = client.post(
        "/api/admin/emergency-sms/broadcast",
        json={
            "severity": "HIGH",
            "latitude": 13.0827,
            "longitude": 80.2707,
            "location_name": "Test Area",
            "radius_km": 5.0,
            "preview_message": "Test Message",
        },
        headers=admin_headers,
    )
    assert res_blocked.status_code == 403
    assert "disabled at the Master Switch" in res_blocked.json()["detail"]

    # Toggle Master ON
    res_on = client.post(
        "/api/admin/emergency-sms/toggle-master",
        json={"enabled": True},
        headers=admin_headers,
    )
    assert res_on.status_code == 200
    assert res_on.json()["master_enabled"] is True


def test_templates_crud(client, admin_headers):
    # Create new template
    tpl_data = {
        "template_id": "TEST_TPL_01",
        "template_name": "Test Custom Template",
        "severity": "HIGH",
        "message_content": "CUSTOM FLOOD ALERT: {severity} in {location}. Radius: {radius} km.",
    }
    create_res = client.post("/api/admin/emergency-sms/templates", json=tpl_data, headers=admin_headers)
    assert create_res.status_code == 200
    assert create_res.json()["success"] is True

    # List templates
    res = client.get("/api/admin/emergency-sms/templates", headers=admin_headers)
    assert res.status_code == 200
    templates = res.json()
    assert len(templates) >= 1
    assert any(t["template_id"] == "TEST_TPL_01" for t in templates)

    # Delete (deactivate) template
    del_res = client.delete("/api/admin/emergency-sms/templates/TEST_TPL_01", headers=admin_headers)
    assert del_res.status_code == 200


def test_ai_message_generation(client, admin_headers):
    with patch("services.ai_message_service.call_gemini_with_fallback") as mock_gemini:
        mock_resp = MagicMock()
        mock_resp.text = "EMERGENCY ALERT: High flood risk in Adyar Basin. Move to higher ground now. Follow emergency instructions."
        mock_gemini.return_value = (mock_resp, "gemini-3.5-flash")

        res = client.post(
            "/api/admin/emergency-sms/generate-ai-message",
            json={"severity": "HIGH", "location_name": "Adyar Basin"},
            headers=admin_headers,
        )
        assert res.status_code == 200
        data = res.json()
        assert "generated_message" in data
        assert len(data["generated_message"]) <= 160
        assert "Adyar Basin" in data["generated_message"]


def test_test_sms_dispatch(client, admin_headers):
    client.put(
        "/api/admin/emergency-sms/settings",
        json={"provider_configuration": {"provider": "mock"}},
        headers=admin_headers,
    )
    res = client.post(
        "/api/admin/emergency-sms/test-sms",
        json={"phone": "9876543210", "message": "Unit Test SMS Dispatch"},
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["success"] is True
    assert res.json()["provider"] == "mock"


def test_broadcast_and_duplicate_prevention(client, admin_headers, db):
    # Ensure at least one eligible user
    test_user = User(
        full_name="Broadcast Target",
        email="broadcast.test@example.com",
        phone="9876543210",
        password_hash="hash",
        latitude=13.0827,
        longitude=80.2707,
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    db.add(test_user)
    db.commit()

    # Ensure master is ON
    client.post("/api/admin/emergency-sms/toggle-master", json={"enabled": True}, headers=admin_headers)

    event_id = "EMG-TEST-UNIQUE-001"
    payload = {
        "event_id": event_id,
        "severity": "CRITICAL",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "location_name": "Adyar Basin",
        "radius_km": 10.0,
        "preview_message": "CRITICAL EMERGENCY: Severe flooding in Adyar Basin. Move to high ground immediately.",
        "sending_mode": "manual",
    }

    # 1. First broadcast succeeds
    res = client.post("/api/admin/emergency-sms/broadcast", json=payload, headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["success"] is True
    assert res.json()["event_id"] == event_id

    # 2. Duplicate broadcast with same event_id is rejected with 400
    res_dup = client.post("/api/admin/emergency-sms/broadcast", json=payload, headers=admin_headers)
    assert res_dup.status_code == 400
    assert "already been registered" in res_dup.json()["detail"]


def test_history_and_audit_trail(client, admin_headers):
    # Perform an action that logs to audit trail
    client.post("/api/admin/emergency-sms/toggle-master", json={"enabled": True}, headers=admin_headers)

    # Check broadcast history
    res_hist = client.get("/api/admin/emergency-sms/history", headers=admin_headers)
    assert res_hist.status_code == 200
    assert "items" in res_hist.json()

    # Check audit logs
    res_audit = client.get("/api/admin/emergency-sms/audit-logs", headers=admin_headers)
    assert res_audit.status_code == 200
    assert isinstance(res_audit.json(), list)
    assert len(res_audit.json()) >= 1


def test_available_areas_endpoint(client, admin_headers):
    res = client.get("/api/admin/emergency-sms/available-areas", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "presets" in data
    assert "sensors" in data
    assert "user_cities" in data
    assert len(data["presets"]) >= 5
    assert any("Adyar" in p["name"] for p in data["presets"])


def test_search_area_endpoint(client, admin_headers):
    res = client.get("/api/admin/emergency-sms/search-area?query=Bidar", headers=admin_headers)
    assert res.status_code == 200
    results = res.json()
    assert isinstance(results, list)
    assert len(results) >= 1
    assert any("Bidar" in r["name"] or "Bidar" in r["display_name"] for r in results)


def test_reverse_geocode_endpoint(client, admin_headers):
    res = client.get("/api/admin/emergency-sms/reverse-geocode?lat=13.0827&lon=80.2707", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "area_name" in data


def test_target_by_area_name(client, admin_headers, db):
    # Create a user with a specific city and no lat/long
    area_user = User(
        full_name="Bidar Citizen",
        email="bidar.citizen@example.com",
        phone="9988776655",
        password_hash="mock",
        city="Bidar",
        address="Gandhi Gunj, Bidar",
        latitude=None,
        longitude=None,
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    db.add(area_user)
    db.commit()

    # Test calculate-recipients with target_area="Bidar"
    res = client.post(
        "/api/admin/emergency-sms/calculate-recipients",
        json={
            "latitude": 13.0827,
            "longitude": 80.2707,
            "radius_km": 1.0,
            "target_area": "Bidar"
        },
        headers=admin_headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total_eligible"] >= 1
    assert data["area_matched_registered"] >= 1
    assert any(r["city"] == "Bidar" for r in data["recipients"])


def test_registered_users_endpoint(client, admin_headers, db):
    u = User(
        full_name="Registered User 1",
        email="reg1@test.com",
        phone="9876543210",
        password_hash="hash",
        city="Bidar",
        state="Karnataka",
        address="Near Fort",
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    db.add(u)
    db.commit()

    res = client.get("/api/admin/emergency-sms/registered-users", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "total_registered" in data
    assert "total_with_phone" in data
    assert "total_with_location" in data
    assert "cities" in data
    assert "users" in data
    assert data["total_registered"] >= 1
    # Check shape of user records
    user = data["users"][0]
    assert "full_name" in user
    assert "phone" in user
    assert "location" in user


def test_target_modes(client, admin_headers, db):
    u2 = User(
        full_name="Target Mode User",
        email="targetmode@test.com",
        phone="9876500000",
        password_hash="hash",
        city="Bidar",
        state="Karnataka",
        address="Main St",
        role=UserRole.PUBLIC,
        notification_enabled=True,
    )
    db.add(u2)
    db.commit()

    # Test ALL mode
    res_all = client.post(
        "/api/admin/emergency-sms/calculate-recipients",
        json={"target_mode": "ALL"},
        headers=admin_headers,
    )
    assert res_all.status_code == 200
    data_all = res_all.json()
    assert data_all["target_mode"] == "ALL"
    assert data_all["total_eligible"] >= 1

    # Test LOCATION mode with Bidar
    res_loc = client.post(
        "/api/admin/emergency-sms/calculate-recipients",
        json={"target_mode": "LOCATION", "target_area": "Bidar"},
        headers=admin_headers,
    )
    assert res_loc.status_code == 200
    data_loc = res_loc.json()
    assert data_loc["target_mode"] == "LOCATION"
    assert all("bidar" in (r.get("city") or "").lower() or "bidar" in (r.get("address") or "").lower() for r in data_loc["recipients"])


# ── 6. Exotel SMS Provider Tests ──

def test_exotel_provider_unconfigured():
    provider = ExotelSMSProvider(api_key="", api_token="", account_sid="")
    assert provider.is_configured() is False
    res = provider.send_sms("9876543210", "Flood alert test")
    assert res["success"] is False
    assert res["provider"] == "exotel"
    assert "not configured" in res["error"]


def test_exotel_provider_mocked_success():
    provider = ExotelSMSProvider(
        api_key="mock_key",
        api_token="mock_token",
        account_sid="mock_sid",
        subdomain="api.exotel.com",
    )
    assert provider.is_configured() is True

    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = {
        "SMSMessage": {
            "Sid": "exotel_msg_12345",
            "Status": "queued",
            "DetailedStatus": "PENDING_TO_OPERATOR",
        }
    }

    with patch("requests.post", return_value=fake_response) as mock_post:
        res = provider.send_sms("9876543210", "Flood alert test message")
        assert res["success"] is True
        assert res["provider"] == "exotel"
        assert res["request_id"] == "exotel_msg_12345"
        assert res["status"] == "queued"
        mock_post.assert_called_once()


def test_exotel_provider_kyc_restriction():
    provider = ExotelSMSProvider(
        api_key="mock_key",
        api_token="mock_token",
        account_sid="mock_sid",
    )
    fake_response = MagicMock()
    fake_response.status_code = 403
    fake_response.json.return_value = {
        "RestException": {
            "Status": 403,
            "Message": "Your account is not yet KYC compliant",
            "Code": 340030,
        }
    }

    with patch("requests.post", return_value=fake_response):
        res = provider.send_sms("9876543210", "Flood alert test message")
        assert res["success"] is False
        assert res["status"] == "failed"
        assert "KYC" in res["error"]


def test_exotel_check_connection():
    provider = ExotelSMSProvider(
        api_key="mock_key",
        api_token="mock_token",
        account_sid="mock_sid",
    )
    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = {
        "Account": {
            "Sid": "mock_sid",
            "FriendlyName": "Test Org",
            "Type": "Trial",
            "Status": "active",
            "KycStatus": "notstarted",
        }
    }

    with patch("requests.get", return_value=fake_response):
        conn = provider.check_connection()
        assert conn["connected"] is True
        assert conn["provider"] == "exotel"
        assert "Trial" in conn["mode"]
        assert conn["kyc_status"] == "notstarted"

