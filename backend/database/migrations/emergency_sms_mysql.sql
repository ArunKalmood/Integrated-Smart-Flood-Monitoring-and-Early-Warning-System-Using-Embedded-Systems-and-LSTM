-- ============================================================================
-- Emergency SMS Broadcasting and Admin Control System - MySQL Migration Script
-- ============================================================================

-- 1. Ensure latitude and longitude columns exist on users table
ALTER TABLE users ADD COLUMN IF NOT EXISTS latitude DOUBLE NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS longitude DOUBLE NULL;

-- 2. emergency_sms_settings
CREATE TABLE IF NOT EXISTS emergency_sms_settings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    master_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    sending_mode VARCHAR(20) NOT NULL DEFAULT 'manual',
    dynamic_radius_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    severity_radius_configuration JSON NOT NULL,
    provider_configuration JSON NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    updated_by INT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. emergency_sms_templates
CREATE TABLE IF NOT EXISTS emergency_sms_templates (
    id INT AUTO_INCREMENT PRIMARY KEY,
    template_id VARCHAR(50) NOT NULL UNIQUE,
    template_name VARCHAR(100) NOT NULL,
    severity ENUM('LOW', 'MEDIUM', 'HIGH', 'CRITICAL') NOT NULL DEFAULT 'HIGH',
    message_content TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_template_severity (severity),
    INDEX idx_template_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. emergency_alerts
CREATE TABLE IF NOT EXISTS emergency_alerts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    severity ENUM('LOW', 'MEDIUM', 'HIGH', 'CRITICAL') NOT NULL DEFAULT 'HIGH',
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    location_name VARCHAR(200) DEFAULT 'Detected Location',
    radius_km DOUBLE NOT NULL DEFAULT 5.0,
    sending_mode VARCHAR(20) NOT NULL DEFAULT 'manual',
    generated_message TEXT NULL,
    approved_message TEXT NOT NULL,
    approved_by INT NULL,
    broadcast_status ENUM('draft', 'awaiting_approval', 'approved', 'broadcasting', 'completed', 'failed', 'cancelled') NOT NULL DEFAULT 'draft',
    total_recipients INT NOT NULL DEFAULT 0,
    total_sent INT NOT NULL DEFAULT 0,
    total_failed INT NOT NULL DEFAULT 0,
    total_pending INT NOT NULL DEFAULT 0,
    estimated_cost DOUBLE DEFAULT 0.0,
    affected_user_id INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    broadcast_at TIMESTAMP NULL,
    INDEX idx_event_id (event_id),
    INDEX idx_alert_severity (severity),
    INDEX idx_broadcast_status (broadcast_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5. sms_logs
CREATE TABLE IF NOT EXISTS sms_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alert_id INT NOT NULL,
    user_id INT NULL,
    phone_number VARCHAR(25) NOT NULL,
    message_content TEXT NOT NULL,
    provider_name VARCHAR(30) NOT NULL DEFAULT 'mock',
    provider_request_id VARCHAR(100) NULL,
    delivery_status ENUM('pending', 'sent', 'delivered', 'failed') NOT NULL DEFAULT 'pending',
    failure_reason VARCHAR(255) NULL,
    segments_count INT DEFAULT 1,
    cost DOUBLE DEFAULT 0.0,
    sent_at TIMESTAMP NULL,
    delivered_at TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (alert_id) REFERENCES emergency_alerts(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_log_alert (alert_id),
    INDEX idx_log_phone (phone_number),
    INDEX idx_log_status (delivery_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 6. emergency_sms_audit_logs
CREATE TABLE IF NOT EXISTS emergency_sms_audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    admin_id INT NOT NULL,
    admin_email VARCHAR(150) NOT NULL,
    action VARCHAR(100) NOT NULL,
    previous_value JSON NULL,
    new_value JSON NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_audit_admin (admin_id),
    INDEX idx_audit_action (action),
    INDEX idx_audit_timestamp (timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
