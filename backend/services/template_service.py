"""
Template management service for Emergency SMS.
"""
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from fastapi import HTTPException

from models.emergency_sms import EmergencySMSTemplate, BroadcastSeverity
from utils.message_validator import validate_placeholders, substitute_placeholders, calculate_sms_segments


def get_all_templates(
    db: Session,
    severity: Optional[str] = None,
    active_only: bool = True
) -> List[EmergencySMSTemplate]:
    """Retrieve templates with optional severity and active filters."""
    query = db.query(EmergencySMSTemplate)
    if active_only:
        query = query.filter(EmergencySMSTemplate.is_active.is_(True))
    if severity:
        try:
            sev_enum = BroadcastSeverity(severity.upper())
            query = query.filter(EmergencySMSTemplate.severity == sev_enum)
        except ValueError:
            pass
    return query.order_by(EmergencySMSTemplate.updated_at.desc()).all()


def get_template_by_id(db: Session, template_id: str) -> Optional[EmergencySMSTemplate]:
    """Get single template by template_id."""
    return db.query(EmergencySMSTemplate).filter(
        EmergencySMSTemplate.template_id == template_id
    ).first()


def save_or_update_template(
    db: Session,
    template_id: str,
    template_name: str,
    severity: str,
    message_content: str,
    admin_id: Optional[int] = None
) -> EmergencySMSTemplate:
    """Create or update a message template with placeholder validation."""
    is_valid, unsupported = validate_placeholders(message_content)
    if not is_valid:
        raise HTTPException(
            status_code=400,
            detail=f"Template contains unsupported placeholders: {', '.join(unsupported)}"
        )

    try:
        sev_enum = BroadcastSeverity(severity.upper())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid severity level: {severity}")

    tpl = get_template_by_id(db, template_id)
    if tpl:
        tpl.template_name = template_name
        tpl.severity = sev_enum
        tpl.message_content = message_content
        tpl.is_active = True
        tpl.created_by = admin_id or tpl.created_by
    else:
        tpl = EmergencySMSTemplate(
            template_id=template_id,
            template_name=template_name,
            severity=sev_enum,
            message_content=message_content,
            is_active=True,
            created_by=admin_id,
        )
        db.add(tpl)

    db.commit()
    db.refresh(tpl)
    return tpl


def deactivate_template(db: Session, template_id: str) -> bool:
    """Soft delete template by deactivating."""
    tpl = get_template_by_id(db, template_id)
    if not tpl:
        return False
    tpl.is_active = False
    db.commit()
    return True
