#!/usr/bin/env python3
"""Record verified app releases in GitHub Deployments for the README badges."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request

ENVIRONMENT = 'daylight-dev-status'


def github(method, path, data=None):
    token = os.environ['GH_TOKEN']
    request = urllib.request.Request(
        'https://api.github.com' + path,
        data=json.dumps(data).encode() if data is not None else None,
        method=method,
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2026-03-10', 'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'GitHub release-status request failed: HTTP {error.code}') from None


def image_commit(metadata, repository, client):
    commit = metadata.get('commit', '')
    if not commit:
        # Older releases/rollback metadata identify the digest, not the source SHA.
        # Resolve its immutable commit tag rather than using the rollback workflow SHA.
        command = ['aws', '--region', os.environ['AWS_REGION'], 'ecr', 'describe-images',
                   '--repository-name', os.environ['ECR_REPOSITORY_NAME'],
                   '--image-ids', 'imageDigest=' + metadata['digest'], '--output', 'json']
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError('Cannot resolve the release commit from ECR')
        images = json.loads(result.stdout)['imageDetails']
        if len(images) != 1 or images[0].get('imageDigest') != metadata['digest']:
            raise ValueError('ECR did not return the requested image digest')
        tags = {tag for image in images for tag in image.get('imageTags', [])
                if re.fullmatch(r'[a-f0-9]{12}', tag)}
        if len(tags) != 1:
            raise ValueError('Expected exactly one immutable source commit tag')
        commit = tags.pop()
    if not re.fullmatch(r'[a-f0-9]{12}|[a-f0-9]{40}', commit):
        raise ValueError('Invalid source commit')
    if len(commit) == 12:
        commit = client('GET', f'/repos/{repository}/commits/{commit}')['sha']
    if not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('GitHub did not resolve a full source commit')
    return commit


def publish(operation, metadata, repository, workflow_commit, run_url, client=github):
    if operation not in {'deploy', 'rollback', 'destroy'}:
        raise ValueError('Use deploy, rollback or destroy')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('Invalid repository')
    if not re.fullmatch(r'[a-f0-9]{40}', workflow_commit):
        raise ValueError('Invalid workflow commit')
    if not re.fullmatch(r'https://github\.com/' + re.escape(repository) + r'/actions/runs/[0-9]+', run_url):
        raise ValueError('Invalid workflow run URL')
    payload = {'operation': operation, 'run_url': run_url}
    if operation == 'destroy':
        source = workflow_commit
        payload.update(version='not deployed', commit='none', commit_short='none', digest='none')
    else:
        if not re.fullmatch(r'v1\.[0-9]+', metadata.get('version', '')):
            raise ValueError('Invalid release version')
        if not re.fullmatch(r'sha256:[a-f0-9]{64}', metadata.get('digest', '')):
            raise ValueError('Invalid image digest')
        source = image_commit(metadata, repository, client)
        payload.update(version=metadata['version'], commit=source, commit_short=source[:12],
                       digest=metadata['digest'])
    payload['workflow_commit'] = workflow_commit
    # This separate environment is a public status ledger, never a job execution
    # or approval environment. No AWS secrets, account IDs or registry URLs go here.
    records = client('GET', f'/repos/{repository}/deployments?environment={ENVIRONMENT}&per_page=1')
    if records and records[0].get('payload') == payload:
        deployment_id = records[0]['id']
    else:
        deployment_id = client('POST', f'/repos/{repository}/deployments', {
            'ref': source, 'environment': ENVIRONMENT, 'task': 'daylight:' + operation,
            'auto_merge': False, 'required_contexts': [], 'production_environment': False,
            'description': f"{operation}: {payload['version']}", 'payload': payload,
        })['id']
    client('POST', f'/repos/{repository}/deployments/{deployment_id}/statuses', {
        'state': 'success', 'description': f"Verified {operation}: {payload['version']}",
        'log_url': run_url, 'auto_inactive': True,
    })
    print(f"README release status recorded: {payload['version']} ({operation})")
    return payload


def main():
    if os.environ.get('GITHUB_REF') != 'refs/heads/main':
        raise ValueError('Release status is published only from main')
    operation = sys.argv[1] if len(sys.argv) > 1 else ''
    if operation == 'destroy' and len(sys.argv) == 2:
        metadata = {}
    elif operation in {'deploy', 'rollback'} and len(sys.argv) == 3:
        metadata = json.loads(Path(sys.argv[2]).read_text())
    else:
        raise ValueError('Usage: publish-release-status.py deploy|rollback METADATA_JSON, or destroy')
    repository = os.environ['GITHUB_REPOSITORY']
    publish(operation, metadata, repository, os.environ['GITHUB_SHA'],
            f"https://github.com/{repository}/actions/runs/{os.environ['GITHUB_RUN_ID']}")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, KeyError, OSError) as error:
        raise SystemExit(str(error)) from None
