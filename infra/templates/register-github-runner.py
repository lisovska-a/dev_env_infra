"""Boot-time registration; credentials remain in memory, never user data or argv."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    parameter = os.environ["TOKEN_PARAMETER_NAME"]
    # IAM propagation can lag a newly-created instance profile.
    for attempt in range(12):
        result = subprocess.run(
            ["aws", "ssm", "get-parameter", "--name", parameter,
             "--with-decryption", "--output", "json"],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            break
        if attempt == 11:
            raise RuntimeError("Cannot fetch runner token; check parameter, region and instance IAM")
        time.sleep(10)
    parameter_data = json.loads(result.stdout)["Parameter"]
    if parameter_data["Type"] != "SecureString":
        raise RuntimeError("The GitHub token parameter must be a SecureString")
    pat = parameter_data["Value"].strip()

    def api(path, method="GET"):
        request = urllib.request.Request(
            "https://api.github.com" + path,
            data=b"{}" if method == "POST" else None,
            method=method,
            headers={"Authorization": "Bearer " + pat,
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2026-03-10"},
        )
        for retry in range(4):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if error.code < 500 or retry == 3:
                    raise RuntimeError(f"GitHub API returned HTTP {error.code}; check token permissions/expiry") from None
            except urllib.error.URLError:
                if retry == 3:
                    raise RuntimeError("Cannot reach GitHub API") from None
            time.sleep(5)

    # Public release metadata supplies GitHub's SHA-256 asset digest.
    with urllib.request.urlopen(
        "https://api.github.com/repos/actions/runner/releases/latest", timeout=60
    ) as response:
        release = json.load(response)
    package = next(item for item in release["assets"]
                   if item["name"].startswith("actions-runner-linux-x64-")
                   and item["name"].endswith(".tar.gz"))
    directory = Path("/opt/actions-runner")
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "runner.tar.gz"
        urllib.request.urlretrieve(package["browser_download_url"], archive)
        checksum = package.get("digest", "").removeprefix("sha256:")
        if not checksum or hashlib.sha256(archive.read_bytes()).hexdigest() != checksum:
            raise RuntimeError("Runner archive checksum missing or mismatched")
        subprocess.run(["tar", "xzf", str(archive), "-C", str(directory)], check=True)
    subprocess.run(["chown", "-R", "runner:runner", str(directory)], check=True)
    registration = api(f"/repos/{repo}/actions/runners/registration-token", "POST")
    # A fixed name plus --replace avoids stale registrations after ASG replacement.
    environment = os.environ.copy()
    environment["ACTIONS_RUNNER_INPUT_TOKEN"] = registration["token"]
    subprocess.run(
        ["runuser", "-u", "runner", "--preserve-environment", "--",
         "./config.sh", "--unattended", "--url", f"https://github.com/{repo}",
         "--name", os.environ["WORKER_NAME"], "--labels", "dev", "--replace",
         "--work", "_work"], cwd=directory, env=environment, check=True,
    )
    print("GitHub runner configured; installing its systemd service next.")


if __name__ == "__main__":
    main()
