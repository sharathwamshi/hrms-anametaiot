-- Preserve closed-round history while allowing one vote per employee per round.
USE anametaiot_hrms;

ALTER TABLE `polls`
  ADD COLUMN `current_round` INTEGER NOT NULL DEFAULT 1;

ALTER TABLE `poll_votes`
  ADD COLUMN `round_number` INTEGER NOT NULL DEFAULT 1,
  DROP INDEX `uq_poll_vote_user`,
  ADD CONSTRAINT `uq_poll_vote_round_user`
    UNIQUE (`poll_id`, `round_number`, `user_id`);

CREATE TABLE `poll_rounds` (
  `id` INTEGER NOT NULL AUTO_INCREMENT,
  `poll_id` INTEGER NOT NULL,
  `round_number` INTEGER NOT NULL,
  `title` VARCHAR(200) NOT NULL,
  `description` TEXT NULL,
  `start_at` DATETIME NULL,
  `end_at` DATETIME NULL,
  `published_at` DATETIME NULL,
  `closed_at` DATETIME NOT NULL,
  `eligible_employees` INTEGER NOT NULL,
  `options_snapshot` JSON NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_poll_round_number` (`poll_id`, `round_number`),
  CONSTRAINT `fk_poll_rounds_poll`
    FOREIGN KEY (`poll_id`) REFERENCES `polls` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB;
