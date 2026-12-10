import importlib.util
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location('seed', Path(__file__).parents[1] / 'check-ecr-seed.py')
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)


class ECRSeedTest(unittest.TestCase):
    def test_only_missing_latest_can_trigger_seed(self):
        self.assertTrue(seed.seed_required({'images': [], 'failures': [{'failureCode': 'ImageNotFound'}]}))
        self.assertFalse(seed.seed_required({'images': [{'imageId': {'imageDigest': 'sha256:existing'}}]}))
        for result in ({}, {'failures': [{'failureCode': 'KmsError'}]}):
            with self.assertRaises(ValueError):
                seed.seed_required(result)
