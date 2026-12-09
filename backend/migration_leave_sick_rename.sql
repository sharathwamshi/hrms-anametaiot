-- Leave types: "Paid Leave" becomes "Sick Leave"; the old "Sick Leave" type is removed.
--
-- Result: two leave types.
--   Sick Leave   (category 'sick')   = the former Paid Leave, unchanged rules: 6 days a year,
--                                      balance-based, no salary deduction, usable after
--                                      three months of service. Same id, balances, entitlements.
--   Casual Leave (category 'casual') = unchanged: no limit, counts as absence (salary deduction).
--
-- Requests under the old Sick Leave type move to the type they were approved as, so every
-- past month keeps the same pay result. Pending / rejected / cancelled ones move to the new
-- Sick Leave. Each moved request gets a "Was Sick Leave" line in its review history.
-- No leave request is deleted. The old type's balance rows (always 0 allocated, 0 used under
-- the current rules) are copied to `leave_balances_retired_sick_backup` before removal.
--
-- Requires migration_leave_redesign.sql to have been imported earlier (it created "Paid Leave").
-- HOW TO USE: back up the database, then import this file in phpMyAdmin (Import tab) on the
-- HRMS database BEFORE deploying the new backend code. Safe to re-run: a second run finds
-- nothing left to move and changes nothing. The SELECTs at the end show the result.

