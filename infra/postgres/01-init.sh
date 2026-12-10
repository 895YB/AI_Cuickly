#!/bin/sh
# Runs once, when the Postgres volume is first created.
# 1. A separate test database: integration tests migrate it down to an empty schema,
#    so they must never point at the dev database. Skipped when CAIRN_CREATE_TEST_DB=0
#    (production, docker-compose.prod.yml).
# 2. Database roles (cluster-wide):
#    - cairn_app: NOLOGIN group that holds the API's table privileges (granted by migrations).
#    - $APP_DB_USER: the login the API uses. Not a superuser, not the table owner, no BYPASSRLS,
#      so PostgreSQL row-level security applies to every query it makes.
set -e
if [ "${CAIRN_CREATE_TEST_DB:-1}" = "1" ]; then
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -c "CREATE DATABASE ${POSTGRES_DB}_test OWNER ${POSTGRES_USER};"
fi
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE cairn_app NOLOGIN;
CREATE ROLE ${APP_DB_USER} LOGIN PASSWORD '${APP_DB_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS IN ROLE cairn_app;
SQL
