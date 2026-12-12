#!/usr/bin/env python3
"""Render IAM JSON templates with explicit environment values into ignored .build/."""
import argparse
import json
import os
from pathlib import Path
from string import Template


def render(value):
    if isinstance(value, str):
        return Template(value).substitute(os.environ)
    if isinstance(value, list):
        return [render(item) for item in value]
    if isinstance(value, dict):
        return {key: render(item) for key, item in value.items()}
    return value


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=root / '.build/policies')
    args = parser.parse_args()
    for folder in ('scripts/policies', 'docs/manual-oidc', 'docs/ecr-bootstrap'):
        for source in (root / folder).glob('*.json'):
            target = args.output / source.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(render(json.loads(source.read_text())), indent=2) + '\n')
    print(f'Rendered IAM policies in {args.output}; source JSON files are templates.')


if __name__ == '__main__':
    main()
