"""
SMS Gateway Webhook & Health Endpoints.
"""
from typing import Dict, Any
from fastapi import APIRouter, Request, Depends, HTTPException
from sqlalchemy.orm import Session

from database.connection import get_db
from models.emergency_sms import SMSLog, SMSDeliveryStatus
from services.emergency_service import get_or_create_settings
from services.sms_service import get_sms_provider
from utils.timeutil import utc_now

router = APIRouter(prefix="/sms", tags=["SMS Gateway"])


@router.get("/health")
def sms_health(db: Session = Depends(get_db)):
    """Check SMS subsystem connection and provider configuration status."""
    settings = get_or_create_settings(db)
    provider_config = settings.provider_configuration or {}
    provider = get_sms_provider(
        provider_type=provider_config.get("provider", "exotel"),
        cost_per_sms=provider_config.get("cost_per_sms", 0.25),
    )
    conn = provider.check_connection()
    return {
        "status": "healthy" if conn.get("connected") else "warning",
        "master_enabled": settings.master_enabled,
        "provider": conn,
    }


@router.post("/webhook")
async def provider_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Webhook handler for provider delivery status reports.
    Updates sms_logs delivery_status when callbacks arrive.
    """
    try:
        data = await request.json()
    except Exception:
        data = dict(await request.form())

    req_id = data.get("SmsSid") or data.get("Sid") or data.get("request_id") or data.get("MessageSid") or data.get("id")
    status_str = str(data.get("Status") or data.get("status") or "").lower()
    detailed_status = data.get("DetailedStatus") or data.get("detailed_status") or ""

    if req_id:
        log_entry = db.query(SMSLog).filter(SMSLog.provider_request_id == req_id).first()
        if log_entry:
            if status_str in ["delivered", "success"]:
                log_entry.delivery_status = SMSDeliveryStatus.DELIVERED
                log_entry.delivered_at = utc_now()
            elif status_str in ["sent", "queued", "sending"]:
                log_entry.delivery_status = SMSDeliveryStatus.SENT
                log_entry.sent_at = utc_now()
            elif status_str in ["failed", "undelivered", "rejected"]:
                log_entry.delivery_status = SMSDeliveryStatus.FAILED
                err_detail = detailed_status or data.get("error") or data.get("reason") or "Delivery failed"
                log_entry.failure_reason = str(err_detail)
            db.commit()

    return {"status": "received"}
