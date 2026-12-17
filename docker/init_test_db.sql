\set ON_ERROR_STOP on

CREATE DATABASE coworking_test;

\connect coworking_test

\i /docker-entrypoint-initdb.d/01_schema.sql
\i /docker-entrypoint-initdb.d/02_constraints.sql