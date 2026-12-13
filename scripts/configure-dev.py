#!/usr/bin/env python3
"""Load non-secret deployment settings from GitHub dev variables or a local JSON file."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex


TF_FIELDS = {
    'AWS_ACCOUNT_ID': 'aws_account_id', 'AWS_REGION': 'aws_region',
    'PROJECT_NAME': 'project_name', 'ECR_REPOSITORY_NAME': 'repository_name',
    'APP_ASG_NAME': 'app_asg_name', 'APP_INSTANCE_ROLE_NAME': 'app_instance_role_name',
    'APP_TARGET_GROUP_NAME': 'app_target_group_name', 'ALB_NAME': 'alb_name',
    'DB_IDENTIFIER': 'db_identifier', 'DB_NAME': 'db_name', 'DB_USERNAME': 'db_username',
    'WORKER_ASG_NAME': 'runner_asg_name', 'SSM_RUNNER_TOKEN_PARAMETER': 'github_token_parameter_name',
    'SSM_DEPLOY_DOCUMENT': 'ssm_deploy_document', 'SSM_MIGRATE_DOCUMENT': 'ssm_migrate_document',
    'SSM_BOOTSTRAP_DOCUMENT': 'ssm_bootstrap_document',
    'ARTIFACTS_BUCKET_NAME': 'artifacts_bucket_name', 'ACCESS_LOGS_BUCKET_NAME': 'access_logs_bucket_name',
}
REQUIRED = (*TF_FIELDS, 'TF_STATE_BUCKET', 'TF_STATE_KEY', 'TF_ECR_STATE_KEY',
            'TF_PLAN_ROLE_ARN', 'TF_APPLY_ROLE_ARN', 'ECR_BOOTSTRAP_ROLE_ARN', 'TF_SETTINGS_JSON')
TUNING = {
    'db_engine_version': str, 'db_instance_class': str, 'db_multi_az': bool,
    'db_allocated_storage': int, 'db_backup_retention_days': int,
    'db_skip_final_snapshot': bool, 'db_final_snapshot_identifier': (str, type(None)),
    'ami_id': (str, type(None)), 'availability_zones': list,
    'enable_interface_endpoints': bool, 'enable_github_runner': bool,
}


def configuration(values, repository):
    missing = [key for key in REQUIRED if not str(values.get(key, '')).strip()]
    if missing:
        raise ValueError('Missing dev variables: ' + ', '.join(missing))
    result = {key: str(values[key]) for key in REQUIRED}
    # Values are written to GITHUB_ENV: never allow newline command injection.
    if any('\n' in value or '\r' in value or '\0' in value for value in result.values()):
        raise ValueError('Dev variable values must be single-line strings; compact TF_SETTINGS_JSON')
    if not re.fullmatch(r'\d{12}', result['AWS_ACCOUNT_ID']):
        raise ValueError('AWS_ACCOUNT_ID must contain 12 digits')
    if not re.fullmatch(r'[a-z]{2}(?:-[a-z]+)+-\d', result['AWS_REGION']):
        raise ValueError('Invalid AWS_REGION')
    for key in ('TF_PLAN_ROLE_ARN', 'TF_APPLY_ROLE_ARN', 'ECR_BOOTSTRAP_ROLE_ARN'):
        if not re.fullmatch(r'arn:aws:iam::' + result['AWS_ACCOUNT_ID'] + r':role/[\w+=,.@/-]+', result[key]):
            raise ValueError(f'{key} must be an IAM role in AWS_ACCOUNT_ID')
    for key in ('TF_STATE_BUCKET', 'ARTIFACTS_BUCKET_NAME', 'ACCESS_LOGS_BUCKET_NAME'):
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', result[key]):
            raise ValueError(f'Invalid bucket name in {key}')
    if len({result[k] for k in ('TF_STATE_BUCKET', 'ARTIFACTS_BUCKET_NAME', 'ACCESS_LOGS_BUCKET_NAME')}) != 3:
        raise ValueError('State, artifact and log buckets must be separate')
    for key in ('TF_STATE_KEY', 'TF_ECR_STATE_KEY'):
        value = result[key]
        if not re.fullmatch(r'[A-Za-z0-9_./-]+\.tfstate', value) or value.startswith('/') or '..' in value.split('/'):
            raise ValueError(f'Invalid state key in {key}')
    if result['TF_STATE_KEY'] == result['TF_ECR_STATE_KEY']:
        raise ValueError('Workload and ECR state keys must be different')
    for key in TF_FIELDS.keys() - {'AWS_ACCOUNT_ID', 'AWS_REGION', 'SSM_RUNNER_TOKEN_PARAMETER'}:
        if not re.fullmatch(r'[A-Za-z0-9_./-]+', result[key]):
            raise ValueError(f'Invalid deployment identifier in {key}')
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+', result['SSM_RUNNER_TOKEN_PARAMETER']):
        raise ValueError('SSM_RUNNER_TOKEN_PARAMETER must be an absolute SSM path')
    if not repository or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('Set REPOSITORY locally; GitHub supplies GITHUB_REPOSITORY in CI')
    settings = json.loads(result.pop('TF_SETTINGS_JSON'))
    if not isinstance(settings, dict) or set(settings) - TUNING.keys():
        raise ValueError('TF_SETTINGS_JSON must contain only the documented Terraform tuning fields')
    for key, value in settings.items():
        if not isinstance(value, TUNING[key]) or (isinstance(value, bool) and TUNING[key] is int):
            raise ValueError(f'Invalid type for Terraform setting {key}')
    result.update({'AWS_DEFAULT_REGION': result['AWS_REGION'], 'REPOSITORY': repository})
    result.update({'TF_VAR_' + target: result[source] for source, target in TF_FIELDS.items()})
    result['TF_VAR_github_repository'] = repository
    result.update({'TF_VAR_' + key: json.dumps(value) if not isinstance(value, str) else value
                   for key, value in settings.items() if value is not None})
    # Used by one-time local IAM/bootstrap tools, never as workflow credentials.
    for key in ('TF_LOCAL_ROLE_NAME', 'BOOTSTRAP_PRINCIPAL_ARN', 'OIDC_SUBJECT_PREFIX'):
        if values.get(key):
            value = str(values[key])
            if any(c in value for c in '\n\r\0'):
                raise ValueError(f'Invalid characters in {key}')
            result[key] = value
    if any(any(c in value for c in '\n\r\0') for value in result.values()):
        raise ValueError('Expanded configuration values must be single-line strings')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', type=Path, help='Ignored local .config/dev.json')
    parser.add_argument('--shell', action='store_true', help='Print safely quoted exports for local use')
    args = parser.parse_args()
    values = json.loads(args.file.read_text() if args.file else os.environ['DEV_CONFIG_JSON'])
    result = configuration(values, os.getenv('GITHUB_REPOSITORY') or values.get('REPOSITORY'))
    if args.shell:
        for name, value in result.items():
            print(f'export {name}={shlex.quote(value)}')
    else:
        with open(os.environ['GITHUB_ENV'], 'a') as output:
            for name, value in result.items():
                output.write(f'{name}={value}\n')
        if os.getenv('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                public = {key: values[key] for key in REQUIRED}
                output.write('configuration=' + json.dumps(public, separators=(',', ':')) + '\n')
        print('Dev configuration validated; exported deployment settings and Terraform inputs.')


if __name__ == '__main__':
    main()
