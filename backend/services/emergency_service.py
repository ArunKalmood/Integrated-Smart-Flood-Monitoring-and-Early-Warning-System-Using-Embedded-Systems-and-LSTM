"""
Emergency SMS System Core Coordinator Service.
Handles settings, audit logging, broadcast orchestration, duplicate prevention, and test dispatches.
"""
import os
import uuid
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from fastapi import HTTPException

from models.emergency_sms import (
    EmergencySMSSetting,
    EmergencyAlert,
    SMSLog,
    EmergencySMSAuditLog,
    BroadcastSeverity,
    BroadcastStatus,
    SMSDeliveryStatus,
)
from services.recipient_service import resolve_recipients_for_alert
from services.sms_service import get_sms_provider, estimate_sms_cost
from workers.sms_worker import queue_emergency_broadcast
from utils.message_validator import (
    calculate_sms_segments,
    substitute_placeholders,
    validate_placeholders,
    sanitize_phone_number,
)
from utils.timeutil import utc_now, iso

log = logging.getLogger(__name__)


def get_or_create_settings(db: Session) -> EmergencySMSSetting:
    """Retrieve settings row or create default if none exists."""
    setting = db.query(EmergencySMSSetting).first()
    if not setting:
        setting = EmergencySMSSetting(
            master_enabled=False,
            sending_mode="manual",
            dynamic_radius_enabled=True,
            severity_radius_configuration={
                "LOW": 1.0,
                "MEDIUM": 3.0,
                "HIGH": 5.0,
                "CRITICAL": 10.0,
            },
            provider_configuration={
                "provider": os.getenv("SMS_PROVIDER", "exotel"),
                "cost_per_sms": 0.25,
                "test_phone": "",
            },
        )
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


def record_audit_log(
    db: Session,
    admin_id: int,
    admin_email: str,
    action: str,
    previous_value: Optional[Any] = None,
    new_value: Optional[Any] = None,
) -> EmergencySMSAuditLog:
    """Append immutable audit log entry for administrative actions."""
    audit = EmergencySMSAuditLog(
        admin_id=admin_id,
        admin_email=admin_email,
        action=action,
        previous_value=previous_value,
        new_value=new_value,
        timestamp=utc_now(),
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)
    return audit


def get_master_status(db: Session) -> Dict[str, Any]:
    """Retrieve full system status and counts for the Admin Dashboard."""
    settings = get_or_create_settings(db)
    provider_config = settings.provider_configuration or {}

    provider = get_sms_provider(
        provider_type=provider_config.get("provider", os.getenv("SMS_PROVIDER", "exotel")),
        cost_per_sms=provider_config.get("cost_per_sms", 0.25),
    )
    conn_status = provider.check_connection()

    # Aggregate stats from sms_logs
    total_sent = db.query(func.count(SMSLog.id)).filter(
        SMSLog.delivery_status.in_([SMSDeliveryStatus.SENT, SMSDeliveryStatus.DELIVERED])
    ).scalar() or 0

    total_failed = db.query(func.count(SMSLog.id)).filter(
        SMSLog.delivery_status == SMSDeliveryStatus.FAILED
    ).scalar() or 0

    total_pending = db.query(func.count(SMSLog.id)).filter(
        SMSLog.delivery_status == SMSDeliveryStatus.PENDING
    ).scalar() or 0

    last_alert = db.query(EmergencyAlert).filter(
        EmergencyAlert.broadcast_at.isnot(None)
    ).order_by(desc(EmergencyAlert.broadcast_at)).first()

    return {
        "master_enabled": settings.master_enabled,
        "sending_mode": settings.sending_mode,
        "dynamic_radius_enabled": settings.dynamic_radius_enabled,
        "severity_radius_configuration": settings.severity_radius_configuration,
        "provider_configuration": {
            "provider": provider_config.get("provider", os.getenv("SMS_PROVIDER", "exotel")),
            "cost_per_sms": provider_config.get("cost_per_sms", 0.25),
            "test_phone": provider_config.get("test_phone", ""),
            "has_credentials": provider.is_configured() if hasattr(provider, "is_configured") else True,
        },
        "provider_connection": conn_status,
        "total_sent": total_sent,
        "total_failed": total_failed,
        "total_pending": total_pending,
        "last_broadcast_time": iso(last_alert.broadcast_at) if last_alert else None,
        "updated_at": iso(settings.updated_at),
    }


