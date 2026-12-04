#!/usr/bin/env python3
# Creates the NON-superuser application role that owns the platform database.
# Superusers bypass Row-Level Security, so the application must never use one.
import os
import subprocess
import sys

def main():
    app_db_user = os.environ['APP_DB_USER']
    app_db_password = os.environ['APP_DB_PASSWORD']
    app_db_name = os.environ['APP_DB_NAME']

    # Construct $$ dynamically to avoid any shell expansion
    dollar_dollar = chr(36) * 2  # $$

    sql = f"""
DO {dollar_dollar} BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{app_db_user}') THEN
    CREATE ROLE {app_db_user} LOGIN PASSWORD '{app_db_password}' NOSUPERUSER NOBYPASSRLS NOCREATEROLE NOCREATEDB;
  END IF;
END {dollar_dollar};
SELECT 'CREATE DATABASE {app_db_name} OWNER {app_db_user}' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '{app_db_name}')\gexec
\\c {app_db_name}
CREATE EXTENSION IF NOT EXISTS vector;
"""

    result = subprocess.run(
        ['psql', '-v', 'ON_ERROR_STOP=1', '--username', 'postgres'],
        input=sql.encode(),
        capture_output=True
    )
    if result.returncode != 0:
        print(result.stderr.decode(), file=sys.stderr)
        sys.exit(result.returncode)
    print(result.stdout.decode())

if __name__ == '__main__':
    main()