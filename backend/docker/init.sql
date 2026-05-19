-- Initialize PlantGenie database
-- This script runs when the MySQL container is first created

-- Create database if not exists (already done by MYSQL_DATABASE env var, but just in case)
CREATE DATABASE IF NOT EXISTS plantgenie CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE plantgenie;

-- Grant privileges
GRANT ALL PRIVILEGES ON plantgenie.* TO 'root'@'%';
FLUSH PRIVILEGES;
