"""
Admin Emergency SMS Control Center Routes.
Protected by require_permission("alerts.manage").
"""
from typing import Optional, Dict, Any, List
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, distinct, or_

from database.connection import get_db
from auth.permissions import require_permission
from models.user import User
from models.sensor import Sensor
from models.emergency_sms import (
    EmergencyAlert,
    EmergencySMSAuditLog,
    SMSLog,
    SMSDeliveryStatus,
    BroadcastStatus,
)
from services.emergency_service import (
    get_master_status,
    update_system_settings,
    preview_emergency_broadcast,
    execute_emergency_broadcast,
    send_test_sms_message,
    record_audit_log,
)
from services.template_service import (
    get_all_templates,
    get_template_by_id,
    save_or_update_template,
    deactivate_template,
)
from services.ai_message_service import generate_emergency_sms
from services.recipient_service import resolve_recipients_for_alert
from workers.sms_worker import queue_emergency_broadcast
from utils.timeutil import iso

router = APIRouter(prefix="/admin/emergency-sms", tags=["Emergency SMS Admin"])


# ── Pydantic Request Schemas ──────────────────────────────────────────

class ToggleMasterRequest(BaseModel):
    enabled: bool


class SettingsUpdateRequest(BaseModel):
    master_enabled: Optional[bool] = None
    sending_mode: Optional[str] = None
    dynamic_radius_enabled: Optional[bool] = None
    severity_radius_configuration: Optional[Dict[str, float]] = None
    provider_configuration: Optional[Dict[str, Any]] = None


