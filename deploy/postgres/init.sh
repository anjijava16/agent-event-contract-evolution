#!/bin/bash
# Runs once, when the database is initialised.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v reader="$MCP_DB_PASSWORD" <<'SQL'
CREATE DATABASE checkpoints;
-- The MCP server reads earlier reviews for the planner. It gets SELECT on tables that Flyway creates later.
CREATE ROLE mcp_reader LOGIN PASSWORD :'reader';
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO mcp_reader;
SQL
