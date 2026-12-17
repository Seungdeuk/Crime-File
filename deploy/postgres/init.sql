-- PostgreSQL 이미지가 빈 데이터 볼륨을 준비할 때만 실행한다.
\set ON_ERROR_STOP on
\set password `cat /run/secrets/db_app`
BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE crimefile_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'password';
\unset password
REVOKE ALL ON DATABASE crimefile_dev FROM PUBLIC;
GRANT CONNECT ON DATABASE crimefile_dev TO crimefile_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
-- 최초 기동 시 버전 테이블과 게임 테이블을 작성한다.
GRANT USAGE, CREATE ON SCHEMA public TO crimefile_app;
ALTER ROLE crimefile_app IN DATABASE crimefile_dev SET search_path = public;
COMMIT;
