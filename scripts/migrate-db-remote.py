#!/usr/bin/env python3
"""Executed on the backend host; secrets stay in process memory."""
import base64
import hashlib
import json
import subprocess
import sys

import psycopg2
from psycopg2 import sql


def migrate(config):
    secret = json.loads(subprocess.check_output([
        'aws', 'secretsmanager', 'get-secret-value', '--region', config['region'],
        '--secret-id', config['secret_arn'], '--query', 'SecretString', '--output', 'text'
    ], text=True))
    connection = dict(host=config['host'], port=config['port'], user=secret['username'],
                      password=secret['password'], sslmode='verify-full',
                      sslrootcert='/etc/ssl/certs/rds-global-bundle.pem', connect_timeout=15)
    # CREATE DATABASE requires autocommit; the session lock serializes creation.
    admin = psycopg2.connect(dbname='postgres', **connection)
    try:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute("SET statement_timeout = '120s'")
            cursor.execute('SELECT pg_advisory_lock(73190421)')
            cursor.execute('SELECT 1 FROM pg_database WHERE datname = %s', (config['database'],))
            if not cursor.fetchone():
                cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(config['database'])))
    finally:
        admin.close()
    database = psycopg2.connect(dbname=config['database'], **connection)
    try:
        # The DDL and its ledger entry commit together; a failure rolls both back.
        with database:
            with database.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '120s'")
                cursor.execute('SELECT pg_advisory_xact_lock(73190422)')
                cursor.execute('CREATE TABLE IF NOT EXISTS schema_migrations '
                               '(version text PRIMARY KEY, checksum text NOT NULL, '
                               'applied_at timestamptz NOT NULL DEFAULT now())')
                for version, statement in sorted(config['migrations'].items()):
                    checksum = hashlib.sha256(statement.encode()).hexdigest()
                    cursor.execute('SELECT checksum FROM schema_migrations WHERE version = %s', (version,))
                    previous = cursor.fetchone()
                    if previous:
                        if previous[0] != checksum:
                            raise ValueError(f'Applied migration changed: {version}')
                        print(f'Already applied: {version}')
                        continue
                    cursor.execute(statement)
                    cursor.execute('INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)',
                                   (version, checksum))
                    print(f'Applied: {version}')
    finally:
        database.close()


if __name__ == '__main__':
    try:
        # Connection metadata is embedded in the Terraform-managed document.
        config = json.loads(base64.b64decode(sys.argv[2], validate=True))
        config['migrations'] = json.loads(base64.b64decode(sys.argv[1], validate=True))
        migrate(config)
    except Exception as error:
        # Connection errors may contain connection details; don't log credentials.
        print(f'Migration failed ({type(error).__name__}); check DB access and migration SQL.', file=sys.stderr)
        sys.exit(1)
