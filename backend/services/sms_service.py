"""
Provider-independent SMS Gateway Integration.
Supports:
1. MockSMSProvider (Simulated offline testing, test request IDs, zero cost)
2. ExotelSMSProvider (Exotel Singapore Regional SMS Gateway via HTTP Basic Auth)
"""
import abc
import os
import re
import uuid
import logging
import requests
from typing import Dict, Any, List, Optional
from utils.config import settings

log = logging.getLogger(__name__)


def format_to_e164(phone: str, default_country_code: str = "+91") -> str:
    """Format phone number to international E.164 format required by carrier gateways."""
    if not phone:
        return ""
    clean = re.sub(r"[^\d+]", "", phone.strip())
    if clean.startswith("+"):
        return clean
    # Strip leading 0 if present (e.g. Indian domestic 09876543210 -> 9876543210)
    if clean.startswith("0") and len(clean) == 11:
        clean = clean[1:]
    if len(clean) == 10:
        return f"{default_country_code}{clean}"
    return f"+{clean}"


class BaseSMSProvider(abc.ABC):
    """Abstract SMS Gateway Interface."""

    @abc.abstractmethod
    def send_sms(self, phone: str, message: str) -> Dict[str, Any]:
        """Send a single SMS message."""
        pass

    @abc.abstractmethod
    def send_bulk_sms(self, phones: List[str], message: str) -> Dict[str, Any]:
        """Send bulk SMS messages."""
        pass

    @abc.abstractmethod
    def check_connection(self) -> Dict[str, Any]:
        """Check provider status and API credentials validity."""
        pass


class MockSMSProvider(BaseSMSProvider):
    """
    Mock SMS Provider for local development, demonstration, and automated tests
    without incurring carrier charges.
    """

    def __init__(self, cost_per_sms: float = 0.25):
        self.cost_per_sms = cost_per_sms

    def send_sms(self, phone: str, message: str) -> Dict[str, Any]:
        req_id = f"MOCK-{uuid.uuid4().hex[:12].upper()}"
        log.info("[MOCK SMS] Sent to %s: %r (ReqID: %s)", phone, message[:40], req_id)
        return {
            "success": True,
            "provider": "mock",
            "request_id": req_id,
            "status": "delivered",
            "message": "Mock SMS dispatched successfully",
            "phone": phone,
        }

    def send_bulk_sms(self, phones: List[str], message: str) -> Dict[str, Any]:
        batch_id = f"MOCK-BATCH-{uuid.uuid4().hex[:12].upper()}"
        dispatches = []
        for p in phones:
            dispatches.append({
                "phone": p,
                "request_id": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
                "status": "delivered",
                "success": True,
            })
        return {
            "success": True,
            "provider": "mock",
            "batch_id": batch_id,
            "total_sent": len(phones),
            "total_failed": 0,
            "dispatches": dispatches,
        }

    def check_connection(self) -> Dict[str, Any]:
        return {
            "connected": True,
            "provider": "mock",
            "mode": "Simulation Mode (Demo - No Carrier Charges)",
            "balance": "Unlimited (Demo)",
        }


def _clean_exotel_error(status_code: int, data: Dict[str, Any], raw_text: str = "") -> str:
    """Format human-readable Exotel API error messages and trial constraints."""
    rest_exc = data.get("RestException", {})
    code = rest_exc.get("Code")
    msg = rest_exc.get("Message", raw_text)

    # Clean ANSI codes if any
    msg = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', str(msg))

    if code == 340030 or "KYC" in msg:
        return (
            "Exotel Account Restriction (Code 340030): Account is not yet KYC compliant. "
            "TRAI regulations require document verification on my.exotel.com before SMS dispatch is enabled. "
            "Please complete KYC or toggle 'Simulation Mode' in Provider Settings for free testing."
        )
    if code == 340004 or "whitelist" in msg.lower():
        return (
            "Exotel Trial Limitation: Destination number is not whitelisted. "
            "Trial accounts can only send SMS to numbers added under 'Whitelist Numbers' in the Exotel Dashboard."
        )
    if "DLT_ENTITY_NOT_FOUND" in msg or "DLT" in msg:
        return (
            "Exotel Operator Restriction: DLT Entity registration is required by Indian telecom operators. "
            "For testing without DLT registration, toggle 'Simulation Mode' in Provider Settings."
        )
    if status_code == 401:
        return "Exotel Authentication Failed (401): Check EXOTEL_API_KEY and EXOTEL_API_TOKEN in backend configuration."
    if status_code == 404:
        return f"Exotel Account Not Found (404): Account SID or endpoint is invalid ({msg})."

    return f"Exotel API Error ({status_code}): {msg}"


