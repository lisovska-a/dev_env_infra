import os
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('state_check', Path(__file__).parents[1] / 'check-terraform-state.py')
state_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(state_check)


class StateCheckTest(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, {'AWS_ACCOUNT_ID': '123456789012', 'AWS_REGION': 'us-east-1', 'TF_STATE_BUCKET': 'state-test-123456789012', 'TF_STATE_KEY': 'dev/terraform.tfstate', 'TF_ECR_STATE_KEY': 'bootstrap/ecr.tfstate'})
        config.start()
        self.addCleanup(config.stop)

    def test_counts_managed_resources_only_and_detects_old_ecr_owner(self):
        state = {'version': 4, 'resources': [
            {'mode': 'data', 'instances': [{}]},
            {'mode': 'managed', 'type': 'aws_vpc', 'instances': [{}]},
            {'mode': 'managed', 'module': 'module.ecr', 'type': 'aws_ecr_repository', 'instances': [{}]},
        ]}
        self.assertEqual(state_check.managed_instances(state), (2, True))
        self.assertEqual(state_check.managed_instances({'version': 4, 'resources': []}), (0, False))

    def test_malformed_state_is_not_treated_as_empty(self):
        with self.assertRaises(ValueError):
            state_check.managed_instances({})

    def test_missing_key_can_skip_but_permission_errors_must_fail(self):
        with patch.object(state_check.subprocess, 'run', return_value=SimpleNamespace(
                returncode=254, stderr='An error occurred (NoSuchKey) when calling GetObject')):
            self.assertEqual(state_check.inspect('dev/terraform.tfstate'), (0, False))
        with patch.object(state_check.subprocess, 'run', return_value=SimpleNamespace(
                returncode=254, stderr='An error occurred (AccessDenied) when calling GetObject')):
            with self.assertRaisesRegex(RuntimeError, 'AccessDenied'):
                state_check.inspect('dev/terraform.tfstate')
