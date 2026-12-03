-- Adds a per-employee attendance grace period for the 8:00 AM to 5:00 PM shift.
-- Existing rows remain NULL and use the 15-minute default at attendance evaluation.

USE anametaiot_hrms;

SET @sql = (SELECT IF(COUNT(*) = 0, 'ALTER TABLE `users` ADD COLUMN `work_shift_buffer_minutes` INTEGER NULL', 'SELECT 1')
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'work_shift_buffer_minutes');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
