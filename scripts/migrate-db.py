#!/usr/bin/env python3
"""Run repository SQL on the deployed backend, using its instance credentials."""
import base64
import json
from pathlib import Path
import shlex
import sys
from ssm_command import aws, run_command


def main():
    if len(sys.argv) != 2:
        raise ValueError('Usage: migrate-db.py DEPLOYMENT_JSON')
    deployment = json.loads(Path(sys.argv[1]).read_text())
    instance = deployment['instance_id']
    db = aws('rds', 'describe-db-instances', '--db-instance-identifier', 'postgres-dev')['DBInstances'][0]
    migrations = {p.name: p.read_text() for p in sorted(Path('app/migrations').glob('*.sql'))}
    if not migrations:
        raise ValueError('No migration SQL found')
    config = {'host': db['Endpoint']['Address'], 'port': db['Endpoint']['Port'],
              'database': db.get('DBName', 'appdb'), 'secret_arn': db['MasterUserSecret']['SecretArn'],
              'migrations': migrations}
    encoded = base64.b64encode(json.dumps(config).encode()).decode()
    remote = Path(__file__).with_name('migrate-db-remote.py').read_text()
    command = '''set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-psycopg2 ca-certificates curl
curl --fail --silent --show-error --retry 5 \\
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \\
  --output /etc/ssl/certs/rds-global-bundle.pem
'''
    command += '[ "$(docker inspect --format {{.Config.Image}} app-dev)" = ' + shlex.quote(deployment['image_uri']) + ' ]\n'
    command += '/usr/bin/python3 - ' + shlex.quote(encoded) + " <<'MIGRATION_PYTHON'\n" + remote + '\nMIGRATION_PYTHON'
    run_command(instance, command)


if __name__ == '__main__':
    main()
