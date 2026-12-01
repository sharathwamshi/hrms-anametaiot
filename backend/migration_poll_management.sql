-- Add poll management tables without changing existing employee or announcement data.
USE anametaiot_hrms;

CREATE TABLE IF NOT EXISTS `polls` (
  `id` INTEGER NOT NULL AUTO_INCREMENT,
  `title` VARCHAR(200) NOT NULL,
  `description` TEXT NULL,
  `start_at` DATETIME NULL,
  `end_at` DATETIME NULL,
  `is_published` BOOLEAN NOT NULL DEFAULT FALSE,
  `published_at` DATETIME NULL,
  `manually_closed` BOOLEAN NOT NULL DEFAULT FALSE,
  `created_by` INTEGER NOT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `ix_polls_published` (`is_published`, `start_at`, `end_at`),
  CONSTRAINT `fk_polls_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS `poll_options` (
  `id` INTEGER NOT NULL AUTO_INCREMENT,
  `poll_id` INTEGER NOT NULL,
  `label` VARCHAR(300) NOT NULL,
  `position` INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_poll_options_id_poll` (`id`, `poll_id`),
  KEY `ix_poll_options_poll` (`poll_id`, `position`),
  CONSTRAINT `fk_poll_options_poll` FOREIGN KEY (`poll_id`) REFERENCES `polls` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS `poll_votes` (
  `id` INTEGER NOT NULL AUTO_INCREMENT,
  `poll_id` INTEGER NOT NULL,
  `option_id` INTEGER NOT NULL,
  `user_id` INTEGER NOT NULL,
  `comment` VARCHAR(1000) NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_poll_vote_user` (`poll_id`, `user_id`),
  KEY `ix_poll_votes_option` (`option_id`),
  CONSTRAINT `fk_poll_votes_poll` FOREIGN KEY (`poll_id`) REFERENCES `polls` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_poll_votes_option_poll` FOREIGN KEY (`option_id`, `poll_id`) REFERENCES `poll_options` (`id`, `poll_id`),
  CONSTRAINT `fk_poll_votes_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB;
