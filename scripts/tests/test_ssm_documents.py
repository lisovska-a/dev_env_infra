import os
"""Check the migration parameter boundary and pinned SSM document execution."""
import base64
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import ssm_command

spec = importlib.util.spec_from_file_location('migrate_controller', Path(__file__).parents[1] / 'migrate-db.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class DocumentTest(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, {'SSM_MIGRATE_DOCUMENT': 'app-migrate-dev'})
        config.start()
        self.addCleanup(config.stop)

    def test_migration_sends_data_not_shell_or_connection_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            deployment = Path(folder) / 'deployment.json'
            deployment.write_text(json.dumps({'instance_id': 'i-app', 'image_uri': 'repo@sha256:example',
                                              'host': 'caller-must-not-choose-the-database'}))
            sql = Path(folder) / '001_example.sql'
            sql.write_text("SELECT 'quotes and $(shell syntax) stay inside SQL';")
            with patch.object(sys, 'argv', ['migrate-db.py', str(deployment)]), \
                    patch.object(Path, 'glob', return_value=[sql]), \
                    patch.object(migration, 'run_command') as run:
                migration.main()
            instance, document, parameters = run.call_args.args
            self.assertEqual((instance, document), ('i-app', 'app-migrate-dev'))
            self.assertEqual(set(parameters), {'ImageUri', 'Migrations'})
            payload = json.loads(base64.b64decode(parameters['Migrations'][0]))
            self.assertEqual(payload, {'001_example.sql': sql.read_text()})

    def test_pins_default_version_and_fails_if_ssm_execution_fails(self):
        for status, code in [('Success', 0), ('Failed', 1)]:
            with self.subTest(status=status), patch.object(ssm_command, 'aws', side_effect=[
                {'Document': {'DocumentVersion': '7'}},
                {'Command': {'CommandId': 'command-1'}},
                {'Status': status, 'ResponseCode': code},
            ]) as aws:
                parameters = {'ImageUri': ['repo@sha256:example'], 'Migrations': ['e30=']}
                if code:
                    with self.assertRaisesRegex(RuntimeError, 'SSM command failed'):
                        ssm_command.run_command('i-app', 'app-migrate-dev', parameters)
                else:
                    self.assertEqual(ssm_command.run_command('i-app', 'app-migrate-dev', parameters), 'command-1')
                sent = aws.call_args_list[1].args
                self.assertEqual(sent[sent.index('--document-version') + 1], '7')
                self.assertEqual(json.loads(sent[sent.index('--parameters') + 1]), parameters)
