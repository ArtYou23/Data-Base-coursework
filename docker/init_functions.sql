\set ON_ERROR_STOP on

\connect coworking

\i /opt/database/functions.sql
\i /opt/database/triggers.sql

\connect coworking_test

\i /opt/database/functions.sql
\i /opt/database/triggers.sql