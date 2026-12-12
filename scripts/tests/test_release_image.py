import os
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location('release', Path(__file__).parents[1] / 'release-image.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class RollbackTest(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, {'ECR_REPOSITORY_NAME': 'test-images-dev', 'APP_ASG_NAME': 'test-app-dev', 'ALB_NAME': 'test-alb-dev'})
        config.start()
        self.addCleanup(config.stop)

    def test_missing_marker_explains_release_eligibility(self):
        with patch.object(release, 'aws', return_value={'images': []}):
            with self.assertRaisesRegex(ValueError, 'migration, and health checks succeed'):
                release.image_for('deployed-v1.1')

    def test_latest_moves_only_after_deploy_and_health(self):
        target = {'imageId': {'imageDigest': 'sha256:good'}, 'imageManifest': '{}'}
        current = {'imageId': {'imageDigest': 'sha256:current'}, 'imageManifest': '{}'}
        for healthy in (True, False):
            with self.subTest(healthy=healthy), \
                    patch.object(release, 'image_for', side_effect=[target, target, current]), \
                    patch.object(release, 'aws', return_value={'repositories': [{'repositoryUri': 'repo'}]}), \
                    patch.object(release.subprocess, 'run') as deploy, \
                    patch.object(release, 'health', side_effect=None if healthy else RuntimeError('unhealthy')), \
                    patch.object(release, 'tag_image') as tag:
                if healthy:
                    release.rollback('v1.2')
                    tag.assert_called_once_with(target, 'latest')
                else:
                    with self.assertRaisesRegex(RuntimeError, 'unhealthy'):
                        release.rollback('v1.2')
                    tag.assert_not_called()
                deploy.assert_called_once()

    def test_unmarked_release_is_rejected_before_deploy(self):
        with patch.object(release, 'image_for', side_effect=ValueError('not found')), \
                patch.object(release.subprocess, 'run') as deploy:
            with self.assertRaises(ValueError):
                release.rollback('v1.2')
            deploy.assert_not_called()
