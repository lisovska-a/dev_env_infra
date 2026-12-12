#!/usr/bin/env python3
"""Inspect one known remote state without printing or persisting its contents."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

def managed_instances(state):
    if state.get('version') != 4 or not isinstance(state.get('resources'), list):
        raise ValueError('Unexpected state format; refusing to assume the environment is empty')
    managed = [r for r in state['resources'] if r.get('mode') == 'managed']
    count = sum(len(resource.get('instances', [])) for resource in managed)
    legacy_ecr = any(r.get('module') == 'module.ecr' and r.get('type') == 'aws_ecr_repository'
                     and r.get('instances') for r in managed)
    return count, legacy_ecr


def inspect(key):
    allowed = (os.environ['TF_STATE_KEY'], os.environ['TF_ECR_STATE_KEY'])
    if key not in allowed or allowed[0] == allowed[1]:
        raise ValueError('Expected one of two distinct configured Terraform state keys')
    with tempfile.TemporaryDirectory() as folder:
        # A private directory prevents other local users from accessing the state.
        path = Path(folder) / 'state.json'
        result = subprocess.run([
            'aws', '--region', os.environ['AWS_REGION'], 's3api', 'get-object',
            '--bucket', os.environ['TF_STATE_BUCKET'],
            '--expected-bucket-owner', os.environ['AWS_ACCOUNT_ID'], '--key', key, str(path)
        ], capture_output=True, text=True)
        if result.returncode:
            if '(NoSuchKey)' in result.stderr:
                return 0, False
            raise RuntimeError(result.stderr.strip())
        return managed_instances(json.loads(path.read_text()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('key', choices=(os.environ['TF_STATE_KEY'], os.environ['TF_ECR_STATE_KEY']))
    args = parser.parse_args()
    count, legacy = inspect(args.key)
    print(f'managed_count={count}')
    print(f'has_resources={str(count > 0).lower()}')
    print(f'legacy_ecr={str(legacy).lower()}')
