# models/__init__.py — import all models so SQLAlchemy registers them before create_all()
from models.user import User
from models.admin import Admin
from models.volunteer import Volunteer
from models.sensor import Sensor
from models.flood_data import FloodData, Prediction
from models.sos import SOS
from models.feedback import Feedback
from models.notification import Notification
from models.evacuation_center import EvacuationCenter, Resource, Alert, Report
from models.audit_log import AuditLog
from models.admin_invite import AdminInvite
from models.ai_analysis import AIAnalysisHistory
from models.emergency_sms import (
    EmergencySMSSetting,
    EmergencySMSTemplate,
    EmergencyAlert,
    SMSLog,
    EmergencySMSAuditLog,
    BroadcastSeverity,
    BroadcastSendingMode,
    BroadcastStatus,
    SMSDeliveryStatus,
)

__all__ = [
    "User", "Admin", "Volunteer", "Sensor",
    "FloodData", "Prediction", "SOS", "Feedback",
    "Notification", "EvacuationCenter", "Resource", "Alert", "Report",
    "AuditLog", "AdminInvite", "AIAnalysisHistory",
    "EmergencySMSSetting", "EmergencySMSTemplate", "EmergencyAlert",
    "SMSLog", "EmergencySMSAuditLog", "BroadcastSeverity",
    "BroadcastSendingMode", "BroadcastStatus", "SMSDeliveryStatus",
]
