"""Release badges follow verified images, including rollback, without Git writes."""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('release_status', Path(__file__).parents[1] / 'publish-release-status.py')
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)

REPOSITORY = 'example/planner'
WORKFLOW_SHA = 'a' * 40
IMAGE_SHA = 'b' * 40
DIGEST = 'sha256:' + 'c' * 64
RUN_URL = 'https://github.com/example/planner/actions/runs/123'


class ReleaseStatusTest(unittest.TestCase):
    def setUp(self):
        self.records = []
        self.calls = []

    def api(self, method, path, data=None):
        self.calls.append((method, path, data))
        if method == 'GET' and '/commits/' in path:
            return {'sha': IMAGE_SHA}
        if method == 'GET':
            return self.records[:1]
        if path.endswith('/deployments'):
            item = {'id': len(self.records) + 1, **data}
            self.records.insert(0, item)
            return item
        return {}

    def test_deploy_records_only_public_metadata_and_retry_reuses_the_record(self):
        metadata = {'version': 'v1.5', 'commit': IMAGE_SHA, 'digest': DIGEST,
                    'image_uri': 'private-account.dkr.ecr.example/repo@' + DIGEST}
        with patch.object(status.subprocess, 'run') as aws:
            for _ in range(2):
                status.publish('deploy', metadata, REPOSITORY, WORKFLOW_SHA, RUN_URL, self.api)
            aws.assert_not_called()
        self.assertEqual(len(self.records), 1)
        record = self.records[0]
        self.assertEqual(record['ref'], IMAGE_SHA)
        self.assertFalse(record['auto_merge'])
        self.assertEqual(record['payload']['commit_short'], IMAGE_SHA[:12])
        self.assertNotIn('image_uri', record['payload'])
        self.assertNotIn('private-account', json.dumps(record))
        self.assertEqual(self.calls[-1][2]['state'], 'success')

    def test_rollback_uses_the_restored_images_commit_not_the_workflow_commit(self):
        metadata = {'version': 'v1.2', 'digest': DIGEST}
        response = {'imageDetails': [{'imageDigest': DIGEST,
                                     'imageTags': ['v1.2', 'deployed-v1.2', IMAGE_SHA[:12]]}]}
        with patch.dict(os.environ, AWS_REGION='us-east-1', ECR_REPOSITORY_NAME='example'), \
                patch.object(status.subprocess, 'run', return_value=SimpleNamespace(
                    returncode=0, stdout=json.dumps(response))):
            status.publish('rollback', metadata, REPOSITORY, WORKFLOW_SHA, RUN_URL, self.api)
        self.assertEqual(self.records[0]['payload']['version'], 'v1.2')
        self.assertEqual(self.records[0]['ref'], IMAGE_SHA)
        self.assertNotEqual(self.records[0]['ref'], WORKFLOW_SHA)

    def test_teardown_clears_the_version_and_does_not_claim_the_app_is_running(self):
        with patch.object(status.subprocess, 'run') as aws:
            payload = status.publish('destroy', {}, REPOSITORY, WORKFLOW_SHA, RUN_URL, self.api)
            aws.assert_not_called()
        self.assertEqual(payload['version'], 'not deployed')
        self.assertEqual(payload['commit'], 'none')
        self.assertEqual(payload['operation'], 'destroy')

    def test_invalid_metadata_cannot_publish_a_deployment(self):
        for changes in ({'version': 'latest'}, {'digest': 'wrong'}, {'commit': 'not-a-commit'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                status.publish('deploy', {'version': 'v1.1', 'digest': DIGEST,
                                         'commit': IMAGE_SHA, **changes},
                               REPOSITORY, WORKFLOW_SHA, RUN_URL, self.api)
        self.assertEqual(self.calls, [])

    def test_non_main_cannot_publish_status(self):
        with patch.dict(os.environ, GITHUB_REF='refs/heads/feature/example'), \
                self.assertRaisesRegex(ValueError, 'only from main'):
            status.main()


if __name__ == '__main__':
    unittest.main()
