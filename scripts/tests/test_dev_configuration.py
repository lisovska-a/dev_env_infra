"""Exercise the configuration boundary without GitHub or AWS credentials."""
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


config = module('dev_config', 'configure-dev.py')
policies = module('policy_templates', 'render-policies.py')


class DevConfigurationTest(unittest.TestCase):
    def setUp(self):
        self.values = json.loads((ROOT / 'config/dev.example.json').read_text())

    def test_exports_consistent_script_and_terraform_values(self):
        values = config.configuration(self.values, 'example/project')
        self.assertEqual(values['TF_VAR_aws_account_id'], values['AWS_ACCOUNT_ID'])
        self.assertEqual(values['TF_VAR_repository_name'], values['ECR_REPOSITORY_NAME'])
        self.assertEqual(values['TF_VAR_github_repository'], 'example/project')
        self.assertEqual(values['TF_VAR_enable_github_runner'], 'true')
        self.assertEqual(values['TF_VAR_ssm_bootstrap_document'], values['SSM_BOOTSTRAP_DOCUMENT'])
        self.assertNotIn('TF_VAR_ami_id', values)  # Preserve the Terraform null default.
        self.assertFalse(any(key.startswith(('GITHUB_', 'RUNNER_')) for key in values))

    def test_fails_before_aws_on_missing_or_unsafe_configuration(self):
        for change in ({'TF_STATE_BUCKET': ''}, {'TF_STATE_KEY': self.values['TF_ECR_STATE_KEY']},
                       {'TF_PLAN_ROLE_ARN': 'arn:aws:iam::999999999999:role/wrong'},
                       {'PROJECT_NAME': 'example\nAWS_PROFILE=attacker'},
                       {'TF_SETTINGS_JSON': '{"aws_account_id":"999999999999"}'},
                       {'TF_SETTINGS_JSON': json.dumps({'db_engine_version': '17\nINJECTED=value'})},
                       {'TF_SETTINGS_JSON': '{"enable_github_runner":"false"}'}):
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError)):
                config.configuration({**self.values, **change}, 'example/project')

    def test_all_iam_templates_render_and_keep_configuration_values_as_data(self):
        values = config.configuration(self.values, 'example/project')
        with patch.dict(os.environ, values, clear=True):
            for directory in ('scripts/policies', 'docs/manual-oidc', 'docs/ecr-bootstrap'):
                for path in (ROOT / directory).glob('*.json'):
                    with self.subTest(path=path):
                        output = json.dumps(policies.render(json.loads(path.read_text())))
                        self.assertNotIn('${', output)
            os.environ['DISPLAY_VALUE'] = 'quotes " stay data'
            self.assertEqual(policies.render({'value': '${DISPLAY_VALUE}'}),
                             {'value': 'quotes " stay data'})


if __name__ == '__main__':
    unittest.main()
