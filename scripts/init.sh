#!/bin/sh
set -eu
psql -X --set ON_ERROR_STOP=1 --username postgres --dbname postgres <<'SQL'
\getenv demo DEMO_PASSWORD
\getenv personal PERSONAL_PASSWORD
CREATE ROLE trajectory_demo LOGIN PASSWORD :'demo';
CREATE ROLE trajectory_personal LOGIN PASSWORD :'personal';
CREATE DATABASE trajectory_demo OWNER trajectory_demo;
CREATE DATABASE trajectory_personal OWNER trajectory_personal;
REVOKE CONNECT ON DATABASE trajectory_demo FROM PUBLIC;
REVOKE CONNECT ON DATABASE trajectory_personal FROM PUBLIC;
GRANT CONNECT ON DATABASE trajectory_demo TO trajectory_demo;
GRANT CONNECT ON DATABASE trajectory_personal TO trajectory_personal;
SQL
