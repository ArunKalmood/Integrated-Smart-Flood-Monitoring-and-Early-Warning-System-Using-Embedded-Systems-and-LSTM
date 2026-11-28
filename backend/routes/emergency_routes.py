"""
Public / Citizen Emergency Routes.
Allows looking up active emergency warnings in proximity.
"""
from typing import Optional, List
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc

from database.connection import get_db
from models.emergency_sms import EmergencyAlert, BroadcastStatus
from utils.geo_utils import is_within_radius, is_valid_coordinates
from utils.timeutil import iso

router = APIRouter(prefix="/emergency", tags=["Emergency Alerts"])


@router.get("/active-alerts")
def get_active_emergency_alerts(
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Get active broadcast emergency alerts.
    If lat and lon are supplied, filters to alerts within whose impact radius the user is located.
    """
    alerts = db.query(EmergencyAlert).filter(
        EmergencyAlert.status == "active",
        EmergencyAlert.broadcast_status.in_([BroadcastStatus.BROADCASTING, BroadcastStatus.COMPLETED]),
    ).order_by(desc(EmergencyAlert.created_at)).all()

    results = []
    for a in alerts:
        in_area = True
        if is_valid_coordinates(lat, lon):
            in_area = is_within_radius(a.latitude, a.longitude, lat, lon, a.radius_km)

        if in_area:
            results.append({
                "event_id": a.event_id,
                "severity": a.severity.value,
                "status": a.status,
                "location_name": a.location_name,
                "latitude": a.latitude,
                "longitude": a.longitude,
                "radius_km": a.radius_km,
                "message": a.approved_message,
                "broadcast_at": iso(a.broadcast_at) if a.broadcast_at else iso(a.created_at),
            })

    return results


@router.get("/alerts/{event_id}")
def get_alert_by_event(event_id: str, db: Session = Depends(get_db)):
    """Look up an emergency alert by its unique Event ID."""
    alert = db.query(EmergencyAlert).filter(EmergencyAlert.event_id == event_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Emergency alert event not found")

    return {
        "event_id": alert.event_id,
        "severity": alert.severity.value,
        "status": alert.status,
        "location_name": alert.location_name,
        "latitude": alert.latitude,
        "longitude": alert.longitude,
        "radius_km": alert.radius_km,
        "message": alert.approved_message,
        "broadcast_status": alert.broadcast_status.value,
        "broadcast_at": iso(alert.broadcast_at) if alert.broadcast_at else None,
    }
