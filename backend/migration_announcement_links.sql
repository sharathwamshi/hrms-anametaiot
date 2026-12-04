-- Store announcement links as ordered JSON while preserving existing announcements.
USE anametaiot_hrms;

SET @sql = (SELECT IF(COUNT(*) = 0,
    'ALTER TABLE `announcements` ADD COLUMN `links` JSON NULL',
    'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'announcements' AND COLUMN_NAME = 'links');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
