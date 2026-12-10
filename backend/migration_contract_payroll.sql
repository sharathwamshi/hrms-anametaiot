-- v1.1.0 — Contract users: Contract Payroll days + End-of-engagement requests.
--
-- Adds two NEW tables only. No existing table, column or row is changed or removed,
-- so this is safe to import on a live database and safe to import more than once
-- (every statement checks first).
--
--   contract_payroll_days   the days entered (or imported from Excel) for a contract
--                           user's month; payslips are generated from these.
--   contract_exit_requests  a contract user's end-of-engagement request and its decision.
--
-- Import with phpMyAdmin / MySQL Workbench (Import → this file), or:
--   mysql -u <user> -p < migration_contract_payroll.sql
USE anametaiot_hrms;

CREATE TABLE IF NOT EXISTS `contract_payroll_days` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `month` INT NOT NULL,
  `year` INT NOT NULL,
  `working_days` FLOAT NOT NULL DEFAULT 0,
  `days_worked` FLOAT NOT NULL DEFAULT 0,
  `paid_days` FLOAT NOT NULL DEFAULT 0,
  `lop_days` FLOAT NOT NULL DEFAULT 0,
  `note` VARCHAR(255) NULL,
  `source` VARCHAR(20) NOT NULL DEFAULT 'manual',
  `entered_by` INT NULL,
  `entered_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_contract_payroll_days_user_period` (`user_id`, `month`, `year`),
  KEY `ix_contract_payroll_days_user_id` (`user_id`),
  CONSTRAINT `fk_contract_payroll_days_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_contract_payroll_days_entered_by` FOREIGN KEY (`entered_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `contract_exit_requests` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `user_id` INT NOT NULL,
  `last_working_date` DATE NOT NULL,
  `reason` TEXT NOT NULL,
  `status` VARCHAR(20) NOT NULL DEFAULT 'pending',
  `approver_id` INT NULL,
  `decided_by` INT NULL,
  `decided_at` DATETIME NULL,
  `decision_comment` VARCHAR(500) NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `ix_contract_exit_requests_user_id` (`user_id`),
  KEY `ix_contract_exit_requests_status` (`status`),
  CONSTRAINT `fk_contract_exit_requests_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_contract_exit_requests_approver` FOREIGN KEY (`approver_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_contract_exit_requests_decided_by` FOREIGN KEY (`decided_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Check: both tables exist.
SELECT TABLE_NAME AS created_table
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('contract_payroll_days', 'contract_exit_requests');