class ExotelSMSProvider(BaseSMSProvider):
    """
    Exotel Regional SMS Gateway Integration (Singapore Region).
    Endpoint: https://api.exotel.com/v1/Accounts/{ACCOUNT_SID}/Sms/send
    Uses HTTP Basic Auth with EXOTEL_API_KEY and EXOTEL_API_TOKEN.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_token: Optional[str] = None,
        account_sid: Optional[str] = None,
        subdomain: Optional[str] = None,
        sender_id: Optional[str] = None,
        cost_per_sms: float = 0.25,
    ):
        self.api_key = api_key if api_key is not None else (getattr(settings, "EXOTEL_API_KEY", "") or os.getenv("EXOTEL_API_KEY", ""))
        self.api_token = api_token if api_token is not None else (getattr(settings, "EXOTEL_API_TOKEN", "") or os.getenv("EXOTEL_API_TOKEN", ""))
        self.account_sid = account_sid if account_sid is not None else (getattr(settings, "EXOTEL_ACCOUNT_SID", "") or os.getenv("EXOTEL_ACCOUNT_SID", ""))
        self.subdomain = subdomain if subdomain is not None else (getattr(settings, "EXOTEL_SUBDOMAIN", "") or os.getenv("EXOTEL_SUBDOMAIN", "api.exotel.com"))
        self.sender_id = sender_id if sender_id is not None else (getattr(settings, "EXOTEL_SENDER_ID", "") or os.getenv("EXOTEL_SENDER_ID", "EXOSMS"))
        self.dlt_entity_id = os.getenv("EXOTEL_DLT_ENTITY_ID", "")
        self.dlt_template_id = os.getenv("EXOTEL_DLT_TEMPLATE_ID", "")
        self.cost_per_sms = cost_per_sms
        self.timeout = float(os.getenv("SMS_REQUEST_TIMEOUT", 20))

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_token and self.account_sid)

    def _get_auth(self):
        return (self.api_key, self.api_token)

    def send_sms(self, phone: str, message: str) -> Dict[str, Any]:
        """Send a single SMS message via Exotel Singapore endpoint."""
        if not self.is_configured():
            return {
                "success": False,
                "provider": "exotel",
                "status": "failed",
                "error": "Exotel SMS credentials (API Key, Token, Account SID) are not configured.",
                "phone": phone,
            }

        formatted_phone = format_to_e164(phone)
        send_url = f"https://{self.subdomain}/v1/Accounts/{self.account_sid}/Sms/send.json"

        payload = {
            "From": self.sender_id,
            "To": formatted_phone,
            "Body": message,
        }
        if self.dlt_entity_id:
            payload["DltEntityId"] = self.dlt_entity_id
        if self.dlt_template_id:
            payload["DltTemplateId"] = self.dlt_template_id

        try:
            resp = requests.post(
                send_url,
                data=payload,
                auth=self._get_auth(),
                timeout=self.timeout,
            )

            try:
                data = resp.json()
            except Exception:
                data = {}

            if resp.status_code in (200, 201):
                sms_info = data.get("SMSMessage", {})
                sid = sms_info.get("Sid")
                provider_status = sms_info.get("Status", "queued")
                detailed_status = sms_info.get("DetailedStatus", "")

                log.info(
                    "[Exotel SMS] Message queued/sent SID: %s to %s (Status: %s, Detail: %s)",
                    sid, formatted_phone, provider_status, detailed_status
                )
                return {
                    "success": True,
                    "provider": "exotel",
                    "request_id": sid,
                    # Note: We mark as queued/sent per provider, not falsely as delivered
                    "status": provider_status if provider_status in ("queued", "sending", "sent") else "sent",
                    "detailed_status": detailed_status,
                    "phone": formatted_phone,
                }

            # Handle error response
            err_msg = _clean_exotel_error(resp.status_code, data, resp.text)
            log.error("[Exotel SMS Error] Failed to send to %s (HTTP %d): %s", formatted_phone, resp.status_code, err_msg)
            return {
                "success": False,
                "provider": "exotel",
                "status": "failed",
                "error": err_msg,
                "phone": formatted_phone,
            }

        except Exception as exc:
            log.exception("[Exotel SMS Exception] Failed to send to %s: %s", formatted_phone, exc)
            return {
                "success": False,
                "provider": "exotel",
                "status": "failed",
                "error": f"Network error connecting to Exotel gateway: {str(exc)}",
                "phone": formatted_phone,
            }

    def send_bulk_sms(self, phones: List[str], message: str) -> Dict[str, Any]:
        """Send bulk SMS messages to a list of phone numbers."""
        if not self.is_configured():
            return {
                "success": False,
                "provider": "exotel",
                "status": "failed",
                "error": "Exotel SMS credentials are not configured.",
                "total_sent": 0,
                "total_failed": len(phones),
                "dispatches": [],
            }

        dispatches = []
        sent_count = 0
        failed_count = 0

        for p in phones:
            res = self.send_sms(p, message)
            if res.get("success"):
                sent_count += 1
                dispatches.append({
                    "phone": res.get("phone", p),
                    "request_id": res.get("request_id"),
                    "status": res.get("status", "sent"),
                    "success": True,
                })
            else:
                failed_count += 1
                dispatches.append({
                    "phone": res.get("phone", p),
                    "status": "failed",
                    "success": False,
                    "error": res.get("error", "Failed to dispatch SMS"),
                })

        return {
            "success": sent_count > 0,
            "provider": "exotel",
            "total_sent": sent_count,
            "total_failed": failed_count,
            "dispatches": dispatches,
        }

    def check_connection(self) -> Dict[str, Any]:
        """Verify API connectivity with Exotel account endpoint."""
        if not self.is_configured():
            return {
                "connected": False,
                "provider": "exotel",
                "mode": "Live SMS Gateway (Exotel - Missing Credentials)",
                "error": "Exotel credentials missing in backend environment variables.",
            }

        acc_url = f"https://{self.subdomain}/v1/Accounts/{self.account_sid}.json"
        try:
            resp = requests.get(acc_url, auth=self._get_auth(), timeout=self.timeout)
            if resp.status_code == 200:
                acc_data = resp.json().get("Account", {})
                acc_status = acc_data.get("Status", "active")
                kyc_status = acc_data.get("KycStatus", "unknown")
                acc_type = acc_data.get("Type", "Trial")

                return {
                    "connected": acc_status == "active",
                    "provider": "exotel",
                    "mode": f"Live SMS Gateway (Exotel - Singapore Region, {acc_type})",
                    "balance": f"Status: {acc_status.title()} (KYC: {kyc_status})",
                    "account_name": acc_data.get("FriendlyName"),
                    "sender_id": self.sender_id,
                    "kyc_status": kyc_status,
                }
            elif resp.status_code == 401:
                return {
                    "connected": False,
                    "provider": "exotel",
                    "mode": "Live SMS Gateway (Exotel)",
                    "error": "Authentication failed: Invalid EXOTEL_API_KEY or EXOTEL_API_TOKEN.",
                }
            else:
                return {
                    "connected": False,
                    "provider": "exotel",
                    "mode": "Live SMS Gateway (Exotel)",
                    "error": f"Exotel account check returned HTTP {resp.status_code}",
                }
        except Exception as exc:
            return {
                "connected": False,
                "provider": "exotel",
                "mode": "Live SMS Gateway (Exotel)",
                "error": f"Failed to connect to Exotel API: {str(exc)}",
            }

    def get_message_status(self, message_sid: str) -> Dict[str, Any]:
        """Fetch delivery status report for an existing message SID."""
        if not self.is_configured() or not message_sid:
            return {"status": "unknown"}
        status_url = f"https://{self.subdomain}/v1/Accounts/{self.account_sid}/SMS/Messages/{message_sid}.json"
        try:
            resp = requests.get(status_url, auth=self._get_auth(), timeout=self.timeout)
            if resp.status_code == 200:
                sms_info = resp.json().get("SMSMessage", {})
                return {
                    "sid": sms_info.get("Sid"),
                    "status": sms_info.get("Status"),
                    "detailed_status": sms_info.get("DetailedStatus"),
                    "detailed_code": sms_info.get("DetailedStatusCode"),
                    "date_sent": sms_info.get("DateSent"),
                    "price": sms_info.get("Price"),
                }
        except Exception as exc:
            log.warning("Failed to fetch Exotel status for %s: %s", message_sid, exc)
        return {"status": "unknown"}


def get_sms_provider(
    provider_type: Optional[str] = None,
    cost_per_sms: float = 0.25,
    **kwargs
) -> BaseSMSProvider:
    """Factory to get the active SMS provider instance."""
    configured_provider = provider_type or os.getenv("SMS_PROVIDER", "exotel")
    p_type = str(configured_provider).strip().lower()

    if p_type == "mock":
        return MockSMSProvider(cost_per_sms=cost_per_sms)

    # Default to Exotel live provider
    return ExotelSMSProvider(cost_per_sms=cost_per_sms)


def estimate_sms_cost(
    recipient_count: int,
    segments: int,
    cost_per_sms: float = 0.25
) -> float:
    """Calculate estimated cost."""
    return round(recipient_count * max(segments, 1) * cost_per_sms, 2)
