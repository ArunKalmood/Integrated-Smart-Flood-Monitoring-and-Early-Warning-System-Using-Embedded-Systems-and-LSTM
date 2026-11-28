"""
Database migration & seeder for AI-Powered Emergency SMS Broadcasting system.
Compatible with SQLite and MySQL / PostgreSQL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.connection import engine, SessionLocal, create_tables
from models.emergency_sms import (
    EmergencySMSSetting,
    EmergencySMSTemplate,
    BroadcastSeverity,
)

DEFAULT_TEMPLATES = [
    {
        "template_id": "FLDMON_LOW_01",
        "template_name": "Low Risk Notification",
        "severity": BroadcastSeverity.LOW,
        "message_content": "FLOOD NOTICE: {severity} risk observed near {location}. Water levels are normal to mild. Stay alert and monitor updates. Alert ID: {alert_id}",
    },
    {
        "template_id": "FLDMON_MED_01",
        "template_name": "Medium Risk Warning",
        "severity": BroadcastSeverity.MEDIUM,
        "message_content": "FLOOD WARNING: {severity} risk detected near {location}. Water level rising. Avoid waterlogged routes and prepare emergency supplies. Alert ID: {alert_id}",
    },
    {
        "template_id": "FLDMON_HIGH_01",
        "template_name": "High Risk Emergency",
        "severity": BroadcastSeverity.HIGH,
        "message_content": "EMERGENCY ALERT: {severity} flood risk in effect for {location}. High water levels detected within {radius} km. Prepare to relocate if advised. Alert ID: {alert_id}",
    },
    {
        "template_id": "FLDMON_CRIT_01",
        "template_name": "Critical Flood Emergency",
        "severity": BroadcastSeverity.CRITICAL,
        "message_content": "CRITICAL FLOOD EMERGENCY: {severity} flooding hazard near {location}! Evacuate to designated shelters or high ground immediately. Follow authorities. Alert ID: {alert_id}",
    },
]


def seed_emergency_sms_data():
    create_tables()
    with SessionLocal() as db:
        # 1. Initialize Settings if missing
        setting = db.query(EmergencySMSSetting).first()
        if not setting:
            setting = EmergencySMSSetting(
                master_enabled=False,
                sending_mode="manual",
                dynamic_radius_enabled=True,
                severity_radius_configuration={
                    "LOW": 1.0,
                    "MEDIUM": 3.0,
                    "HIGH": 5.0,
                    "CRITICAL": 10.0,
                },
                provider_configuration={
                    "provider": os.getenv("SMS_PROVIDER", "exotel"),
                    "cost_per_sms": 0.25,
                    "test_phone": os.getenv("EMERGENCY_SMS_TEST_PHONE", ""),
                },
            )
            db.add(setting)
            db.commit()
            print("[OK] Created default emergency_sms_settings record.")
        else:
            print("[INFO] emergency_sms_settings already exists.")

        # 2. Seed Default Templates
        for t_data in DEFAULT_TEMPLATES:
            existing = db.query(EmergencySMSTemplate).filter(
                EmergencySMSTemplate.template_id == t_data["template_id"]
            ).first()
            if not existing:
                t = EmergencySMSTemplate(
                    template_id=t_data["template_id"],
                    template_name=t_data["template_name"],
                    severity=t_data["severity"],
                    message_content=t_data["message_content"],
                    is_active=True,
                )
                db.add(t)
                print(f"[OK] Seeded template: {t_data['template_name']}")
        db.commit()
    print("[SUCCESS] Emergency SMS schema and initial seed complete.")


if __name__ == "__main__":
    seed_emergency_sms_data()
