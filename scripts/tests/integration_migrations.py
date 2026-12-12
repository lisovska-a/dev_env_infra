"""Run against disposable localhost PostgreSQL on port 55432, never against RDS."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import psycopg2

spec = importlib.util.spec_from_file_location('migration', Path(__file__).parents[1] / 'migrate-db-remote.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)
connect = psycopg2.connect


def local_connect(**kwargs):
    return connect(host='127.0.0.1', port=55432, user='postgres',
                   password='local-migration-test', dbname=kwargs['dbname'])


def main():
    config = {'region': 'us-east-1', 'host': 'unused', 'port': 5432, 'database': 'migration_test', 'secret_arn': 'test',
              'migrations': {'001_create_notes.sql': Path('app/migrations/001_create_notes.sql').read_text()}}
    with patch.object(migration.subprocess, 'check_output', return_value=json.dumps(
            {'username': 'test', 'password': 'not-a-real-credential'})), \
            patch.object(migration.psycopg2, 'connect', side_effect=local_connect):
        migration.migrate(config)
        migration.migrate(config)
        altered = {**config, 'migrations': {'001_create_notes.sql': 'SELECT 1'}}
        try:
            migration.migrate(altered)
        except ValueError:
            pass
        else:
            raise AssertionError('Modified applied migration was accepted')
        broken = {**config, 'migrations': {**config['migrations'],
                   '002_broken.sql': 'CREATE TABLE must_roll_back (id int); SELECT 1/0;'}}
        try:
            migration.migrate(broken)
        except psycopg2.Error:
            pass
        else:
            raise AssertionError('Broken migration unexpectedly passed')
    with local_connect(dbname='migration_test') as db:
        with db.cursor() as cursor:
            cursor.execute('SELECT count(*) FROM schema_migrations')
            assert cursor.fetchone()[0] == 1
            cursor.execute("SELECT to_regclass('notes'), to_regclass('must_roll_back')")
            assert cursor.fetchone() == ('notes', None)
    print('PASS: database creation, repeatability, checksum rejection, transactional failure rollback')


if __name__ == '__main__':
    main()
