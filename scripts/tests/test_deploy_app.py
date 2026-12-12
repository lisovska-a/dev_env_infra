import os
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('deploy', Path(__file__).parents[1] / 'deploy-app.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class DeployTest(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, {'SSM_DEPLOY_DOCUMENT': 'app-deploy-dev'})
        config.start()
        self.addCleanup(config.stop)

    def test_waits_for_ssm_result_and_propagates_failure(self):
        for status, code in [('Success', 0), ('Failed', 1)]:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                promotion = Path(folder) / 'promotion.json'
                image = '123456789012.dkr.ecr.us-east-1.amazonaws.com/app-image-dev@sha256:' + 'a' * 64
                promotion.write_text(json.dumps({'image_uri': image}))
                replies = [
                    {'AutoScalingGroups': [{'DesiredCapacity': 1, 'Instances': [
                        {'InstanceId': 'i-app', 'LifecycleState': 'InService', 'HealthStatus': 'Healthy'}]}]},
                    {'InstanceRefreshes': []},
                    {'InstanceInformationList': [{'PingStatus': 'Online'}]},
                    {'Document': {'DocumentVersion': '3'}},
                    {'Command': {'CommandId': 'command-1'}},
                    RuntimeError('InvocationDoesNotExist'),
                    {'Status': status, 'ResponseCode': code},
                ]
                with patch.object(sys, 'argv', ['deploy-app.py', str(promotion), 'app-dev']), \
                        patch.object(deploy, 'aws', side_effect=replies) as aws, \
                        patch.object(deploy.time, 'sleep'):
                    if status == 'Failed':
                        with self.assertRaisesRegex(RuntimeError, 'SSM deployment failed'):
                            deploy.main()
                    else:
                        deploy.main()
                    sent = aws.call_args_list[4].args
                    self.assertIn('i-app', sent)
                    self.assertIn('app-deploy-dev', sent)
                    self.assertEqual(sent[sent.index('--document-version') + 1], '3')
                    self.assertEqual(json.loads(sent[sent.index('--parameters') + 1]), {'ImageUri': [image]})
                    metadata = json.loads(promotion.with_name('deployment.json').read_text())
                    self.assertEqual(metadata['document_version'], '3')
                    self.assertEqual(metadata['status'], status)
