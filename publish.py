"""Publish a verified complete release, then commit its source inventory."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from convert import RULES, VERSION


def run(*args):
    return subprocess.check_output(args, text=True, timeout=180).strip()


def gh(*args):
    return run("gh", *args, "--repo", os.environ["GITHUB_REPOSITORY"])


def verify_assets(local: dict, remote: list):
    expected = {name + ".mrs" for name in RULES} | {"manifest.json", "SHA256SUMS", "sources.tar.gz"}
    if local.keys() != expected:
        raise ValueError("Incomplete build directory")
    actual = {item["name"]: item["digest"] for item in remote if item["state"] == "uploaded"}
    if actual != local or len(remote) != len(local):
        raise ValueError("GitHub asset list or digests do not match")


def publish():
    folder = Path("build")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    source = manifest["tag"]
    tag = f"rules-{source}-{VERSION}"
    if not re.fullmatch("[0-9]{12}", source) or tag != os.environ["RULES_TAG"]:
        raise ValueError("Unexpected release tag")
    repo = os.environ["GITHUB_REPOSITORY"]
    commit = os.environ["GITHUB_SHA"]
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise ValueError("Only main can publish")
    if run("gh", "api", f"repos/{repo}/commits/main", "--jq", ".sha") != commit:
        raise ValueError("A newer revision of main is available, run from that revision")
    paths = sorted(folder.iterdir())
    checks = {f.name: "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest() for f in paths}
    existing = json.loads(gh("release", "list", "--limit", "50", "--json", "tagName,isDraft"))
    record = next((row for row in existing if row["tagName"] == tag), None)
    if record is None:
        notes = (f"12 MRS providers from [Loyalsoldier/clash-rules {source}]"
                 f"(https://github.com/Loyalsoldier/clash-rules/releases/tag/{source}), "
                 f"built with [Mihomo {VERSION}](https://github.com/MetaCubeX/mihomo/releases/tag/{VERSION}). "
                 "The manifest lists each source digest and behavior. "
                 "Original inputs and GPL-3.0 license are in sources.tar.gz.")
        gh("release", "create", tag, "--draft", "--target", commit, "--title", f"MRS · {source}", "--notes", notes)
    if not record or record["isDraft"]:
        gh("release", "upload", tag, *map(str, paths), "--clobber")
    release = json.loads(gh("release", "view", tag, "--json", "databaseId,isDraft"))
    assets = json.loads(run("gh", "api", f"repos/{repo}/releases/{release['databaseId']}/assets?per_page=100"))
    verify_assets(checks, assets)
    if release["isDraft"]:
        gh("release", "edit", tag, "--draft=false", "--latest")
    live = run("gh", "api", f"repos/{repo}/releases/latest", "--jq", ".tag_name")
    if live != tag:
        raise RuntimeError("Latest release does not match")
    Path("snapshot.json").write_bytes((folder / "manifest.json").read_bytes())
    run("git", "add", "--", "snapshot.json")
    if run("git", "diff", "--cached", "--name-only") != "snapshot.json":
        raise RuntimeError("Unexpected changes to the repository")
    run("git", "-c", "user.name=github-actions[bot]", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-m", f"Record verified upstream rules {source}")
    run("git", "push", "origin", "HEAD:main")
    print(f"Published {tag}. All {len(assets)} assets verified.")


if __name__ == "__main__":
    publish()
