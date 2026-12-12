import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import tarfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("promote", Path(__file__).parents[1] / "promote-image.py")
promote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promote)


class PromotionTest(unittest.TestCase):
    def test_publish_then_retry_reuses_version_without_rebuilding_or_pushing(self):
        sha = "a" * 40
        image_id = "sha256:" + "b" * 64
        config = b'{"architecture":"amd64"}'
        config_digest = "sha256:" + hashlib.sha256(config).hexdigest()
        digest = "sha256:" + "c" * 64
        manifest = json.dumps({"config": {"digest": config_digest}})
        tags = {}
        pushes = []

        def command(*args):
            if args[:3] == ("docker", "image", "inspect"):
                return json.dumps([{"Id": image_id, "Os": "linux", "Architecture": "amd64",
                                    "Config": {"Labels": {"org.opencontainers.image.revision": sha}}}])
            if "get-login-password" in args:
                return "test-password"
            if "batch-get-image" in args:
                tag = args[args.index("--image-ids") + 1].split("=", 1)[1]
                return json.dumps({"images": [{"imageId": {"imageDigest": digest},
                                               "imageManifest": manifest}] if tag in tags else []})
            if "describe-images" in args:
                return json.dumps({"imageDetails": [{"imageDigest": digest, "imageTags": list(tags)}]})
            if "put-image" in args:
                tags[args[args.index("--image-tag") + 1]] = digest
                return "{}"
            self.fail(f"Unexpected command: {args}")

        def subprocess_run(args, **kwargs):
            self.assertNotIn("build", args, "Promotion must never rebuild")
            if args[:2] == ["docker", "push"]:
                pushes.append(args[-1])
                tags[sha[:12]] = digest

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with tarfile.open(root / "app-image.tar", "w") as saved:
                for name, content in [("config.json", config), ("manifest.json", json.dumps([
                    {"Config": "config.json", "RepoTags": ["app-dev:" + sha[:12]]}
                ]).encode())]:
                    entry = tarfile.TarInfo(name)
                    entry.size = len(content)
                    saved.addfile(entry, io.BytesIO(content))
            archive = (root / "app-image.tar").read_bytes()
            (root / "image.json").write_text(json.dumps({
                "commit": sha, "image": "app-dev:" + sha[:12], "image_id": image_id,
                "archive_sha256": hashlib.sha256(archive).hexdigest(),
            }))
            argv = ["promote-image.py", folder,
                    "123456789012.dkr.ecr.us-east-1.amazonaws.com/app-image-dev"]
            with patch.object(sys, "argv", argv), patch.dict(os.environ, {"SOURCE_SHA": sha, "AWS_ACCOUNT_ID": "123456789012", "AWS_REGION": "us-east-1", "ECR_REPOSITORY_NAME": "app-image-dev"}), \
                    patch.object(promote, "run", side_effect=command), \
                    patch.object(promote.subprocess, "run", side_effect=subprocess_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                promote.main()
                promote.main()
                self.assertEqual(json.loads((root / "promotion.json").read_text())["version"], "v1.0")
                self.assertEqual(len(pushes), 1)
                self.assertEqual(set(tags), {sha[:12], "v1.0", "latest"})
                (root / "app-image.tar").write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    promote.main()

    def test_next_version_uses_highest_existing_number(self):
        self.assertEqual(promote.version_tag([
            {"imageDigest": "old", "imageTags": ["v1.2", "v1.9", "latest"]}
        ], "new"), "v1.10")


if __name__ == "__main__":
    unittest.main()
