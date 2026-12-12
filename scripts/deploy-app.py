#!/usr/bin/env python3
"""Deploy promotion.json's immutable image to the current app ASG through SSM."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def aws(*args):
    result = subprocess.run(['aws', *args, '--output', 'json'], text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def main():
    if len(sys.argv) != 3:
        raise ValueError('Usage: deploy-app.py PROMOTION_JSON ASG_NAME')
    image = json.loads(Path(sys.argv[1]).read_text())['image_uri']
    group_name = sys.argv[2]
    # Terraform may have started an asynchronous instance refresh. Wait for it.
    deadline = time.monotonic() + 1200
    while True:
        groups = aws('autoscaling', 'describe-auto-scaling-groups',
                     '--auto-scaling-group-names', group_name)['AutoScalingGroups']
        if len(groups) != 1:
            raise RuntimeError('Expected one app ASG')
        group = groups[0]
        instances = group['Instances']
        refreshes = aws('autoscaling', 'describe-instance-refreshes',
                        '--auto-scaling-group-name', group_name)['InstanceRefreshes']
        active = any(r['Status'] in ('Pending', 'InProgress', 'Baking', 'Cancelling',
                                     'RollbackInProgress') for r in refreshes)
        ready = [i['InstanceId'] for i in instances
                 if i['LifecycleState'] == 'InService' and i['HealthStatus'] == 'Healthy']
        if not active and len(ready) == group['DesiredCapacity'] == len(instances) == 1:
            online = aws('ssm', 'describe-instance-information', '--filters',
                         f'Key=InstanceIds,Values={ready[0]}')['InstanceInformationList']
            if online and online[0]['PingStatus'] == 'Online':
                break
        if time.monotonic() >= deadline:
            raise TimeoutError('App ASG/SSM did not become ready within 20 minutes')
        time.sleep(10)
    document_name = os.environ['SSM_DEPLOY_DOCUMENT']
    document = aws('ssm', 'describe-document', '--name', document_name,
                   '--document-version', '$DEFAULT')['Document']
    version = document['DocumentVersion']
    response = aws('ssm', 'send-command', '--instance-ids', ready[0],
                   '--document-name', document_name, '--document-version', version,
                   '--timeout-seconds', '120',
                   '--parameters', json.dumps({'ImageUri': [image]}),
                   '--comment', 'Deploy scanned app image by digest')
    command_id = response['Command']['CommandId']
    result_path = Path(sys.argv[1]).with_name('deployment.json')
    result = {'instance_id': ready[0], 'command_id': command_id,
              'image_uri': image, 'document_name': document_name,
              'document_version': version, 'status': 'Pending'}
    result_path.write_text(json.dumps(result, indent=2) + '\n')
    print(f'SSM command {command_id} on {ready[0]}', flush=True)
    deadline = time.monotonic() + 1080
    while time.monotonic() < deadline:
        try:
            invocation = aws('ssm', 'get-command-invocation', '--command-id', command_id,
                             '--instance-id', ready[0])
        except RuntimeError as error:
            if 'InvocationDoesNotExist' not in str(error):
                raise
            time.sleep(5)
            continue
        if invocation['Status'] not in ('Pending', 'InProgress', 'Delayed', 'Cancelling'):
            result.update(status=invocation['Status'], response_code=invocation['ResponseCode'])
            result_path.write_text(json.dumps(result, indent=2) + '\n')
            print(invocation.get('StandardOutputContent', ''))
            print(invocation.get('StandardErrorContent', ''), file=sys.stderr)
            if invocation['Status'] != 'Success' or invocation['ResponseCode'] != 0:
                raise RuntimeError(f"SSM deployment failed: {invocation['Status']}")
            if os.environ.get('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
                    summary.write(f'\n### SSM deployment\nInstance: `{ready[0]}`\n\n'
                                  f'Command: `{command_id}`\n\n'
                                  f'Document: `{document_name}` version `{version}`\n\nImage: `{image}`\n')
            return
        time.sleep(5)
    result['status'] = 'PollingTimedOut'
    result_path.write_text(json.dumps(result, indent=2) + '\n')
    raise TimeoutError(f'SSM deployment {command_id} timed out; inspect it before retrying')


if __name__ == '__main__':
    main()
