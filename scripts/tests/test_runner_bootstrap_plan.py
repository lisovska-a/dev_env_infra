"""Bootstrap must not silently grow into a full apply or delete existing resources."""
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location(
    'bootstrap_plan', Path(__file__).resolve().parents[1] / 'check-runner-bootstrap-plan.py')
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


def change(address, actions):
    return {'address': address, 'mode': 'managed', 'change': {'actions': actions}}


class RunnerBootstrapPlanTest(unittest.TestCase):
    def test_allows_dependencies_and_repeat_runs(self):
        bootstrap.check({'resource_changes': [
            change('module.network.aws_vpc.vpc_dev', ['create']),
            change('module.storage.aws_s3_bucket.storage["artifacts"]', ['create']),
            change('module.github_runner[0].aws_launch_template.runner', ['update']),
            change('module.db.aws_db_instance.postgres', ['no-op']),
        ]})
        bootstrap.check({})

    def test_rejects_application_changes_and_destructive_changes(self):
        for address, actions in (
            ('module.db.aws_db_instance.postgres', ['create']),
            ('module.ec2.aws_autoscaling_group.app', ['update']),
            ('module.github_runner[0].aws_launch_template.runner', ['delete', 'create']),
            ('module.network.aws_vpc.vpc_dev', ['delete']),
        ):
            with self.subTest(address=address, actions=actions), self.assertRaises(ValueError):
                bootstrap.check({'resource_changes': [change(address, actions)]})
