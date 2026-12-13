"""Saved plans must survive encryption; wrong keys must not expose partial plaintext."""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('protect_plan', Path(__file__).parents[1] / 'protect-plan.py')
plans = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plans)


@unittest.skipUnless(shutil.which('gpg'), 'GnuPG required')
class PlanProtectionTest(unittest.TestCase):
    def test_roundtrip_and_failed_decryption_leave_no_output(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'plan'
            encrypted = Path(temp) / 'plan.gpg'
            restored = Path(temp) / 'restored'
            source.write_bytes(b'Terraform state with a private origin header\0' * 10)
            with patch.dict(os.environ, TF_PLAN_PASSPHRASE='test-fixture-passphrase-' * 4):
                plans.protect('encrypt', source, encrypted)
                self.assertNotIn(source.read_bytes(), encrypted.read_bytes())
                plans.protect('decrypt', encrypted, restored)
                self.assertEqual(source.read_bytes(), restored.read_bytes())
            with patch.dict(os.environ, TF_PLAN_PASSPHRASE='different-test-fixture-' * 4):
                with self.assertRaises(RuntimeError):
                    plans.protect('decrypt', encrypted, Path(temp) / 'wrong-key')
                self.assertFalse((Path(temp) / 'wrong-key').exists())
            damaged = bytearray(encrypted.read_bytes())
            damaged[-10] ^= 1
            encrypted.write_bytes(damaged)
            with patch.dict(os.environ, TF_PLAN_PASSPHRASE='test-fixture-passphrase-' * 4):
                with self.assertRaises(RuntimeError):
                    plans.protect('decrypt', encrypted, Path(temp) / 'corrupted')
                self.assertFalse((Path(temp) / 'corrupted').exists())


if __name__ == '__main__':
    unittest.main()