-- ---------------------------------------------------------------------------
-- 1) New column: leave_types.category  ('sick' | 'casual')
-- ---------------------------------------------------------------------------
SET @sql = (SELECT IF(COUNT(*) = 0,
  'ALTER TABLE `leave_types` ADD COLUMN `category` VARCHAR(20) NULL',
  'SELECT 1')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'leave_types' AND COLUMN_NAME = 'category');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS `leave_balances_retired_sick_backup` (
  `id` INT NOT NULL,
  `user_id` INT NOT NULL,
  `leave_type_id` INT NOT NULL,
  `year` INT NOT NULL,
  `allocated` FLOAT NULL,
  `used` FLOAT NULL,
  `backed_up_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Numbers before (shown again at the end for comparison)
SELECT
  (SELECT COUNT(*) FROM leave_requests) AS requests_before,
  (SELECT COALESCE(SUM(b.used), 0) FROM leave_balances b JOIN leave_types t ON t.id = b.leave_type_id
     WHERE t.name = 'Paid Leave' OR (t.name = 'Sick Leave' AND t.category = 'sick')) AS sick_balance_used_before;

-- ---------------------------------------------------------------------------
-- 2) Data changes, all in one transaction
-- ---------------------------------------------------------------------------
START TRANSACTION;

-- The three types as they are before this migration. On a re-run @old_sick and @paid are NULL,
-- so every statement below matches no rows.
SET @old_sick = (SELECT id FROM leave_types
                 WHERE name IN ('Sick Leave', 'Sick Leave (retired)') AND category IS NULL
                 ORDER BY id LIMIT 1);
SET @paid     = (SELECT id FROM leave_types WHERE name = 'Paid Leave' ORDER BY id LIMIT 1);
SET @casual   = (SELECT id FROM leave_types
                 WHERE name = 'Casual Leave' OR category = 'casual' ORDER BY id LIMIT 1);
SET @super_admin = (SELECT id FROM users WHERE role = 'super_admin' AND is_active = 1 ORDER BY id LIMIT 1);
SET @can_move = (@old_sick IS NOT NULL AND @paid IS NOT NULL AND @casual IS NOT NULL);

-- 2a) Free the name "Sick Leave" (leave_types.name is unique).
UPDATE leave_types SET name = 'Sick Leave (retired)' WHERE id = @old_sick AND @can_move;

-- 2b) History line on every request being moved: "Was Sick Leave ...".
--     Reviewer = the original approver, else the first active Super Admin, else the employee
--     (leave_review_history.reviewer_id can't be empty).
INSERT INTO leave_review_history (leave_request_id, reviewer_id, action, comment, created_at)
SELECT r.id,
       COALESCE(r.reviewed_by, @super_admin, r.user_id),
       'note',
       CONCAT('Was Sick Leave',
              CASE
                WHEN r.status = 'approved' AND r.final_classification = 'paid'   THEN ', approved as Paid'
                WHEN r.status = 'approved' AND r.final_classification = 'casual' THEN ', approved as Casual'
                WHEN r.status = 'approved'                                       THEN ', approved without classification'
                ELSE ''
              END,
              '. Moved to ',
              CASE
                WHEN r.status = 'approved' AND COALESCE(r.final_classification, '') <> 'paid' THEN 'Casual Leave'
                ELSE 'Sick Leave'
              END,
              ' when Paid Leave was renamed Sick Leave.'),
       UTC_TIMESTAMP()
FROM leave_requests r
WHERE r.leave_type_id = @old_sick AND @can_move;

-- 2c) Move the requests.
--     approved as Paid                    -> new Sick Leave (days were already on the Paid balance)
--     approved as Casual / unclassified   -> Casual Leave  (they were loss-of-pay days, they stay so)
--     pending, rejected, cancelled        -> new Sick Leave (pending ones are decided against the balance)
UPDATE leave_requests
SET leave_type_id = CASE
      WHEN status = 'approved' AND COALESCE(final_classification, '') <> 'paid' THEN @casual
      ELSE @paid
    END
WHERE leave_type_id = @old_sick AND @can_move;

-- 2d) Entitlement change history of the old type now sits with the new Sick Leave.
UPDATE leave_entitlement_audit SET leave_type_id = @paid WHERE leave_type_id = @old_sick AND @can_move;

-- 2e) Keep a copy of the old type's balance rows, then remove them and the type itself.
INSERT IGNORE INTO leave_balances_retired_sick_backup (id, user_id, leave_type_id, year, allocated, used, backed_up_at)
SELECT id, user_id, leave_type_id, year, allocated, used, UTC_TIMESTAMP()
FROM leave_balances WHERE leave_type_id = @old_sick AND @can_move;
DELETE FROM leave_balances WHERE leave_type_id = @old_sick AND @can_move;
DELETE FROM leave_types
WHERE id = @old_sick AND @can_move
  AND NOT EXISTS (SELECT 1 FROM leave_requests WHERE leave_type_id = @old_sick);

-- 2f) Paid Leave becomes Sick Leave (same id, quota, balances and entitlements).
UPDATE leave_types SET name = 'Sick Leave', category = 'sick' WHERE id = @paid;

-- 2g) Categories for everything else.
UPDATE leave_types SET category = 'casual' WHERE category IS NULL AND LOWER(name) LIKE '%casual%';
UPDATE leave_types SET category = 'sick'   WHERE category IS NULL AND name <> 'Sick Leave (retired)';

COMMIT;

-- ---------------------------------------------------------------------------
-- 3) Lock the column (only once every row has a category)
-- ---------------------------------------------------------------------------
SET @sql = (SELECT IF(
  (SELECT COUNT(*) FROM leave_types WHERE category IS NULL) = 0
  AND (SELECT IS_NULLABLE FROM information_schema.COLUMNS
       WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'leave_types' AND COLUMN_NAME = 'category') = 'YES',
  'ALTER TABLE `leave_types` MODIFY COLUMN `category` VARCHAR(20) NOT NULL DEFAULT ''sick''',
  'SELECT 1'));
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- ---------------------------------------------------------------------------
-- 4) Checks — expected:
--    leave types: exactly "Sick Leave" (sick) and "Casual Leave" (casual)
--    requests_after = requests_before; requests_on_retired_type = 0
--    sick_balance_used_after = sick_balance_used_before
-- ---------------------------------------------------------------------------
SELECT id, name, category, annual_quota FROM leave_types ORDER BY id;
SELECT
  (SELECT COUNT(*) FROM leave_requests) AS requests_after,
  (SELECT COUNT(*) FROM leave_requests r JOIN leave_types t ON t.id = r.leave_type_id
     WHERE t.name = 'Sick Leave (retired)') AS requests_on_retired_type,
  (SELECT COALESCE(SUM(b.used), 0) FROM leave_balances b JOIN leave_types t ON t.id = b.leave_type_id
     WHERE t.category = 'sick') AS sick_balance_used_after,
  (SELECT COUNT(*) FROM leave_review_history WHERE action = 'note' AND comment LIKE 'Was Sick Leave%') AS moved_with_history_note;
