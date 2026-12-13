"""ALB health alone must not hide a failed or stale State Manager execution."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
spec = importlib.util.spec_from_file_location('bootstrap_check', Path(__file__).resolve().parents[1] / 'check-app-bootstrap.py')
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapCheckTest(unittest.TestCase):
    def test_waits_for_the_current_version_instead_of_accepting_old_success(self):
        old = {'AssociationVersion': '1', 'Status': 'Success', 'CreatedTime': '2026-12-13T00:00:00Z', 'ExecutionId': 'execution-1'}
        current = {**old, 'AssociationVersion': '2', 'CreatedTime': '2026-12-13T00:01:00Z'}
        with patch.object(bootstrap, 'aws', side_effect=[
            {'AssociationDescription': {'AssociationVersion': '2'}}, {'AssociationExecutions': [old]},
            {'AssociationDescription': {'AssociationVersion': '2'}}, {'AssociationExecutions': [old, current]},
            {'AutoScalingGroups': [{'Instances': [{'InstanceId': 'i-app'}]}]},
            {'AssociationExecutionTargets': [{'ResourceId': 'i-app', 'Status': 'Success'}]},
        ]), patch.object(bootstrap.time, 'sleep') as sleep:
            bootstrap.verify('association-1', 'app-group')
        sleep.assert_called_once_with(5)

    def test_waits_for_replacement_even_when_overall_execution_is_successful(self):
        execution = {'AssociationVersion': '2', 'Status': 'Success',
                     'CreatedTime': '2026-12-13T00:00:00Z', 'ExecutionId': 'execution-1'}
        responses = []
        for status in (None, 'Pending', 'Success'):
            targets = [{'ResourceId': 'i-old', 'Status': 'Success'}]
            if status:
                targets.append({'ResourceId': 'i-new', 'Status': status})
            responses.extend([
                {'AssociationDescription': {'AssociationVersion': '2'}},
                {'AssociationExecutions': [execution]},
                {'AutoScalingGroups': [{'Instances': [{'InstanceId': 'i-new'}]}]},
                {'AssociationExecutionTargets': targets},
            ])
        with patch.object(bootstrap, 'aws', side_effect=responses), patch.object(bootstrap.time, 'sleep') as sleep:
            bootstrap.verify('association-1', 'app-group')
        self.assertEqual(sleep.call_count, 2)

    def test_fails_when_the_current_execution_failed(self):
        with patch.object(bootstrap, 'aws', side_effect=[
            {'AssociationDescription': {'AssociationVersion': '1'}},
            {'AssociationExecutions': [{'AssociationVersion': '1', 'Status': 'Failed',
                                       'CreatedTime': '2026-12-13T00:00:00Z', 'ExecutionId': 'execution-1'}]},
            {'AutoScalingGroups': [{'Instances': [{'InstanceId': 'i-app'}]}]},
            {'AssociationExecutionTargets': [{'ResourceId': 'i-app', 'Status': 'Failed',
                                              'OutputSource': {'OutputSourceId': 'command-1'}}]},
            {'StandardErrorContent': 'Bootstrap failed'},
        ]):
            with self.assertRaisesRegex(RuntimeError, 'bootstrap association failed'):
                bootstrap.verify('association-1', 'app-group')
