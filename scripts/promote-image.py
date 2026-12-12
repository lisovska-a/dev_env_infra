#!/usr/bin/env python3
"""Promote a scanned image archive to ECR without rebuilding it."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tarfile


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def version_tag(images, digest):
    """Reuse this digest's version on retry; otherwise allocate the next v1.N."""
    versions = []
    existing = []
    for image in images:
        for tag in image.get("imageTags", []):
            match = re.fullmatch(r"v1\.(\d+)", tag)
            if match:
                number = int(match[1])
                versions.append(number)
                if image["imageDigest"] == digest:
                    existing.append(number)
    return f"v1.{max(existing) if existing else max(versions, default=-1) + 1}"


def main():
    if len(sys.argv) != 3:
        raise ValueError("Usage: promote-image.py ARTIFACT_DIRECTORY ECR_REPOSITORY_URL")
    folder = Path(sys.argv[1])
    repository_url = sys.argv[2]
    region = os.environ['AWS_REGION']
    repository = os.environ['ECR_REPOSITORY_NAME']
    registry = f"{os.environ['AWS_ACCOUNT_ID']}.dkr.ecr.{region}.amazonaws.com"
    if repository_url != f'{registry}/{repository}':
        raise ValueError("Unexpected ECR account or repository URL")
    source_sha = os.environ["SOURCE_SHA"]
    metadata = json.loads((folder / "image.json").read_text())
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha) or metadata["commit"] != source_sha:
        raise ValueError("Image artifact does not match this main commit")
    short_sha = source_sha[:12]
    image = f"app-dev:{short_sha}"
    if metadata["image"] != image:
        raise ValueError("Unexpected image name in artifact")
    archive = folder / "app-image.tar"
    checksum = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    if checksum.hexdigest() != metadata["archive_sha256"]:
        raise ValueError("Image archive checksum mismatch")
    # Docker's containerd store may expose a manifest ID instead of the config ID.
    # Read the actual config identity from the exact archive that passed scanning.
    with tarfile.open(archive) as saved:
        manifests = json.load(saved.extractfile("manifest.json"))
        if len(manifests) != 1 or image not in manifests[0].get("RepoTags", []):
            raise ValueError("Expected exactly the scanned application image")
        config_digest = "sha256:" + hashlib.sha256(
            saved.extractfile(manifests[0]["Config"]).read()).hexdigest()
    os.environ["AWS_PAGER"] = ""

    def aws(*args):
        return json.loads(run("aws", "--region", region, *args, "--output", "json"))

    def get_image(tag):
        result = aws("ecr", "batch-get-image", "--repository-name", repository,
                     "--image-ids", f"imageTag={tag}")
        for failure in result.get("failures", []):
            if failure.get("failureCode") != "ImageNotFound":
                raise RuntimeError(f"ECR lookup failed: {failure['failureCode']}")
        return next(iter(result.get("images", [])), None)

    subprocess.run(["docker", "load", "--input", str(archive)], check=True)
    try:
        loaded = json.loads(run("docker", "image", "inspect", image))[0]
        if (loaded["Id"] != metadata["image_id"] or
                loaded["Config"]["Labels"].get("org.opencontainers.image.revision") != source_sha or
                loaded["Os"] != "linux" or loaded["Architecture"] != "amd64"):
            raise ValueError("Loaded image identity, commit label, or architecture mismatch")
        remote = get_image(short_sha)
        if remote:
            if json.loads(remote["imageManifest"]).get("config", {}).get("digest") != config_digest:
                raise ValueError("Commit tag already identifies a different build; refusing overwrite")
        else:
            # Keep the ECR password in a temporary Docker config, never the worker's home.
            with tempfile.TemporaryDirectory() as config:
                environment = {**os.environ, "DOCKER_CONFIG": config}
                password = run("aws", "--region", region, "ecr", "get-login-password")
                subprocess.run(["docker", "login", "--username", "AWS", "--password-stdin", registry],
                               input=password, text=True, env=environment, check=True)
                subprocess.run(["docker", "tag", image, f"{repository_url}:{short_sha}"], check=True)
                try:
                    subprocess.run(["docker", "push", f"{repository_url}:{short_sha}"],
                                   env=environment, check=True)
                finally:
                    subprocess.run(["docker", "image", "rm", f"{repository_url}:{short_sha}"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            remote = get_image(short_sha)
        if not remote or json.loads(remote["imageManifest"]).get("config", {}).get("digest") != config_digest:
            raise ValueError("ECR image does not match the scanned image")
        digest = remote["imageId"]["imageDigest"]
        images = aws("ecr", "describe-images", "--repository-name", repository)["imageDetails"]
        version = version_tag(images, digest)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(remote["imageManifest"])
            for tag in (version, "latest"):
                current = get_image(tag)
                if current and current["imageId"]["imageDigest"] == digest:
                    continue
                if current and tag != "latest":
                    raise ValueError("Version tag collision; refusing to overwrite it")
                aws("ecr", "put-image", "--repository-name", repository, "--image-tag", tag,
                    "--image-manifest", f"file://{manifest}")
        result = {"commit": source_sha, "version": version, "digest": digest,
                  "image_uri": f"{repository_url}@{digest}", "tags": [short_sha, version, "latest"]}
        (folder / "promotion.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                summary.write(f"\n### Published image\nVersion: `{version}`\n\n`{repository_url}@{digest}`\n")
    finally:
        subprocess.run(["docker", "image", "rm", image], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
