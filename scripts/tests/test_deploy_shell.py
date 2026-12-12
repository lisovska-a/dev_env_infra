"""Exercise the real Bash deployment flow with fake host commands."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

FAKE_HOST = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
state_path = pathlib.Path(os.environ['HOST_STATE'])
state = json.loads(state_path.read_text())
command = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
exit_code = 0
if command == 'aws':
    print('test-password')
elif command == 'cloud-init':
    exit_code = 1
elif command == 'curl':
    exit_code = 22 if os.environ.get('FAIL_HEALTH') else 0
elif command == 'docker':
    if args[:1] == ['--config']:
        args = args[2:]
    if args[:1] == ['login']:
        sys.stdin.read()  # Consume the piped password like the real Docker client.
    if args[:2] == ['image', 'inspect']:
        print(json.dumps([{'Id': 'sha256:new'}]))
    elif args[:2] == ['container', 'inspect']:
        exit_code = 0 if args[-1] in state else 1
    elif args[0] == 'inspect':
        print(json.dumps([{'Image': state['app-dev']['image']}]))
    elif args[0] == 'stop':
        state[args[1]]['running'] = False
    elif args[0] == 'rename':
        state[args[2]] = state.pop(args[1])
    elif args[0] == 'start':
        state[args[1]]['running'] = True
    elif args[0] == 'rm':
        state.pop(args[-1], None)
    elif args[0] == 'run':
        if os.environ.get('FAIL_START'):
            exit_code = 125
        else:
            state['app-dev'] = {'image': 'sha256:new', 'running': True}
state_path.write_text(json.dumps(state))
sys.exit(exit_code)
'''


class DeployShellTest(unittest.TestCase):
    def test_success_and_rollback(self):
        for failure in ('', 'FAIL_HEALTH', 'FAIL_START'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                state = root / 'state.json'
                old = {'app-dev': {'image': 'sha256:old', 'running': True}}
                state.write_text(json.dumps(old))
                for name in ('docker', 'aws', 'curl', 'cloud-init', 'flock', 'systemctl'):
                    executable = root / name
                    executable.write_text(FAKE_HOST)
                    executable.chmod(0o755)
                script = Path(__file__).parents[1].joinpath('deploy-app.sh').read_text()
                # The only host path redirected is the lock; Docker/cloud-init are fakes.
                script = script.replace('/var/lock/app-dev-deploy.lock', str(root / 'deploy.lock'))
                script = script.replace('/etc/app-dev/runtime.env', str(root / 'runtime.env'))
                (root / 'runtime.env').write_text('APP_ENV=production\nDB_HOST=database.example\n')
                env = {**os.environ, 'PATH': f"{root}:{os.environ['PATH']}", 'HOST_STATE': str(state), 'APP_REPOSITORY_URL': '123456789012.dkr.ecr.us-east-1.amazonaws.com/app-image-dev'}
                if failure:
                    env[failure] = '1'
                result = subprocess.run(['bash', '-s', '--',
                    '123456789012.dkr.ecr.us-east-1.amazonaws.com/app-image-dev@sha256:' + 'a' * 64,
                    'us-east-1'], input=script, text=True, capture_output=True, env=env)
                actual = json.loads(state.read_text())
                if failure:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(actual, old, result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(actual, {'app-dev': {'image': 'sha256:new', 'running': True}})
