\set ON_ERROR_STOP on
\getenv reader_password DATACRAFT_DB_PASSWORD

BEGIN;

\i /opt/datacraft/schema.sql

CREATE ROLE datacraft LOGIN PASSWORD :'reader_password';
GRANT CONNECT ON DATABASE datacraft_dev TO datacraft;
GRANT USAGE ON SCHEMA public TO datacraft;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO datacraft;

COMMIT;
