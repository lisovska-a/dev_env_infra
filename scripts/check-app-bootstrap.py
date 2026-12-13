#!/usr/bin/env python3
"""Require a successful execution of the current backend bootstrap association."""
import sys
import time

from ssm_command import aws


def verify(association):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        version = aws('ssm', 'describe-association', '--association-id', association)[
            'AssociationDescription']['AssociationVersion']
        executions = aws('ssm', 'describe-association-executions', '--association-id', association)[
            'AssociationExecutions']
        current = [run for run in executions if run['AssociationVersion'] == version]
        if current:
            latest = max(current, key=lambda run: run['CreatedTime'])
            if latest['Status'] == 'Success':
                print(f"Bootstrap association {association} version {version} succeeded.")
                return
            if latest['Status'] not in ('Pending', 'InProgress'):
                targets = aws('ssm', 'describe-association-execution-targets',
                              '--association-id', association, '--execution-id', latest['ExecutionId'])
                for target in targets['AssociationExecutionTargets']:
                    command = target.get('OutputSource', {}).get('OutputSourceId')
                    if command:
                        result = aws('ssm', 'get-command-invocation', '--command-id', command,
                                     '--instance-id', target['ResourceId'])
                        print(result.get('StandardOutputContent', '')[-3000:])
                        print(result.get('StandardErrorContent', '')[-2000:], file=sys.stderr)
                raise RuntimeError(f"Backend bootstrap association failed: {latest['Status']}")
        time.sleep(5)
    raise TimeoutError('The current backend bootstrap association did not report success')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: check-app-bootstrap.py ASSOCIATION_ID')
    verify(sys.argv[1])
