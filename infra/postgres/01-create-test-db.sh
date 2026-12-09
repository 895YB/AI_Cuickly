#!/bin/sh
# Runs once, when the Postgres volume is first created. Integration tests use this separate
# database because they migrate it down to an empty schema; never point them at the dev database.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "CREATE DATABASE ${POSTGRES_DB}_test OWNER ${POSTGRES_USER};"
