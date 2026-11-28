"""
Recipient resolution service for targeted emergency SMS broadcasting.
Identifies eligible registered users based on proximity, incident association, and opt-in preferences.
"""
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import or_

from models.user import User
from utils.geo_utils import calculate_haversine_distance_km, is_valid_coordinates
from utils.message_validator import sanitize_phone_number
from utils.notification_prefs import prefs_for

log = logging.getLogger(__name__)


def resolve_recipients_for_alert(
    db: Session,
    incident_lat: float,
    incident_lon: float,
    radius_km: float,
    affected_user_id: Optional[int] = None,
    target_area: Optional[str] = None,
    target_mode: Optional[str] = "AFFECTED_AREA",
) -> Dict[str, Any]:
    """
    Select registered users eligible to receive the emergency broadcast.

    Criteria based on target_mode:
    - ALL: All registered users with valid phone and notification opt-in.
    - LOCATION: Users matching specified city/area/address with valid phone and opt-in.
    - AFFECTED_AREA (default): Spatial radius, target area name, or incident-associated user.

    Returns breakdown with counts and full list of eligible recipients.
    """
    all_users = db.query(User).filter(User.is_active.is_(True)).all()

    eligible_recipients: List[Dict[str, Any]] = []
    affected_users: List[Dict[str, Any]] = []
    nearby_users: List[Dict[str, Any]] = []
    area_matched_users: List[Dict[str, Any]] = []

    opted_out_count = 0
    invalid_phone_count = 0

    seen_user_ids = set()
    mode = (target_mode or "AFFECTED_AREA").upper()
    target_area_term = (target_area or "").strip().lower()

    for user in all_users:
        # Check Opt-In Preference
        user_prefs = prefs_for(user)
        is_opted_in = bool(user.notification_enabled and user_prefs.get("flood_warnings", True))

        # Check Phone Validity
        sanitized_phone = sanitize_phone_number(user.phone)
        has_valid_phone = bool(sanitized_phone)

        # 1. Affected User Check
        is_affected = bool(affected_user_id and user.id == affected_user_id)

        # 2. Distance Calculation
        has_coords = is_valid_coordinates(user.latitude, user.longitude)
        incident_coords_valid = is_valid_coordinates(incident_lat, incident_lon)
        distance = None
        is_nearby = False

        if has_coords and incident_coords_valid and radius_km > 0:
            distance = calculate_haversine_distance_km(
                incident_lat, incident_lon, user.latitude, user.longitude
            )
            is_nearby = distance <= radius_km

        # 3. Area Name / City / Address Matching
        area_matched = False
        if target_area_term:
            user_city = (user.city or "").strip().lower()
            user_addr = (user.address or "").strip().lower()
            user_state = (user.state or "").strip().lower()
            if user_city and (target_area_term in user_city or user_city in target_area_term):
                area_matched = True
            elif user_addr and (target_area_term in user_addr or any(part in user_addr for part in target_area_term.split() if len(part) >= 3)):
                area_matched = True
            elif user_state and (target_area_term in user_state or user_state in target_area_term):
                area_matched = True

        # Target Mode Evaluation
        is_target_match = False
        match_reason = "radius"

        if mode == "ALL":
            is_target_match = True
            match_reason = "all_registered"
        elif mode == "LOCATION":
            if not target_area_term or area_matched:
                is_target_match = True
                match_reason = "location_match"
        else: # AFFECTED_AREA / default
            if is_affected:
                is_target_match = True
                match_reason = "affected_user"
            elif is_nearby and area_matched:
                is_target_match = True
                match_reason = "radius_and_area"
            elif area_matched:
                is_target_match = True
                match_reason = "area_name"
            elif is_nearby:
                is_target_match = True
                match_reason = "radius"

        if not is_target_match:
            continue

        # If user matches criteria but is opted out
        if not is_opted_in:
            opted_out_count += 1
            continue

        # If user matches criteria but has no valid phone
        if not has_valid_phone:
            invalid_phone_count += 1
            continue

        # User is eligible
        if user.id in seen_user_ids:
            continue
        seen_user_ids.add(user.id)

        user_location = ", ".join(filter(None, [user.city, user.state])) if (user.city or user.state) else (user.address or "Not specified")

        recipient_data = {
            "user_id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "phone": sanitized_phone,
            "raw_phone": user.phone,
            "location": user_location,
            "is_affected": is_affected,
            "distance_km": distance,
            "city": user.city or "",
            "state": user.state or "",
            "address": user.address or "",
            "match_reason": match_reason,
        }

        eligible_recipients.append(recipient_data)

        if is_affected:
            affected_users.append(recipient_data)
        elif is_nearby and area_matched:
            nearby_users.append(recipient_data)
            area_matched_users.append(recipient_data)
        elif is_nearby:
            nearby_users.append(recipient_data)
        elif area_matched:
            area_matched_users.append(recipient_data)

    return {
        "total_eligible": len(eligible_recipients),
        "affected_registered": len(affected_users),
        "nearby_registered": len(nearby_users),
        "area_matched_registered": len(area_matched_users),
        "opted_out_count": opted_out_count,
        "invalid_phone_count": invalid_phone_count,
        "target_area": target_area,
        "target_mode": mode,
        "recipients": eligible_recipients,
    }
