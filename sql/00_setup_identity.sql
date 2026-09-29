-- Run this ENTIRE file as an administrator in the dedicated Snowflake trial account.
-- In Snowsight on Mac: Command + Shift + Return runs all statements.
-- Substitute a locally generated RSA public key (base64 body, no PEM headers).
-- This creates an identity and role only. It creates no database or warehouse.
-- IF NOT EXISTS allows retry after partial execution without replacing existing objects.
-- It does not change an existing user's key. Inspect an unexpected existing identity.
USE ROLE ACCOUNTADMIN;
SELECT CURRENT_ROLE() AS ACTIVE_ROLE;
CREATE ROLE IF NOT EXISTS BENCHMARK_ROLE;
CREATE USER IF NOT EXISTS BENCHMARK_RUNNER
    TYPE = SERVICE
    DEFAULT_ROLE = BENCHMARK_ROLE
    RSA_PUBLIC_KEY = '<PUBLIC_KEY_BASE64>';
GRANT ROLE BENCHMARK_ROLE TO USER BENCHMARK_RUNNER;
SHOW USERS LIKE 'BENCHMARK_RUNNER';
SHOW GRANTS TO USER BENCHMARK_RUNNER;
-- Database and warehouse privileges will be scoped after the experiment is specified.
