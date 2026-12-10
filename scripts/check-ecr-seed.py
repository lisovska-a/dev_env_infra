#!/usr/bin/env python3
"""Emit a workflow output; distinguish missing latest from AWS lookup failures."""
import sys
from ssm_command import aws


def seed_required(result):
    failures = result.get('failures', [])
    if any(f.get('failureCode') != 'ImageNotFound' for f in failures):
        raise ValueError('ECR lookup failed; refusing to seed over an unknown release')
    if result.get('images'):
        return False
    if not failures:
        raise ValueError('ECR returned neither an image nor ImageNotFound')
    return True


if __name__ == '__main__':
    result = aws('ecr', 'batch-get-image', '--repository-name', sys.argv[1],
                 '--image-ids', 'imageTag=latest')
    print(f'required={str(seed_required(result)).lower()}')
