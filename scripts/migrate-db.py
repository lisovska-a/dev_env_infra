#!/usr/bin/env python3
"""Run repository SQL on the deployed backend, using its instance credentials."""
import base64
import json
import os
from pathlib import Path
import sys
from ssm_command import run_command


def main():
    if len(sys.argv) != 2:
        raise ValueError('Usage: migrate-db.py DEPLOYMENT_JSON')
    deployment = json.loads(Path(sys.argv[1]).read_text())
    instance = deployment['instance_id']
    migrations = {p.name: p.read_text() for p in sorted(Path('app/migrations').glob('*.sql'))}
    if not migrations:
        raise ValueError('No migration SQL found')
    encoded = base64.b64encode(json.dumps(migrations).encode()).decode()
    if len(encoded) > 32768:
        raise ValueError('Migration payload exceeds the document parameter limit; use a versioned artifact for larger migrations')
    run_command(instance, os.environ['SSM_MIGRATE_DOCUMENT'], {
        'ImageUri': [deployment['image_uri']], 'Migrations': [encoded]
    })


if __name__ == '__main__':
    main()
