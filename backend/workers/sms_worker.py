"""
Background SMS processing worker.
Dispatches bulk SMS notifications without blocking the API or the flood prediction pipeline.
"""
import threading
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone

from database.connection import SessionLocal
from models.emergency_sms import (
    EmergencyAlert,
    SMSLog,
    BroadcastStatus,
    SMSDeliveryStatus,
    EmergencySMSSetting,
)
from services.sms_service import get_sms_provider
from utils.timeutil import utc_now
from utils.message_validator import calculate_sms_segments

log = logging.getLogger(__name__)


def _dispatch_worker_task(
    alert_id: int,
    recipients: List[Dict[str, Any]],
    message_text: str,
    provider_config: Dict[str, Any],
):
    """
    Background worker function executed in an isolated thread.
    Opens its own clean database session.
    """
    log.info("[SMS Worker] Starting dispatch for Alert ID %d to %d recipients", alert_id, len(recipients))
    db = SessionLocal()
    try:
        alert = db.query(EmergencyAlert).filter(EmergencyAlert.id == alert_id).first()
        if not alert:
            log.error("[SMS Worker] Alert ID %d not found, aborting dispatch", alert_id)
            return

        alert.broadcast_status = BroadcastStatus.BROADCASTING
        db.commit()

        # Initialize provider
        provider_name = provider_config.get("provider", "mock")
        provider = get_sms_provider(
            provider_type=provider_name,
            cost_per_sms=provider_config.get("cost_per_sms", 0.25),
        )

        cost_per_sms = float(provider_config.get("cost_per_sms", 0.25))
        seg_info = calculate_sms_segments(message_text)
        segments = seg_info["segments"]

        # Prevent duplicate dispatches to the same phone/user for this alert
        already_delivered = {
            row[0] for row in db.query(SMSLog.phone_number).filter(
                SMSLog.alert_id == alert.id,
                SMSLog.delivery_status == SMSDeliveryStatus.DELIVERED
            ).all() if row[0]
        }

        unique_recipients = []
        seen_phones = set()
        for r in recipients:
            ph = r.get("phone")
            if not ph or ph in already_delivered or ph in seen_phones:
                continue
            seen_phones.add(ph)
            unique_recipients.append(r)

        sent_count = 0
        failed_count = 0

        # Dispatch in batches of 50 for optimal provider throughput
        batch_size = 50
        for i in range(0, len(unique_recipients), batch_size):
            batch = unique_recipients[i:i + batch_size]
            phones = [r["phone"] for r in batch if r.get("phone")]

            # Call provider
            try:
                res = provider.send_bulk_sms(phones=phones, message=message_text)
            except Exception as exc:
                log.exception("[SMS Worker] Bulk dispatch error: %s", exc)
                res = {"success": False, "error": str(exc), "dispatches": []}

            dispatches_map = {
                d.get("phone"): d
                for d in res.get("dispatches", [])
                if d.get("phone")
            }

            for r in batch:
                u_id = r.get("user_id")
                phone = r.get("phone")
                d_info = dispatches_map.get(phone) or {}
                item_success = bool(d_info.get("success", res.get("success", False)))
                req_id = d_info.get("request_id") or res.get("request_id") or res.get("batch_id")
                err_detail = d_info.get("error") or res.get("error")

                # If mock provider, mark delivered. If live gateway, mark SENT (queued/sent), not DELIVERED
                if item_success:
                    if provider_name == "mock":
                        d_status = SMSDeliveryStatus.DELIVERED
                        d_at = utc_now()
                    else:
                        d_status = SMSDeliveryStatus.SENT
                        d_at = None
                    sent_count += 1
                else:
                    d_status = SMSDeliveryStatus.FAILED
                    d_at = None
                    failed_count += 1

                sms_log = SMSLog(
                    alert_id=alert.id,
                    user_id=u_id,
                    phone_number=phone,
                    message_content=message_text,
                    provider_name=provider_name,
                    provider_request_id=req_id,
                    delivery_status=d_status,
                    failure_reason=None if item_success else str(err_detail or "Dispatch failed"),
                    segments_count=segments,
                    cost=cost_per_sms * segments if item_success else 0.0,
                    sent_at=utc_now() if item_success else None,
                    delivered_at=d_at,
                )
                db.add(sms_log)

            db.commit()

        # Update Alert Final Status
        alert.total_sent = sent_count
        alert.total_failed = failed_count
        alert.total_pending = 0
        alert.broadcast_status = BroadcastStatus.COMPLETED if sent_count > 0 else BroadcastStatus.FAILED
        alert.broadcast_at = utc_now()
        db.commit()
        log.info("[SMS Worker] Completed dispatch for Alert ID %d: %d sent, %d failed", alert_id, sent_count, failed_count)

    except Exception as exc:
        log.exception("[SMS Worker] Fatal error processing alert %d: %s", alert_id, exc)
        try:
            alert = db.query(EmergencyAlert).filter(EmergencyAlert.id == alert_id).first()
            if alert:
                alert.broadcast_status = BroadcastStatus.FAILED
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def queue_emergency_broadcast(
    alert_id: int,
    recipients: List[Dict[str, Any]],
    message_text: str,
    provider_config: Dict[str, Any],
) -> threading.Thread:
    """
    Launch asynchronous thread to process and deliver emergency SMS.
    Returns the running thread.
    """
    thread = threading.Thread(
        target=_dispatch_worker_task,
        args=(alert_id, recipients, message_text, provider_config),
        daemon=True,
        name=f"sms-worker-alert-{alert_id}",
    )
    thread.start()
    return thread
