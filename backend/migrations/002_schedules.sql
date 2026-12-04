-- MySQL 8.x, run with an explicitly selected, backed-up database.
-- Repeatable migration adding calendar-based schedule storage.
SELECT DATABASE() AS target_database;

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

SHOW CREATE TABLE schedules;
