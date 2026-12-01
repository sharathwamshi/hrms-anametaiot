-- Add scheduled publication support without changing existing polls or votes.
USE anametaiot_hrms;

ALTER TABLE `polls`
  ADD COLUMN `scheduled_publish_at` DATETIME NULL,
  ADD INDEX `ix_polls_scheduled_publish_at` (`scheduled_publish_at`);
