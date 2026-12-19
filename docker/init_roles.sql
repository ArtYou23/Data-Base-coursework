\set ON_ERROR_STOP on

\getenv app_password APP_DB_PASSWORD

\connect coworking

\i /opt/database/roles.sql

ALTER ROLE coworking_app PASSWORD :'app_password';

\connect coworking_test

\i /opt/database/roles.sql

\unset app_password