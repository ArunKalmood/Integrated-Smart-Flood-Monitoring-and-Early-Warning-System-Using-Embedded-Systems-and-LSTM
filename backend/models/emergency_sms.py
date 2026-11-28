import enum
from sqlalchemy import Column, Integer, String, Boolean, Float, Text, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship
from sqlalchemy.types import JSON
from database.connection import Base
from utils.timeutil import UTCDateTime, utc_now


class BroadcastSeverity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class BroadcastSendingMode(str, enum.Enum):
    MANUAL = "manual"
    AI = "ai"


class BroadcastStatus(str, enum.Enum):
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    BROADCASTING = "broadcasting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SMSDeliveryStatus(str, enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"


class EmergencySMSSetting(Base):
    __tablename__ = "emergency_sms_settings"

    id = Column(Integer, primary_key=True, index=True)
    master_enabled = Column(Boolean, default=False, nullable=False)
    sending_mode = Column(String(20), default="manual", nullable=False)  # manual or ai
    dynamic_radius_enabled = Column(Boolean, default=True, nullable=False)
    severity_radius_configuration = Column(JSON, nullable=False, default=lambda: {
        "LOW": 1.0,
        "MEDIUM": 3.0,
        "HIGH": 5.0,
        "CRITICAL": 10.0,
    })
    provider_configuration = Column(JSON, nullable=False, default=lambda: {
        "provider": "exotel",  # exotel | mock
        "cost_per_sms": 0.25,
        "test_phone": "",
    })
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)
    updated_by = Column(Integer, nullable=True)


class EmergencySMSTemplate(Base):
    __tablename__ = "emergency_sms_templates"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(String(50), unique=True, index=True, nullable=False)
    template_name = Column(String(100), nullable=False)
    severity = Column(SQLEnum(BroadcastSeverity), default=BroadcastSeverity.HIGH, nullable=False)
    message_content = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class EmergencyAlert(Base):
    __tablename__ = "emergency_alerts"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(64), unique=True, index=True, nullable=False)
    severity = Column(SQLEnum(BroadcastSeverity), default=BroadcastSeverity.HIGH, nullable=False)
    status = Column(String(30), default="active", nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    location_name = Column(String(200), default="Detected Location")
    radius_km = Column(Float, nullable=False, default=5.0)
    sending_mode = Column(String(20), default="manual", nullable=False)
    generated_message = Column(Text, nullable=True)
    approved_message = Column(Text, nullable=False)
    approved_by = Column(Integer, nullable=True)
    broadcast_status = Column(SQLEnum(BroadcastStatus), default=BroadcastStatus.DRAFT, nullable=False)
    total_recipients = Column(Integer, default=0, nullable=False)
    total_sent = Column(Integer, default=0, nullable=False)
    total_failed = Column(Integer, default=0, nullable=False)
    total_pending = Column(Integer, default=0, nullable=False)
    estimated_cost = Column(Float, default=0.0)
    affected_user_id = Column(Integer, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now, index=True)
    broadcast_at = Column(UTCDateTime, nullable=True)

    logs = relationship("SMSLog", back_populates="alert", cascade="all, delete-orphan")


class SMSLog(Base):
    __tablename__ = "sms_logs"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(Integer, ForeignKey("emergency_alerts.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    phone_number = Column(String(25), nullable=False, index=True)
    message_content = Column(Text, nullable=False)
    provider_name = Column(String(30), default="mock", nullable=False)
    provider_request_id = Column(String(100), nullable=True, index=True)
    delivery_status = Column(SQLEnum(SMSDeliveryStatus), default=SMSDeliveryStatus.PENDING, index=True, nullable=False)
    failure_reason = Column(String(255), nullable=True)
    segments_count = Column(Integer, default=1)
    cost = Column(Float, default=0.0)
    sent_at = Column(UTCDateTime, nullable=True)
    delivered_at = Column(UTCDateTime, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now, index=True)

    alert = relationship("EmergencyAlert", back_populates="logs")
    user = relationship("User")


class EmergencySMSAuditLog(Base):
    __tablename__ = "emergency_sms_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    admin_id = Column(Integer, nullable=False, index=True)
    admin_email = Column(String(150), nullable=False)
    action = Column(String(100), nullable=False, index=True)
    previous_value = Column(JSON, nullable=True)
    new_value = Column(JSON, nullable=True)
    timestamp = Column(UTCDateTime, default=utc_now, index=True)
