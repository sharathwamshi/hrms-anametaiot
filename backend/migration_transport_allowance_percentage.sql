-- Adds optional percentage-based transport allowance to salary templates.
-- Existing flat transport amounts and payslip records are preserved.
USE anametaiot_hrms;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `salary_templates` ADD COLUMN `transport_pct` FLOAT NULL', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'salary_templates' AND COLUMN_NAME = 'transport_pct');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
