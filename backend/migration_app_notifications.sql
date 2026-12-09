-- Store push-triggered events in a per-user in-app notification inbox.
-- Safe to apply more than once.
USE anametaiot_hrms;

CREATE TABLE IF NOT EXISTS app_notifications (
    id INTEGER NOT NULL AUTO_INCREMENT,
    user_id INTEGER NOT NULL,
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    data JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at DATETIME NULL,
    PRIMARY KEY (id),
    KEY ix_app_notifications_user_id (user_id),
    CONSTRAINT fk_app_notifications_user
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;
