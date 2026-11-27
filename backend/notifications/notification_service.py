"""
Notification service — email, SMS (Twilio), Firebase push notifications
"""
import logging

from utils.config import settings

log = logging.getLogger(__name__)


class NotificationService:
    async def send_email(self, to: str, subject: str, body: str):
        """Future: SMTP email via SMTP_HOST/PORT/USER/PASS in .env"""
        pass

    async def send_sms(self, to: str, message: str):
        """Send an SMS via Twilio. Credentials are read from TWILIO_SID/TOKEN/FROM in .env.
        Returns silently on configuration or provider errors — never raises."""
        if not all([settings.TWILIO_SID, settings.TWILIO_TOKEN, settings.TWILIO_FROM]):
            log.warning("Twilio credentials are not fully configured; SMS not sent to %s", to)
            return

        try:
            from twilio.rest import Client
            client = Client(settings.TWILIO_SID, settings.TWILIO_TOKEN)
            msg = client.messages.create(
                to=to,
                from_=settings.TWILIO_FROM,
                body=message,
            )
            log.info("SMS submitted to Twilio for %s (sid=%s)", to, msg.sid)
        except Exception as exc:
            log.error("Failed to send SMS to %s: %s", to, exc)

    async def send_push(self, device_token: str, title: str, body: str):
        """Future: Firebase FCM via FCM_SERVER_KEY in .env"""
        pass


notification_service = NotificationService()
