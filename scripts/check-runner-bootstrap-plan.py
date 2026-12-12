#!/usr/bin/env python3
"""Reject bootstrap plans that delete resources or change application infrastructure."""
import json
import sys


ALLOWED_MODULES = ('module.network.', 'module.storage.', 'module.github_runner[0].')


def check(plan):
    for resource in plan.get('resource_changes', []):
        actions = resource['change']['actions']
        if actions in (['no-op'], ['read']):
            continue
        address = resource['address']
        if resource['mode'] != 'managed' or not address.startswith(ALLOWED_MODULES):
            raise ValueError(f'Bootstrap cannot change {address}; use the full Terraform workflow')
        if any(action not in ('create', 'update') for action in actions):
            raise ValueError(f'Bootstrap cannot delete or replace {address}; review it separately')


if __name__ == '__main__':
    try:
        check(json.load(sys.stdin))
    except (ValueError, KeyError) as error:
        sys.exit(str(error))
    print('Bootstrap plan contains only runner/network/storage creates or updates.')
