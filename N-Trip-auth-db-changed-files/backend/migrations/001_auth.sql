-- MySQL 8.x, run with an explicitly selected, backed-up database.
-- Review DATABASE_MIGRATION.md first. DDL is not transactionally reversible.
-- Repeatable for the known original schema or this migration's own partial application.
-- If any pre-existing auth columns/indexes differ, stop and reconcile manually.
SELECT DATABASE() AS target_database;
SHOW CREATE TABLE users;
SHOW CREATE TABLE trips;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'user_email'),
  'SELECT ''users.user_email already exists'' AS migration_note',
  'ALTER TABLE users ADD COLUMN user_email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_general_ci NULL');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'demo_key'),
  'SELECT ''users.demo_key already exists'' AS migration_note',
  'ALTER TABLE users ADD COLUMN demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'uq_users_email'),
  'SELECT ''users.uq_users_email already exists'' AS migration_note',
  'ALTER TABLE users ADD UNIQUE KEY uq_users_email (user_email)');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'uq_users_demo_key'),
  'SELECT ''users.uq_users_demo_key already exists'' AS migration_note',
  'ALTER TABLE users ADD UNIQUE KEY uq_users_demo_key (demo_key)');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'trips' AND COLUMN_NAME = 'demo_key'),
  'SELECT ''trips.demo_key already exists'' AS migration_note',
  'ALTER TABLE trips ADD COLUMN demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'trips' AND INDEX_NAME = 'uq_trips_demo_key'),
  'SELECT ''trips.uq_trips_demo_key already exists'' AS migration_note',
  'ALTER TABLE trips ADD UNIQUE KEY uq_trips_demo_key (demo_key)');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

CREATE TABLE IF NOT EXISTS auth_sessions (
  session_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  user_id INT NOT NULL,
  created_at DATETIME(6) NOT NULL,
  expires_at DATETIME(6) NOT NULL,
  PRIMARY KEY (session_hash),
  KEY ix_auth_sessions_user (user_id),
  KEY ix_auth_sessions_expiry (expires_at),
  CONSTRAINT fk_auth_sessions_user FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SHOW CREATE TABLE users;
SHOW CREATE TABLE trips;
SHOW CREATE TABLE auth_sessions;
