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
