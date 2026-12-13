#!/usr/bin/env python3
"""Mark healthy releases and manually roll back to one, without rebuilding."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from ssm_command import aws
from app_url import app_url

def image_for(tag):
    images = aws('ecr', 'batch-get-image', '--repository-name', os.environ['ECR_REPOSITORY_NAME'],
                 '--image-ids', f'imageTag={tag}').get('images', [])
    if len(images) != 1:
        if tag.startswith('deployed-'):
            raise ValueError(
                f'{tag.removeprefix("deployed-")} is not marked as known-good. '
                'Rollback requires a deployed-v1.N ECR tag created after the '
                'app deployment, migration, and health checks succeed. '
                'Wait for the app workflow to finish and select a marked version; '
                'older releases are not marked automatically. No deployment was changed.'
            )
        raise ValueError(f'Release tag not found: {tag}')
    return images[0]


def tag_image(image, tag):
    with tempfile.TemporaryDirectory() as folder:
        manifest = Path(folder) / 'manifest.json'
        manifest.write_text(image['imageManifest'])
        aws('ecr', 'put-image', '--repository-name', os.environ['ECR_REPOSITORY_NAME'], '--image-tag', tag,
            '--image-manifest', f'file://{manifest}')


def health(path='/health'):
    url = app_url() + path
    subprocess.run(['curl', '--fail', '--show-error', '--retry', '12', '--retry-all-errors',
                    '--retry-delay', '5', '--max-time', '10', url], check=True)


def mark_good(metadata):
    version = metadata['version']
    image = image_for(version)
    if image['imageId']['imageDigest'] != metadata['digest']:
        raise ValueError('Release version and deployed digest differ')
    result = aws('ecr', 'batch-get-image', '--repository-name', os.environ['ECR_REPOSITORY_NAME'],
                 '--image-ids', f'imageTag=deployed-{version}')
    existing = result.get('images', [])
    if existing:
        if existing[0]['imageId']['imageDigest'] != metadata['digest']:
            raise ValueError('Known-good release tag collision')
        return
    tag_image(image, f'deployed-{version}')


def rollback(version):
    image = image_for(f'deployed-{version}')
    digest = image['imageId']['imageDigest']
    if image_for(version)['imageId']['imageDigest'] != digest:
        raise ValueError('Version does not match known-good marker')
    repository = aws('ecr', 'describe-repositories', '--repository-names', os.environ['ECR_REPOSITORY_NAME'])['repositories'][0]
    metadata = {'version': version, 'digest': digest,
                'image_uri': f"{repository['repositoryUri']}@{digest}"}
    with tempfile.TemporaryDirectory() as folder:
        release = Path(folder) / 'promotion.json'
        release.write_text(json.dumps(metadata))
        subprocess.run([sys.executable, str(Path(__file__).with_name('deploy-app.py')),
                        str(release), os.environ['APP_ASG_NAME']], check=True)
        health()
        latest = image_for('latest')
        if latest['imageId']['imageDigest'] != digest:
            tag_image(image, 'latest')
    print(f'Rolled back running container and latest to {version} ({digest})')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write(f'\nRollback completed: `{version}` / `{digest}`\n')
    return metadata


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ('mark-good', 'rollback'):
        raise ValueError('Usage: release-image.py mark-good PROMOTION_JSON | rollback v1.N')
    if sys.argv[1] == 'mark-good':
        metadata = json.loads(Path(sys.argv[2]).read_text())
        if not re.fullmatch(r'v1\.\d+', metadata['version']):
            raise ValueError('Invalid release version')
        health('/ready')
        mark_good(metadata)
    else:
        if not re.fullmatch(r'v1\.\d+', sys.argv[2]):
            raise ValueError('Rollback requires an explicit version such as v1.1')
        metadata = rollback(sys.argv[2])
        if os.environ.get('RELEASE_METADATA_FILE'):
            Path(os.environ['RELEASE_METADATA_FILE']).write_text(json.dumps(metadata) + '\n')


if __name__ == '__main__':
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
