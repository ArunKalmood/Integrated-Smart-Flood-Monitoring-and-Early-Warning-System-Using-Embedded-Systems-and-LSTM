"""
Notification service — email, SMS (Exotel), Firebase push notifications
"""
import logging
from services.sms_service import get_sms_provider

log = logging.getLogger(__name__)


class NotificationService:
    async def send_email(self, to: str, subject: str, body: str):
        """Future: SMTP email via SMTP_HOST/PORT/USER/PASS in .env"""
        pass

    async def send_sms(self, to: str, message: str):
        """Send an SMS via configured SMS provider (Exotel / Mock).
        Returns silently on configuration or provider errors — never raises."""
        try:
            provider = get_sms_provider()
            res = provider.send_sms(phone=to, message=message)
            if res.get("success"):
                log.info("SMS submitted to provider for %s (id=%s)", to, res.get("request_id"))
            else:
                log.warning("SMS submission failed for %s: %s", to, res.get("error"))
        except Exception as exc:
            log.error("Failed to send SMS to %s: %s", to, exc)

    async def send_push(self, device_token: str, title: str, body: str):
        """Future: Firebase FCM via FCM_SERVER_KEY in .env"""
        pass


notification_service = NotificationService()
