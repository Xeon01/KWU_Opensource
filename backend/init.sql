-- N-Trip database setup: run this one file using MySQL 8 / MySQL Workbench.
-- Fresh install: creates empty real and demo schemas. Demo seeds are created on demand.
-- Existing supported N-Trip schemas: adds missing auth and membership columns/indexes.
-- No real account/trip records are reset. Explicitly tagged demo rows are removed.
-- Back up an existing n_trip database before running. Do not execute against an unrelated database.
-- MySQL DDL commits implicitly.

CREATE DATABASE IF NOT EXISTS n_trip
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE n_trip;

CREATE TABLE IF NOT EXISTS users (
  user_id INT NOT NULL AUTO_INCREMENT,
  user_password VARCHAR(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  user_name VARCHAR(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  user_email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_general_ci NULL,
  demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  PRIMARY KEY (user_id),
  UNIQUE KEY uq_users_email (user_email),
  UNIQUE KEY uq_users_demo_key (demo_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trips (
  trip_id INT NOT NULL AUTO_INCREMENT,
  trip_name VARCHAR(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  trip_user_id INT NOT NULL,
  settlement_currency CHAR(3) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'KRW',
  demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  PRIMARY KEY (trip_id),
  UNIQUE KEY uq_trips_demo_key (demo_key),
  KEY trip_user_id (trip_user_id),
  CONSTRAINT trips_ibfk_1
    FOREIGN KEY (trip_user_id) REFERENCES users (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trip_participants (
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  active TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (trip_id, user_id),
  KEY user_id (user_id),
  CONSTRAINT trip_participants_ibfk_1
    FOREIGN KEY (trip_id) REFERENCES trips (trip_id),
  CONSTRAINT trip_participants_ibfk_2
    FOREIGN KEY (user_id) REFERENCES users (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS expenses (
  expense_id INT NOT NULL AUTO_INCREMENT,
  trip_id INT NOT NULL,
  expense_category VARCHAR(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'other',
  paid_by INT NOT NULL,
  original_amount DECIMAL(15,4) NOT NULL,
  expense_currency CHAR(3) COLLATE utf8mb4_unicode_ci NOT NULL,
  amount DECIMAL(15,4) NOT NULL,
  paid_at DATETIME NOT NULL,
  PRIMARY KEY (expense_id),
  UNIQUE KEY expense_id (expense_id, trip_id),
  KEY trip_id (trip_id, paid_by),
  CONSTRAINT expenses_ibfk_1
    FOREIGN KEY (trip_id, paid_by)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS expense_participants (
  expense_id INT NOT NULL,
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  share_amount DECIMAL(15,4) NOT NULL,
  PRIMARY KEY (expense_id, user_id),
  KEY expense_id (expense_id, trip_id),
  KEY trip_id (trip_id, user_id),
  CONSTRAINT expense_participants_ibfk_1
    FOREIGN KEY (expense_id, trip_id)
    REFERENCES expenses (expense_id, trip_id),
  CONSTRAINT expense_participants_ibfk_2
    FOREIGN KEY (trip_id, user_id)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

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

CREATE TABLE IF NOT EXISTS schedules (
  schedule_id INT NOT NULL AUTO_INCREMENT,
  trip_id INT NOT NULL,
  created_by INT NOT NULL,
  title VARCHAR(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  description TEXT COLLATE utf8mb4_unicode_ci NULL,
  category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'general',
  location_name VARCHAR(150) COLLATE utf8mb4_unicode_ci NULL,
  latitude DECIMAL(9,6) NULL,
  longitude DECIMAL(9,6) NULL,
  start_at DATETIME NOT NULL,
  end_at DATETIME NOT NULL,
  all_day TINYINT(1) NOT NULL DEFAULT 0,
  color VARCHAR(7) CHARACTER SET ascii COLLATE ascii_general_ci NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  PRIMARY KEY (schedule_id),
  KEY ix_schedules_trip_range (trip_id, start_at, end_at),
  KEY ix_schedules_trip_category (trip_id, category),
  KEY ix_schedules_creator (trip_id, created_by),
  CONSTRAINT fk_schedules_trip
    FOREIGN KEY (trip_id) REFERENCES trips (trip_id) ON DELETE CASCADE,
  CONSTRAINT fk_schedules_creator
    FOREIGN KEY (trip_id, created_by)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trip_invitations (
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  PRIMARY KEY (trip_id, user_id),
  FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Conditional upgrades for older N-Trip databases (safe to repeat).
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

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'trip_participants' AND COLUMN_NAME = 'active'),
  'SELECT ''trip_participants.active already exists'' AS migration_note',
  'ALTER TABLE trip_participants ADD COLUMN active TINYINT(1) NOT NULL DEFAULT 1');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

-- Add a separate classification without overwriting existing expense descriptions.
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'expenses' AND COLUMN_NAME = 'category'),
  'SELECT ''expenses.category already exists'' AS migration_note',
  'ALTER TABLE expenses ADD COLUMN category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT ''other'' AFTER expense_category');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

-- Delete only explicitly tagged demo trips and their dependent records.
START TRANSACTION;
DELETE FROM expense_participants WHERE trip_id IN (SELECT trip_id FROM trips WHERE demo_key IS NOT NULL);
DELETE FROM expenses WHERE trip_id IN (SELECT trip_id FROM trips WHERE demo_key IS NOT NULL);
DELETE FROM schedules WHERE trip_id IN (SELECT trip_id FROM trips WHERE demo_key IS NOT NULL);
DELETE FROM trip_invitations WHERE trip_id IN (SELECT trip_id FROM trips WHERE demo_key IS NOT NULL);
DELETE FROM trip_participants WHERE trip_id IN (SELECT trip_id FROM trips WHERE demo_key IS NOT NULL);
DELETE FROM trips WHERE demo_key IS NOT NULL;
-- Keep any anomalous demo-marked users referenced by real trips for manual review.
DELETE FROM users WHERE demo_key IS NOT NULL
  AND user_id NOT IN (SELECT trip_user_id FROM trips)
  AND user_id NOT IN (SELECT user_id FROM trip_participants);
COMMIT;
SELECT user_id, demo_key FROM users WHERE demo_key IS NOT NULL;

-- Separate demo-only schema. No real accounts or trips are copied.
CREATE DATABASE IF NOT EXISTS n_trip_demo
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE n_trip_demo;

CREATE TABLE IF NOT EXISTS users (
  user_id INT NOT NULL AUTO_INCREMENT,
  user_password VARCHAR(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  user_name VARCHAR(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  user_email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_general_ci NULL,
  demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  PRIMARY KEY (user_id),
  UNIQUE KEY uq_users_email (user_email),
  UNIQUE KEY uq_users_demo_key (demo_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trips (
  trip_id INT NOT NULL AUTO_INCREMENT,
  trip_name VARCHAR(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  trip_user_id INT NOT NULL,
  settlement_currency CHAR(3) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'KRW',
  demo_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  PRIMARY KEY (trip_id),
  UNIQUE KEY uq_trips_demo_key (demo_key),
  KEY trip_user_id (trip_user_id),
  CONSTRAINT trips_ibfk_1
    FOREIGN KEY (trip_user_id) REFERENCES users (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trip_participants (
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  active TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (trip_id, user_id),
  KEY user_id (user_id),
  CONSTRAINT trip_participants_ibfk_1
    FOREIGN KEY (trip_id) REFERENCES trips (trip_id),
  CONSTRAINT trip_participants_ibfk_2
    FOREIGN KEY (user_id) REFERENCES users (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS expenses (
  expense_id INT NOT NULL AUTO_INCREMENT,
  trip_id INT NOT NULL,
  expense_category VARCHAR(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'other',
  paid_by INT NOT NULL,
  original_amount DECIMAL(15,4) NOT NULL,
  expense_currency CHAR(3) COLLATE utf8mb4_unicode_ci NOT NULL,
  amount DECIMAL(15,4) NOT NULL,
  paid_at DATETIME NOT NULL,
  PRIMARY KEY (expense_id),
  UNIQUE KEY expense_id (expense_id, trip_id),
  KEY trip_id (trip_id, paid_by),
  CONSTRAINT expenses_ibfk_1
    FOREIGN KEY (trip_id, paid_by)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS expense_participants (
  expense_id INT NOT NULL,
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  share_amount DECIMAL(15,4) NOT NULL,
  PRIMARY KEY (expense_id, user_id),
  KEY expense_id (expense_id, trip_id),
  KEY trip_id (trip_id, user_id),
  CONSTRAINT expense_participants_ibfk_1
    FOREIGN KEY (expense_id, trip_id)
    REFERENCES expenses (expense_id, trip_id),
  CONSTRAINT expense_participants_ibfk_2
    FOREIGN KEY (trip_id, user_id)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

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

CREATE TABLE IF NOT EXISTS schedules (
  schedule_id INT NOT NULL AUTO_INCREMENT,
  trip_id INT NOT NULL,
  created_by INT NOT NULL,
  title VARCHAR(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  description TEXT COLLATE utf8mb4_unicode_ci NULL,
  category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'general',
  location_name VARCHAR(150) COLLATE utf8mb4_unicode_ci NULL,
  latitude DECIMAL(9,6) NULL,
  longitude DECIMAL(9,6) NULL,
  start_at DATETIME NOT NULL,
  end_at DATETIME NOT NULL,
  all_day TINYINT(1) NOT NULL DEFAULT 0,
  color VARCHAR(7) CHARACTER SET ascii COLLATE ascii_general_ci NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  PRIMARY KEY (schedule_id),
  KEY ix_schedules_trip_range (trip_id, start_at, end_at),
  KEY ix_schedules_trip_category (trip_id, category),
  KEY ix_schedules_creator (trip_id, created_by),
  CONSTRAINT fk_schedules_trip
    FOREIGN KEY (trip_id) REFERENCES trips (trip_id) ON DELETE CASCADE,
  CONSTRAINT fk_schedules_creator
    FOREIGN KEY (trip_id, created_by)
    REFERENCES trip_participants (trip_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trip_invitations (
  trip_id INT NOT NULL,
  user_id INT NOT NULL,
  PRIMARY KEY (trip_id, user_id),
  FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS demo_workspace_members (
  workspace_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  user_id INT NOT NULL,
  PRIMARY KEY (user_id),
  KEY ix_demo_workspace (workspace_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Add a separate classification without overwriting existing expense descriptions.
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'expenses' AND COLUMN_NAME = 'category'),
  'SELECT ''expenses.category already exists'' AS migration_note',
  'ALTER TABLE expenses ADD COLUMN category VARCHAR(30) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT ''other'' AFTER expense_category');
PREPARE ntrip_stmt FROM @ddl;
EXECUTE ntrip_stmt;
DEALLOCATE PREPARE ntrip_stmt;

USE n_trip;