class TemplateUpsertRequest(BaseModel):
    template_id: str = Field(..., min_length=2, max_length=50)
    template_name: str = Field(..., min_length=2, max_length=100)
    severity: str = Field(..., pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    message_content: str = Field(..., min_length=5)


class CalculateRecipientsRequest(BaseModel):
    latitude: Optional[float] = 13.0827
    longitude: Optional[float] = 80.2707
    radius_km: Optional[float] = 5.0
    affected_user_id: Optional[int] = None
    target_area: Optional[str] = None
    target_mode: Optional[str] = "AFFECTED_AREA"


class GenerateAIMessageRequest(BaseModel):
    severity: str = "HIGH"
    location_name: str = "Current Incident Area"
    latitude: float = 13.0827
    longitude: float = 80.2707
    status: str = "active"


class BroadcastPreviewRequest(BaseModel):
    severity: str = "HIGH"
    latitude: float
    longitude: float
    location_name: str = "Incident Area"
    message: str
    sending_mode: str = "manual"
    radius_km: Optional[float] = None
    use_dynamic_radius: bool = True
    affected_user_id: Optional[int] = None
    target_area: Optional[str] = None
    target_mode: Optional[str] = "AFFECTED_AREA"


class ExecuteBroadcastRequest(BaseModel):
    event_id: Optional[str] = None
    severity: str
    latitude: float
    longitude: float
    location_name: str
    radius_km: float
    sending_mode: str = "manual"
    preview_message: str
    generated_message: Optional[str] = None
    affected_user_id: Optional[int] = None
    target_area: Optional[str] = None
    target_mode: Optional[str] = "AFFECTED_AREA"
    estimated_cost: float = 0.0


class TestSMSRequest(BaseModel):
    phone: str
    message: str = "TEST EMERGENCY SMS: This is a verified test message from FloodMonitor Early Warning System."


# ── Route Handlers ─────────────────────────────────────────────────────

@router.get("/status")
def read_status(
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Retrieve full dashboard control metrics."""
    return get_master_status(db)


@router.post("/toggle-master")
def toggle_master(
    req: ToggleMasterRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Toggle Master ON/OFF Switch."""
    admin_id = getattr(current_admin, "id", 1)
    admin_email = getattr(current_admin, "email", "admin@floodmonitor.gov")
    return update_system_settings(
        db, {"master_enabled": req.enabled}, admin_id=admin_id, admin_email=admin_email
    )


@router.get("/settings")
def read_settings(
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Get complete settings configuration."""
    return get_master_status(db)


@router.put("/settings")
def save_settings(
    req: SettingsUpdateRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Update system settings with audit log."""
    admin_id = getattr(current_admin, "id", 1)
    admin_email = getattr(current_admin, "email", "admin@floodmonitor.gov")
    updates = req.model_dump(exclude_unset=True)
    return update_system_settings(db, updates, admin_id=admin_id, admin_email=admin_email)


@router.get("/templates")
def list_templates(
    severity: Optional[str] = None,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """List all active message templates."""
    templates = get_all_templates(db, severity=severity)
    return [
        {
            "id": t.id,
            "template_id": t.template_id,
            "template_name": t.template_name,
            "severity": t.severity.value,
            "message_content": t.message_content,
            "is_active": t.is_active,
            "updated_at": iso(t.updated_at),
        }
        for t in templates
    ]


@router.post("/templates")
def create_template(
    req: TemplateUpsertRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Create or update a template."""
    admin_id = getattr(current_admin, "id", 1)
    tpl = save_or_update_template(
        db,
        template_id=req.template_id,
        template_name=req.template_name,
        severity=req.severity,
        message_content=req.message_content,
        admin_id=admin_id,
    )
    return {
        "success": True,
        "template": {
            "id": tpl.id,
            "template_id": tpl.template_id,
            "template_name": tpl.template_name,
            "severity": tpl.severity.value,
            "message_content": tpl.message_content,
        }
    }


@router.delete("/templates/{template_id}")
def remove_template(
    template_id: str,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Deactivate template."""
    ok = deactivate_template(db, template_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"success": True, "message": "Template deactivated"}


@router.get("/available-areas")
def get_available_areas(
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """
    Returns high-risk monitoring zones, active sensors, and registered user cities.
    Enables one-click selection of target broadcast zones.
    """
    # 1. Predefined standard monitoring zones
    preset_zones = [
        {
            "id": "adyar-basin",
            "name": "Adyar River Basin",
            "city": "Chennai",
            "latitude": 13.0012,
            "longitude": 80.2565,
            "default_radius": 4.0,
            "category": "River Basin",
            "registered_users": 0,
        },
        {
            "id": "velachery-lake",
            "name": "Velachery Lake Zone",
            "city": "Chennai",
            "latitude": 12.9759,
            "longitude": 80.2212,
            "default_radius": 3.5,
            "category": "Flood-Prone Urban",
            "registered_users": 0,
        },
        {
            "id": "guindy-ind",
            "name": "Guindy Industrial Area",
            "city": "Chennai",
            "latitude": 13.0067,
            "longitude": 80.2025,
            "default_radius": 3.0,
            "category": "Urban Lowlands",
            "registered_users": 0,
        },
        {
            "id": "tambaram-south",
            "name": "Tambaram Lowlands",
            "city": "Chennai",
            "latitude": 12.9249,
            "longitude": 80.1000,
            "default_radius": 5.0,
            "category": "Catchment Area",
            "registered_users": 0,
        },
        {
            "id": "chembarambakkam",
            "name": "Chembarambakkam Dam Area",
            "city": "Kanchipuram",
            "latitude": 13.0116,
            "longitude": 80.0163,
            "default_radius": 6.0,
            "category": "Dam Reservoir",
            "registered_users": 0,
        },
        {
            "id": "redhills",
            "name": "Red Hills Reservoir",
            "city": "Tiruvallur",
            "latitude": 13.1932,
            "longitude": 80.1788,
            "default_radius": 5.0,
            "category": "Dam Reservoir",
            "registered_users": 0,
        },
        {
            "id": "bidar-floodplain",
            "name": "Bidar District Flood Plain",
            "city": "Bidar",
            "latitude": 17.9104,
            "longitude": 77.5199,
            "default_radius": 8.0,
            "category": "River Catchment",
            "registered_users": 0,
        },
    ]

    # 2. Sensors from database
    sensors = db.query(Sensor).filter(Sensor.is_active.is_(True)).all()
    sensor_areas = []
    for s in sensors:
        if s.latitude and s.longitude:
            sensor_areas.append({
                "id": f"sensor-{s.id}",
                "name": s.name + (f" ({s.location})" if s.location else ""),
                "city": s.location or "Monitoring Station",
                "latitude": float(s.latitude),
                "longitude": float(s.longitude),
                "default_radius": 3.0,
                "category": "Telemetry Sensor",
                "registered_users": 0,
            })

    # 3. Registered User Cities & counts
    user_city_rows = db.query(
        User.city,
        func.count(User.id).label("user_count"),
        func.avg(User.latitude).label("avg_lat"),
        func.avg(User.longitude).label("avg_lon")
    ).filter(
        User.is_active.is_(True),
        User.city.isnot(None),
        User.city != ""
    ).group_by(User.city).all()

    user_areas = []
    for row in user_city_rows:
        city_name = str(row[0]).strip()
        avg_lat = float(row[2]) if row[2] is not None else 13.0827
        avg_lon = float(row[3]) if row[3] is not None else 80.2707
        user_areas.append({
            "id": f"city-{city_name.lower().replace(' ', '-')}",
            "name": f"{city_name} (Registered Area)",
            "city": city_name,
            "latitude": avg_lat,
            "longitude": avg_lon,
            "default_radius": 5.0,
            "category": "Citizen Community",
            "registered_users": int(row[1]),
        })

    return {
        "presets": preset_zones,
        "sensors": sensor_areas,
        "user_cities": user_areas,
        "all_areas": preset_zones + sensor_areas + user_areas,
    }


@router.get("/search-area")
def search_area(
    query: str = Query(..., min_length=2),
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Search for locations by area name, city, or neighborhood."""
    results = []
    q_lower = query.strip().lower()

    # 1. Match local users by city or address
    matched_users = db.query(User).filter(
        (User.city.ilike(f"%{q_lower}%")) | (User.address.ilike(f"%{q_lower}%"))
    ).all()
    if matched_users:
        valid_coords = [(u.latitude, u.longitude) for u in matched_users if u.latitude and u.longitude]
        avg_lat = sum(c[0] for c in valid_coords) / len(valid_coords) if valid_coords else 13.0827
        avg_lon = sum(c[1] for c in valid_coords) / len(valid_coords) if valid_coords else 80.2707
        results.append({
            "name": query.title(),
            "display_name": f"{query.title()} (Matches {len(matched_users)} registered citizen{'s' if len(matched_users) > 1 else ''})",
            "latitude": avg_lat,
            "longitude": avg_lon,
            "category": "Registered Citizens",
            "matched_user_count": len(matched_users),
        })

    # 2. Check preset areas
    for preset in [
        {"name": "Adyar", "display_name": "Adyar River Basin, Chennai", "latitude": 13.0012, "longitude": 80.2565},
        {"name": "Velachery", "display_name": "Velachery Lake Zone, Chennai", "latitude": 12.9759, "longitude": 80.2212},
        {"name": "Guindy", "display_name": "Guindy Industrial Area, Chennai", "latitude": 13.0067, "longitude": 80.2025},
        {"name": "Tambaram", "display_name": "Tambaram Lowlands, Chennai", "latitude": 12.9249, "longitude": 80.1000},
        {"name": "Chembarambakkam", "display_name": "Chembarambakkam Dam, Kanchipuram", "latitude": 13.0116, "longitude": 80.0163},
        {"name": "Red Hills", "display_name": "Red Hills Reservoir, Tiruvallur", "latitude": 13.1932, "longitude": 80.1788},
        {"name": "Bidar", "display_name": "Bidar District Flood Plain, Karnataka", "latitude": 17.9104, "longitude": 77.5199},
    ]:
        if q_lower in preset["name"].lower() or preset["name"].lower() in q_lower:
            results.append({
                "name": preset["name"],
                "display_name": preset["display_name"],
                "latitude": preset["latitude"],
                "longitude": preset["longitude"],
                "category": "Monitoring Zone",
                "matched_user_count": 0,
            })

    # 3. Online geocoding via OpenStreetMap Nominatim
    try:
        res = httpx.get(
            f"https://nominatim.openstreetmap.org/search?q={query}&format=jsonv2&limit=4&addressdetails=1",
            headers={"User-Agent": "FloodMonitor/1.0 (Emergency SMS Broadcast)"},
            timeout=3.0,
        )
        if res.status_code == 200:
            for item in res.json():
                results.append({
                    "name": item.get("name") or query.title(),
                    "display_name": item.get("display_name"),
                    "latitude": float(item.get("lat")),
                    "longitude": float(item.get("lon")),
                    "category": item.get("type", "Location").replace("_", " ").title(),
                    "matched_user_count": 0,
                })
    except Exception:
        pass

    return results


@router.get("/reverse-geocode")
def reverse_geocode(
    lat: float = Query(...),
    lon: float = Query(...),
    current_admin=Depends(require_permission("alerts.manage")),
):
    """Convert GPS coordinates to human-readable area name."""
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat}&lon={lon}&zoom=14&addressdetails=1"
        res = httpx.get(
            url,
            headers={"User-Agent": "FloodMonitor/1.0 (Emergency SMS Broadcast)"},
            timeout=3.0,
        )
        if res.status_code == 200:
            data = res.json()
            addr = data.get("address", {})
            locality = addr.get("suburb") or addr.get("neighbourhood") or addr.get("village") or addr.get("quarter") or ""
            city = addr.get("city") or addr.get("town") or addr.get("county") or ""
            state = addr.get("state") or ""
            parts = [p.strip() for p in [locality, city, state] if p and p.strip()]
            area_name = ", ".join(parts[:2]) if parts else "Detected Location"
            return {"area_name": area_name, "details": addr}
    except Exception:
        pass
    return {"area_name": f"Location ({round(lat, 4)}, {round(lon, 4)})", "details": {}}


@router.post("/calculate-recipients")
def calculate_recipients(
    req: CalculateRecipientsRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Calculate recipient summary for given radius, coordinates, or target area."""
    return resolve_recipients_for_alert(
        db,
        incident_lat=req.latitude or 13.0827,
        incident_lon=req.longitude or 80.2707,
        radius_km=req.radius_km or 5.0,
        affected_user_id=req.affected_user_id,
        target_area=req.target_area,
        target_mode=req.target_mode,
    )


@router.post("/generate-ai-message")
def generate_ai(
    req: GenerateAIMessageRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Generate concise emergency SMS using live sensor telemetry & AI."""
    return generate_emergency_sms(
        db=db,
        severity=req.severity,
        location_name=req.location_name,
        latitude=req.latitude,
        longitude=req.longitude,
        status=req.status,
    )


@router.post("/preview-broadcast")
def preview_broadcast(
    req: BroadcastPreviewRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Preview broadcast substitution, segments, and recipient breakdown."""
    return preview_emergency_broadcast(
        db=db,
        severity=req.severity,
        latitude=req.latitude,
        longitude=req.longitude,
        location_name=req.location_name,
        message=req.message,
        sending_mode=req.sending_mode,
        radius_km=req.radius_km,
        use_dynamic_radius=req.use_dynamic_radius,
        affected_user_id=req.affected_user_id,
        target_area=req.target_area,
        target_mode=req.target_mode,
    )


@router.post("/broadcast")
def trigger_broadcast(
    req: ExecuteBroadcastRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Approve and dispatch emergency broadcast."""
    admin_id = getattr(current_admin, "id", 1)
    admin_email = getattr(current_admin, "email", "admin@floodmonitor.gov")
    return execute_emergency_broadcast(
        db=db,
        preview_data=req.model_dump(),
        admin_id=admin_id,
        admin_email=admin_email,
    )


@router.post("/test-sms")
def test_sms(
    req: TestSMSRequest,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Send test SMS to admin's verified phone number."""
    admin_id = getattr(current_admin, "id", 1)
    admin_email = getattr(current_admin, "email", "admin@floodmonitor.gov")
    return send_test_sms_message(
        db=db,
        phone=req.phone,
        message=req.message,
        admin_id=admin_id,
        admin_email=admin_email,
    )


@router.get("/history")
def broadcast_history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    severity: Optional[str] = None,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Retrieve history of emergency broadcasts and deliveries."""
    query = db.query(EmergencyAlert)
    if severity:
        query = query.filter(EmergencyAlert.severity == severity.upper())

    total = query.count()
    alerts = query.order_by(desc(EmergencyAlert.created_at)).offset(offset).limit(limit).all()

    items = []
    for a in alerts:
        items.append({
            "id": a.id,
            "event_id": a.event_id,
            "severity": a.severity.value,
            "status": a.status,
            "latitude": a.latitude,
            "longitude": a.longitude,
            "location_name": a.location_name,
            "radius_km": a.radius_km,
            "sending_mode": a.sending_mode,
            "approved_message": a.approved_message,
            "broadcast_status": a.broadcast_status.value,
            "total_recipients": a.total_recipients,
            "total_sent": a.total_sent,
            "total_failed": a.total_failed,
            "total_pending": a.total_pending,
            "estimated_cost": a.estimated_cost,
            "created_at": iso(a.created_at),
            "broadcast_at": iso(a.broadcast_at) if a.broadcast_at else None,
        })

    return {"total": total, "items": items}


@router.get("/audit-logs")
def get_audit_trail(
    limit: int = Query(50, ge=1, le=200),
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Retrieve audit history of SMS admin actions."""
    logs = db.query(EmergencySMSAuditLog).order_by(
        desc(EmergencySMSAuditLog.timestamp)
    ).limit(limit).all()

    return [
        {
            "id": l.id,
            "admin_id": l.admin_id,
            "admin_email": l.admin_email,
            "action": l.action,
            "previous_value": l.previous_value,
            "new_value": l.new_value,
            "timestamp": iso(l.timestamp),
        }
        for l in logs
    ]


@router.post("/retry-failed/{alert_id}")
def retry_failed(
    alert_id: int,
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """Retry failed SMS dispatches for a specific alert."""
    admin_id = getattr(current_admin, "id", 1)
    admin_email = getattr(current_admin, "email", "admin@floodmonitor.gov")

    alert = db.query(EmergencyAlert).filter(EmergencyAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    failed_logs = db.query(SMSLog).filter(
        SMSLog.alert_id == alert_id,
        SMSLog.delivery_status == SMSDeliveryStatus.FAILED,
    ).all()

    if not failed_logs:
        return {"message": "No failed recipients found for this alert."}

    recipients_to_retry = [
        {"user_id": l.user_id, "phone": l.phone_number}
        for l in failed_logs
    ]

    from services.emergency_service import get_or_create_settings
    settings = get_or_create_settings(db)

    # Launch worker for failed items
    queue_emergency_broadcast(
        alert_id=alert.id,
        recipients=recipients_to_retry,
        message_text=alert.approved_message,
        provider_config=settings.provider_configuration or {},
    )

    record_audit_log(
        db, admin_id, admin_email, "RETRY_FAILED_SMS",
        new_value={"alert_id": alert_id, "count": len(recipients_to_retry)}
    )

    return {"success": True, "message": f"Retrying {len(recipients_to_retry)} failed dispatches."}


@router.get("/registered-users")
def get_registered_users(
    search: Optional[str] = None,
    location: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_admin=Depends(require_permission("alerts.manage")),
    db: Session = Depends(get_db)
):
    """
    Retrieve registered users for emergency SMS recipient management:
    Includes total registered users, users with valid mobile numbers, users with saved locations,
    distinct cities list, and the filtered user list.
    """
    base_query = db.query(User).filter(User.is_active.is_(True))
    total_registered = base_query.count()

    total_with_phone = base_query.filter(User.phone.isnot(None), User.phone != "").count()
    total_with_location = base_query.filter(
        ((User.city.isnot(None)) & (User.city != "")) |
        ((User.address.isnot(None)) & (User.address != ""))
    ).count()

    city_rows = db.query(distinct(User.city)).filter(
        User.is_active.is_(True),
        User.city.isnot(None),
        User.city != ""
    ).all()
    cities = sorted([r[0].strip() for r in city_rows if r[0] and r[0].strip()])

    query = db.query(User).filter(User.is_active.is_(True))
    if location and location != "all":
        loc_term = f"%{location.strip()}%"
        query = query.filter(
            or_(User.city.ilike(loc_term), User.state.ilike(loc_term), User.address.ilike(loc_term))
        )
    if search and search.strip():
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.full_name.ilike(s),
                User.email.ilike(s),
                User.phone.ilike(s),
                User.city.ilike(s),
                User.address.ilike(s),
            )
        )

    total_filtered = query.count()
    users = query.order_by(desc(User.created_at)).offset(offset).limit(limit).all()

    user_items = []
    for u in users:
        loc = ", ".join(filter(None, [u.city, u.state])) if (u.city or u.state) else (u.address or "Not specified")
        from utils.message_validator import sanitize_phone_number
        sanitized = sanitize_phone_number(u.phone)
        user_items.append({
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "phone": u.phone,
            "sanitized_phone": sanitized,
            "has_valid_phone": bool(sanitized),
            "location": loc,
            "city": u.city or "",
            "state": u.state or "",
            "address": u.address or "",
            "role": u.role.value if hasattr(u.role, "value") else str(u.role),
            "notification_enabled": bool(u.notification_enabled),
            "created_at": iso(u.created_at),
        })

    return {
        "total": total_filtered,
        "total_registered": total_registered,
        "total_with_phone": total_with_phone,
        "total_with_location": total_with_location,
        "cities": cities,
        "users": user_items,
    }
