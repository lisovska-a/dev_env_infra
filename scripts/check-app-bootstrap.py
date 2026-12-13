#!/usr/bin/env python3
"""Require a successful execution of the current backend bootstrap association."""
import sys
import time

from ssm_command import aws


def verify(association, group):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        version = aws('ssm', 'describe-association', '--association-id', association)[
            'AssociationDescription']['AssociationVersion']
        executions = aws('ssm', 'describe-association-executions', '--association-id', association)[
            'AssociationExecutions']
        current = [run for run in executions if run['AssociationVersion'] == version]
        if current:
            latest = max(current, key=lambda run: run['CreatedTime'])
            groups = aws('autoscaling', 'describe-auto-scaling-groups',
                         '--auto-scaling-group-names', group)['AutoScalingGroups']
            instances = {instance['InstanceId'] for item in groups for instance in item['Instances']}
            targets = aws('ssm', 'describe-association-execution-targets',
                          '--association-id', association, '--execution-id', latest['ExecutionId'])
            active = {target['ResourceId']: target for target in targets['AssociationExecutionTargets']
                      if target['ResourceId'] in instances}
            # An association can retain overall Success while a replacement is Pending.
            # Old, terminated instances must never satisfy the check for the current ASG.
            if instances and set(active) == instances and all(
                    target['Status'] == 'Success' for target in active.values()):
                print(f"Bootstrap association {association} version {version} succeeded for {', '.join(sorted(instances))}.")
                return
            for target in active.values():
                if target['Status'] not in ('Pending', 'InProgress', 'Success'):
                    command = target.get('OutputSource', {}).get('OutputSourceId')
                    if command:
                        result = aws('ssm', 'get-command-invocation', '--command-id', command,
                                     '--instance-id', target['ResourceId'])
                        print(result.get('StandardOutputContent', '')[-3000:])
                        print(result.get('StandardErrorContent', '')[-2000:], file=sys.stderr)
                    raise RuntimeError(f"Backend bootstrap association failed for {target['ResourceId']}: {target['Status']}")
        time.sleep(5)
    raise TimeoutError('The current backend instances did not report bootstrap success')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('Usage: check-app-bootstrap.py ASSOCIATION_ID ASG_NAME')
    verify(sys.argv[1], sys.argv[2])
