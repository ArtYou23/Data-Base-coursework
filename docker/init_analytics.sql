\set ON_ERROR_STOP on

\connect coworking

\i /opt/analytics/views.sql
\i /opt/analytics/indexes.sql

\connect coworking_test

\i /opt/analytics/views.sql
\i /opt/analytics/indexes.sql
