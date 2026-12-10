#!/bin/sh
set -eu
psql --username "$POSTGRES_USER" --dbname sve -v ON_ERROR_STOP=1 -v app_password="$SVE_DB_PASSWORD" <<'SQL'
CREATE ROLE sve LOGIN PASSWORD :'app_password' NOSUPERUSER NOBYPASSRLS;
ALTER DATABASE sve OWNER TO sve;
GRANT ALL ON SCHEMA public TO sve;
SQL
