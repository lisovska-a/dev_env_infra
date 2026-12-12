"""Small AWS CLI wrapper for noninteractive SSM jobs."""
import json
import os
import subprocess
import time


def aws(*args):
    result = subprocess.run(['aws', '--region', os.environ['AWS_REGION'], *args, '--output', 'json'],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def run_command(instance, document_name, parameters):
    document = aws('ssm', 'describe-document', '--name', document_name,
                   '--document-version', '$DEFAULT')['Document']
    version = document['DocumentVersion']
    response = aws('ssm', 'send-command', '--instance-ids', instance,
                   '--document-name', document_name, '--document-version', version,
                   '--timeout-seconds', '120', '--parameters', json.dumps(parameters))
    command_id = response['Command']['CommandId']
    print(f'SSM command: {command_id}; document: {document_name} version {version}', flush=True)
    deadline = time.monotonic() + 1080
    while time.monotonic() < deadline:
        try:
            result = aws('ssm', 'get-command-invocation', '--command-id', command_id,
                         '--instance-id', instance)
        except RuntimeError as error:
            if 'InvocationDoesNotExist' not in str(error):
                raise
            time.sleep(5)
            continue
        if result['Status'] not in ('Pending', 'InProgress', 'Delayed', 'Cancelling'):
            print(result.get('StandardOutputContent', ''))
            print(result.get('StandardErrorContent', ''))
            if result['Status'] != 'Success' or result['ResponseCode'] != 0:
                raise RuntimeError(f"SSM command failed: {result['Status']}")
            return command_id
        time.sleep(5)
    raise TimeoutError(f'SSM command {command_id} may still be running; inspect before retrying')