def update_system_settings(
    db: Session,
    updates: Dict[str, Any],
    admin_id: int,
    admin_email: str
) -> Dict[str, Any]:
    """Update settings with audit logging."""
    setting = get_or_create_settings(db)
    prev_state = {
        "master_enabled": setting.master_enabled,
        "sending_mode": setting.sending_mode,
        "dynamic_radius_enabled": setting.dynamic_radius_enabled,
        "severity_radius_configuration": setting.severity_radius_configuration,
        "provider_configuration": setting.provider_configuration,
    }

    if "master_enabled" in updates:
        setting.master_enabled = bool(updates["master_enabled"])
    if "sending_mode" in updates and updates["sending_mode"] in ["manual", "ai"]:
        setting.sending_mode = updates["sending_mode"]
    if "dynamic_radius_enabled" in updates:
        setting.dynamic_radius_enabled = bool(updates["dynamic_radius_enabled"])
    if "severity_radius_configuration" in updates and isinstance(updates["severity_radius_configuration"], dict):
        setting.severity_radius_configuration = updates["severity_radius_configuration"]
    if "provider_configuration" in updates and isinstance(updates["provider_configuration"], dict):
        current_p = dict(setting.provider_configuration or {})
        current_p.update(updates["provider_configuration"])
        setting.provider_configuration = current_p

    setting.updated_by = admin_id
    db.commit()
    db.refresh(setting)

    record_audit_log(
        db, admin_id, admin_email, "UPDATE_SETTINGS",
        previous_value=prev_state, new_value=updates
    )
    return get_master_status(db)


def get_effective_radius(
    db: Session,
    severity: str,
    manual_radius: Optional[float] = None,
    use_dynamic: bool = True
) -> float:
    """Calculate effective radius based on severity or manual input."""
    if not use_dynamic and manual_radius and manual_radius > 0:
        return float(manual_radius)

    settings = get_or_create_settings(db)
    config = settings.severity_radius_configuration or {}
    sev = severity.upper()
    return float(config.get(sev, 5.0))


def preview_emergency_broadcast(
    db: Session,
    severity: str,
    latitude: float,
    longitude: float,
    location_name: str,
    message: str,
    sending_mode: str = "manual",
    radius_km: Optional[float] = None,
    use_dynamic_radius: bool = True,
    affected_user_id: Optional[int] = None,
    target_area: Optional[str] = None,
    target_mode: Optional[str] = "AFFECTED_AREA",
) -> Dict[str, Any]:
    """Generate broadcast preview including substituted message, recipient breakdown and cost."""
    effective_radius = get_effective_radius(
        db, severity, manual_radius=radius_km, use_dynamic=use_dynamic_radius
    )

    # Substitute dynamic placeholders
    temp_event_id = f"EMG-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}-{uuid.uuid4().hex[:6].upper()}"
    context = {
        "severity": severity.upper(),
        "status": "ACTIVE",
        "location": location_name,
        "latitude": round(latitude, 4),
        "longitude": round(longitude, 4),
        "radius": effective_radius,
        "time": datetime.now(timezone.utc).strftime("%d-%b %H:%M UTC"),
        "alert_id": temp_event_id,
    }

    final_message, missing_phs = substitute_placeholders(message, context)

    # Recipient breakdown (spatial radius, area name matching, or all users)
    resolved_area = target_area or location_name
    recipient_info = resolve_recipients_for_alert(
        db,
        latitude,
        longitude,
        effective_radius,
        affected_user_id=affected_user_id,
        target_area=resolved_area,
        target_mode=target_mode,
    )

    # Segment and Cost calculation
    seg_info = calculate_sms_segments(final_message)
    settings = get_or_create_settings(db)
    cost_per_sms = (settings.provider_configuration or {}).get("cost_per_sms", 0.25)
    estimated_cost = estimate_sms_cost(
        recipient_info["total_eligible"], seg_info["segments"], cost_per_sms=cost_per_sms
    )

    return {
        "event_id": temp_event_id,
        "severity": severity.upper(),
        "status": "ACTIVE",
        "latitude": latitude,
        "longitude": longitude,
        "location_name": location_name,
        "target_area": resolved_area,
        "radius_km": effective_radius,
        "sending_mode": sending_mode,
        "raw_message": message,
        "preview_message": final_message,
        "missing_placeholders": missing_phs,
        "segments": seg_info["segments"],
        "char_count": seg_info["char_count"],
        "is_unicode": seg_info["is_unicode"],
        "total_eligible_recipients": recipient_info["total_eligible"],
        "affected_registered": recipient_info["affected_registered"],
        "nearby_registered": recipient_info["nearby_registered"],
        "area_matched_registered": recipient_info.get("area_matched_registered", 0),
        "opted_out_count": recipient_info["opted_out_count"],
        "invalid_phone_count": recipient_info["invalid_phone_count"],
        "recipients": recipient_info.get("recipients", []),
        "target_mode": recipient_info.get("target_mode", target_mode),
        "estimated_cost": estimated_cost,
        "cost_per_sms": cost_per_sms,
    }


