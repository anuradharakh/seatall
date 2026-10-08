-- Runs once, the first time the local Postgres volume is created.
-- Creates the separate database used only by the test suite.
CREATE DATABASE seatall_test OWNER seatall;
