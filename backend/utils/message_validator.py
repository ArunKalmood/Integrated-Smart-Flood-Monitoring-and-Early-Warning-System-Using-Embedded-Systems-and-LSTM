"""
SMS message validation, placeholder substitution, and segment calculation.
Supports GSM 03.38 7-bit standard encoding and Unicode UCS-2 calculation.
"""
import re
from typing import Dict, Any, Tuple, List, Optional
from datetime import datetime, timezone

SUPPORTED_PLACEHOLDERS = [
    "severity",
    "status",
    "location",
    "latitude",
    "longitude",
    "radius",
    "time",
    "alert_id",
]

# GSM 03.38 basic character set check
_GSM_7BIT_CHARS = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ`¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
_GSM_EXTENDED_CHARS = set("^{}\\[~]|€")


def is_gsm_7bit(text: str) -> bool:
    """Check if text can be encoded in GSM 03.38 7-bit charset."""
    for char in text:
        if char not in _GSM_7BIT_CHARS and char not in _GSM_EXTENDED_CHARS:
            return False
    return True


def calculate_sms_segments(text: str) -> Dict[str, Any]:
    """
    Calculate character count, segment count, and encoding.
    GSM 7-bit: 160 chars for 1 segment, 153 chars per segment if concatenated.
    Unicode: 70 chars for 1 segment, 67 chars per segment if concatenated.
    """
    if not text:
        return {
            "char_count": 0,
            "segments": 0,
            "is_unicode": False,
            "chars_remaining_in_segment": 160,
        }

    unicode_mode = not is_gsm_7bit(text)

    # In GSM 7-bit, extended characters count as 2 characters (escape char + char)
    if unicode_mode:
        length = len(text)
        max_single = 70
        max_concat = 67
    else:
        length = sum(2 if c in _GSM_EXTENDED_CHARS else 1 for c in text)
        max_single = 160
        max_concat = 153

    if length <= max_single:
        segments = 1 if length > 0 else 0
        remaining = max_single - length
    else:
        segments = (length + max_concat - 1) // max_concat
        remaining = (segments * max_concat) - length

    return {
        "char_count": length,
        "segments": segments,
        "is_unicode": unicode_mode,
        "chars_remaining_in_segment": remaining,
    }


def find_placeholders_in_text(text: str) -> List[str]:
    """Find all {placeholder} patterns in text."""
    return re.findall(r"\{([a-zA-Z0-9_]+)\}", text)


def validate_placeholders(text: str) -> Tuple[bool, List[str]]:
    """Validate that all placeholders in text are supported."""
    found = find_placeholders_in_text(text)
    unsupported = [p for p in found if p not in SUPPORTED_PLACEHOLDERS]
    return len(unsupported) == 0, unsupported


def substitute_placeholders(
    template_str: str,
    context: Dict[str, Any]
) -> Tuple[str, List[str]]:
    """
    Safely replace supported placeholders with values from context.
    Returns (substituted_text, missing_placeholders).
    """
    missing = []
    text = template_str

    for ph in find_placeholders_in_text(template_str):
        if ph in context and context[ph] is not None:
            val = str(context[ph])
            text = text.replace(f"{{{ph}}}", val)
        else:
            missing.append(ph)

    return text, missing


def sanitize_phone_number(phone: Optional[str]) -> Optional[str]:
    """
    Sanitize and format phone number for Indian SMS gateway.
    Accepts: +919876543210, 919876543210, 09876543210, 9876543210
    Returns clean 10-digit number or +91 format, or None if invalid.
    """
    if not phone:
        return None

    cleaned = re.sub(r"[\s\-\(\)\.]", "", str(phone).strip())

    # Strip leading zero
    if cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = cleaned[1:]

    # Strip country code 91 or +91
    if cleaned.startswith("+91") and len(cleaned) == 13:
        cleaned = cleaned[3:]
    elif cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]

    # Valid Indian mobile number: 10 digits starting with 6, 7, 8, or 9
    if len(cleaned) == 10 and cleaned.isdigit() and cleaned[0] in "6789":
        return cleaned

    # Fallback international: if strictly valid E.164
    if re.match(r"^\+?[1-9]\d{6,14}$", cleaned):
        return cleaned

    return None