def execute_emergency_broadcast(
    db: Session,
    preview_data: Dict[str, Any],
    admin_id: int,
    admin_email: str
) -> Dict[str, Any]:
    """
    Approve and trigger bulk SMS broadcast.
    Guards:
    1. Master enabled check.
    2. Duplicate event check.
    3. Valid recipient presence.
    """
    settings = get_or_create_settings(db)
    if not settings.master_enabled:
        raise HTTPException(
            status_code=403,
            detail="Emergency SMS broadcasting is disabled at the Master Switch. Enable it to broadcast."
        )

    event_id = preview_data.get("event_id")
    if not event_id:
        event_id = f"EMG-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}-{uuid.uuid4().hex[:6].upper()}"

    # Duplicate Prevention
    existing = db.query(EmergencyAlert).filter(EmergencyAlert.event_id == event_id).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"An emergency broadcast with Event ID '{event_id}' has already been registered."
        )

    # Re-evaluate recipients securely on backend
    lat = float(preview_data["latitude"])
    lon = float(preview_data["longitude"])
    radius = float(preview_data["radius_km"])
    affected_user_id = preview_data.get("affected_user_id")

    target_area = preview_data.get("target_area") or preview_data.get("location_name")
    target_mode = preview_data.get("target_mode", "AFFECTED_AREA")
    recipient_info = resolve_recipients_for_alert(
        db, lat, lon, radius, affected_user_id=affected_user_id, target_area=target_area, target_mode=target_mode
    )

    if recipient_info["total_eligible"] == 0:
        raise HTTPException(
            status_code=400,
            detail="No eligible registered recipients found for this emergency area."
        )

    approved_message = preview_data.get("preview_message") or preview_data.get("approved_message")
    if not approved_message or not approved_message.strip():
        raise HTTPException(status_code=400, detail="Cannot broadcast an empty message.")

    severity_str = preview_data.get("severity", "HIGH").upper()
    try:
        sev_enum = BroadcastSeverity(severity_str)
    except ValueError:
        sev_enum = BroadcastSeverity.HIGH

    # Create Alert Record
    alert = EmergencyAlert(
        event_id=event_id,
        severity=sev_enum,
        status="active",
        latitude=lat,
        longitude=lon,
        location_name=preview_data.get("location_name", "Incident Area"),
        radius_km=radius,
        sending_mode=preview_data.get("sending_mode", "manual"),
        generated_message=preview_data.get("generated_message"),
        approved_message=approved_message,
        approved_by=admin_id,
        broadcast_status=BroadcastStatus.AWAITING_APPROVAL,
        total_recipients=recipient_info["total_eligible"],
        total_pending=recipient_info["total_eligible"],
        estimated_cost=preview_data.get("estimated_cost", 0.0),
        affected_user_id=affected_user_id,
        created_at=utc_now(),
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)

    # Launch background worker
    queue_emergency_broadcast(
        alert_id=alert.id,
        recipients=recipient_info["recipients"],
        message_text=approved_message,
        provider_config=settings.provider_configuration or {},
    )

    record_audit_log(
        db, admin_id, admin_email, "BROADCAST_EMERGENCY_SMS",
        new_value={
            "alert_id": alert.id,
            "event_id": event_id,
            "severity": sev_enum.value,
            "total_recipients": alert.total_recipients,
            "radius_km": radius,
        }
    )

    return {
        "success": True,
        "message": f"Emergency broadcast initiated for {alert.total_recipients} recipients.",
        "alert_id": alert.id,
        "event_id": event_id,
        "status": "broadcasting",
        "total_recipients": alert.total_recipients,
    }


def send_test_sms_message(
    db: Session,
    phone: str,
    message: str,
    admin_id: int,
    admin_email: str
) -> Dict[str, Any]:
    """Send test SMS directly to admin number."""
    sanitized = sanitize_phone_number(phone)
    if not sanitized:
        raise HTTPException(status_code=400, detail="Invalid phone number provided for test SMS.")

    settings = get_or_create_settings(db)
    provider_config = settings.provider_configuration or {}

    provider = get_sms_provider(
        provider_type=provider_config.get("provider", os.getenv("SMS_PROVIDER", "exotel")),
        cost_per_sms=provider_config.get("cost_per_sms", 0.25),
    )

    res = provider.send_sms(phone=sanitized, message=message)

    record_audit_log(
        db, admin_id, admin_email, "TEST_SMS",
        new_value={"phone": sanitized, "provider": provider_config.get("provider", "mock"), "result": res}
    )
    return res
