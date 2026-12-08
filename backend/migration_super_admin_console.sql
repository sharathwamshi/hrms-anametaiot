-- Super Admin Console: account security columns, organisation audit log,
-- settings and read-only "view as" sessions.
--
-- Import this file in phpMyAdmin (Import tab) on the HRMS database, BEFORE
-- deploying the new backend code. Safe to re-run: every step checks first.
-- Additive only: no existing column, row or table is changed or removed.

-- ---------------------------------------------------------------------------
-- 1) users: account security columns
-- ---------------------------------------------------------------------------
SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `token_version` INT NOT NULL DEFAULT 0', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'token_version');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `last_login_at` DATETIME NULL', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'last_login_at');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `failed_login_count` INT NOT NULL DEFAULT 0', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'failed_login_count');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `locked_until` DATETIME NULL', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'locked_until');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `totp_secret` VARCHAR(64) NULL', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'totp_secret');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `totp_enabled` TINYINT(1) NOT NULL DEFAULT 0', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'totp_enabled');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- ---------------------------------------------------------------------------
-- 2) audit_logs: organisation-wide audit trail
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `audit_logs` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `actor_id` INT NULL,
  `actor_role` VARCHAR(30) NULL,
  `impersonator_id` INT NULL,
  `action` VARCHAR(80) NOT NULL,
  `method` VARCHAR(10) NULL,
  `path` VARCHAR(255) NULL,
  `status_code` INT NULL,
  `entity_type` VARCHAR(60) NULL,
  `entity_id` VARCHAR(60) NULL,
  `detail` JSON NULL,
  `ip` VARCHAR(64) NULL,
  `user_agent` VARCHAR(255) NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_audit_logs_created_at` (`created_at`),
  KEY `ix_audit_logs_actor` (`actor_id`, `created_at`),
  KEY `ix_audit_logs_action` (`action`),
  KEY `ix_audit_logs_entity` (`entity_type`, `entity_id`),
  CONSTRAINT `fk_audit_logs_actor` FOREIGN KEY (`actor_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_audit_logs_impersonator` FOREIGN KEY (`impersonator_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------------
-- 3) org_settings: Super Admin settings (empty = built-in defaults)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `org_settings` (
  `key` VARCHAR(80) NOT NULL,
  `value` JSON NULL,
  `updated_by` INT NULL,
  `updated_at` DATETIME NULL,
  PRIMARY KEY (`key`),
  CONSTRAINT `fk_org_settings_updated_by` FOREIGN KEY (`updated_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------------
-- 4) impersonation_sessions: read-only "view as" sessions
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `impersonation_sessions` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `super_admin_id` INT NOT NULL,
  `target_user_id` INT NOT NULL,
  `reason` VARCHAR(255) NULL,
  `started_at` DATETIME NOT NULL,
  `ended_at` DATETIME NULL,
  `ip` VARCHAR(64) NULL,
  PRIMARY KEY (`id`),
  KEY `ix_impersonation_open` (`ended_at`),
  CONSTRAINT `fk_impersonation_super_admin` FOREIGN KEY (`super_admin_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_impersonation_target` FOREIGN KEY (`target_user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Check: should list the six new users columns and three new tables.
SELECT COLUMN_NAME FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users'
   AND COLUMN_NAME IN ('token_version','last_login_at','failed_login_count','locked_until','totp_secret','totp_enabled');
SELECT TABLE_NAME FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('audit_logs','org_settings','impersonation_sessions');
