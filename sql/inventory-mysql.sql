-- MySQL 8 version of data/inventory.db (SQLite), for Day 7 (Cloud SQL).
-- Generated from the SQLite file; contains only demo data, no secrets.
-- Import target database: inventory (created with gcloud sql databases create).

SET NAMES utf8mb4;

CREATE TABLE fruit (
  fruit_id    INT AUTO_INCREMENT PRIMARY KEY,
  fruit_name  VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE fruit_type (
  fruit_type_id    INT AUTO_INCREMENT PRIMARY KEY,
  fruit_type_name  VARCHAR(100) NOT NULL UNIQUE,
  fruit_id         INT,
  FOREIGN KEY (fruit_id) REFERENCES fruit (fruit_id)
);

CREATE TABLE location (
  location_id    INT AUTO_INCREMENT PRIMARY KEY,
  location_name  VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE fruit_type_location (
  fruit_type_location_id  INT AUTO_INCREMENT PRIMARY KEY,
  fruit_type_id           INT,
  location_id             INT,
  price                   DECIMAL(8,2) NOT NULL,
  FOREIGN KEY (fruit_type_id) REFERENCES fruit_type (fruit_type_id),
  FOREIGN KEY (location_id)   REFERENCES location (location_id)
);

INSERT INTO fruit (fruit_id, fruit_name) VALUES
  (1, 'Apple'),
  (2, 'Orange');

INSERT INTO location (location_id, location_name) VALUES
  (1, 'Costco'),
  (2, 'Food Basic'),
  (3, 'Freshco');

INSERT INTO fruit_type (fruit_type_id, fruit_type_name, fruit_id) VALUES
  (1, 'Gala', 1),
  (2, 'Golden Delicious', 1),
  (3, 'Red Delicious', 1);

INSERT INTO fruit_type_location (fruit_type_location_id, fruit_type_id, location_id, price) VALUES
  (1, 1, 1, 2.5),
  (2, 1, 2, 2.25),
  (3, 2, 2, 2.25),
  (4, 3, 1, 2.3);
