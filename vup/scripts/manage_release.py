#!/usr/bin/env python3
"""Preserve existing VUP packages while updating a rolling GitHub release."""

import json
import os
from pathlib import Path
import subprocess
import sys


DIST_DIR = Path("dist")
# Keep the snapshot outside the directory uploaded to GitHub.
SNAPSHOT = Path("previous-assets.json")


def download_release(repo, tag):
    DIST_DIR.mkdir(exist_ok=True)
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/releases/tags/{tag}"],
        stdout=subprocess.PIPE, text=True,
    )
    release = json.loads(result.stdout or "{}")
    if result.returncode and release.get("status") == "404":
        print(f"No release yet for {tag}.")
        assets = []
    else:
        result.check_returncode()
        assets = release["assets"]

    if assets:
        subprocess.run(
            ["gh", "release", "download", tag, "--repo", repo,
             "--dir", str(DIST_DIR), "--pattern", "*"],
            check=True,
        )
        for asset in assets:
            path = DIST_DIR / asset["name"]
            if not path.is_file() or path.stat().st_size != asset["size"]:
                raise RuntimeError(f"Incomplete release download: {path}")

    SNAPSHOT.write_text(json.dumps([asset["name"] for asset in assets]))


def clean_remote_assets(repo, tag):
    # Only retire assets we downloaded and the indexer actually removed.
    previous = set(json.loads(SNAPSHOT.read_text()))
    retained = {path.name for path in DIST_DIR.iterdir()}
    for name in sorted(previous - retained):
        print(f"Deleting obsolete asset: {name}")
        subprocess.run(
            ["gh", "release", "delete-asset", tag, name, "--repo", repo, "--yes"],
            check=True,
        )


if __name__ == "__main__":
    commands = {"download": download_release, "clean_remote": clean_remote_assets}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit("Usage: manage_release.py [download|clean_remote]")

    repo = os.environ["GITHUB_REPOSITORY"]
    tag = f"{os.environ['CATEGORY']}-{os.environ.get('ARCH', 'x86_64')}-current"
    commands[sys.argv[1]](repo, tag)
