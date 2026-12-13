#!/usr/bin/env python3
"""Encrypt saved Terraform plans; publish ciphertext only in public artifacts."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def protect(operation, source, destination):
    if operation not in {'encrypt', 'decrypt'}:
        raise ValueError('Use encrypt or decrypt')
    password = os.environ.get('TF_PLAN_PASSPHRASE', '')
    if len(password) < 43 or any(c in password for c in '\n\r\0'):
        raise ValueError('Set TF_PLAN_PASSPHRASE to a strong, single-line environment secret')
    source, destination = Path(source), Path(destination)
    if not source.is_file() or destination.exists():
        raise ValueError('Source must exist and destination must not already exist')
    # Isolate GPG from user config/keyrings. Failed decryption never publishes plaintext.
    with tempfile.TemporaryDirectory(prefix='plan-', dir=destination.parent) as directory:
        temporary = Path(directory) / 'output'
        homedir = Path(directory) / 'gnupg'
        homedir.mkdir(mode=0o700)
        command = ['gpg', '--no-options', '--homedir', str(homedir), '--batch',
                   '--yes', '--pinentry-mode', 'loopback', '--passphrase-fd', '0',
                   '--no-symkey-cache', '--output', str(temporary)]
        if operation == 'encrypt':
            command += ['--symmetric', '--cipher-algo', 'AES256', '--force-mdc',
                        '--s2k-mode', '3', '--s2k-count', '65011712', '--compress-algo', 'none']
        else:
            command += ['--decrypt']
        command += ['--', str(source)]
        environment = {key: value for key, value in os.environ.items()
                       if key != 'TF_PLAN_PASSPHRASE'}
        result = subprocess.run(command, input=(password + '\n').encode(),
                                env=environment, capture_output=True)
        if result.returncode:
            raise RuntimeError(f'Plan {operation} failed; check the secret and artifact integrity')
        temporary.chmod(0o600)
        temporary.replace(destination)


if __name__ == '__main__':
    try:
        if len(sys.argv) != 4:
            raise ValueError('Usage: protect-plan.py encrypt|decrypt SOURCE DESTINATION')
        protect(*sys.argv[1:])
    except (ValueError, RuntimeError, OSError) as error:
        raise SystemExit(str(error)) from None
