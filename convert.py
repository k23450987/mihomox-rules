"""Build the twelve public MRS providers from a single upstream release."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import io
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

SOURCE_REPO = "Loyalsoldier/clash-rules"
VERSION = "v1.19.36"
LINUX_ASSET = f"mihomo-linux-amd64-v1-{VERSION}.gz"
LINUX_SHA = "5777e4707c64d3b49767509e052783345353d676df04652c50ac4795526f2f0d"
ARM_MAC_SHA = "ab7097e9c93227b6f60db8640b3a5057d87e6120ccaaced8f3a4f2381569618d"
RULES = {
    **dict.fromkeys("reject icloud apple proxy direct private gfw greatfire tld-not-cn".split(), "domain"),
    **dict.fromkeys("telegramcidr cncidr lancidr".split(), "ipcidr"),
}


def checksum(data: bytes) -> str:
    return sha256(data).hexdigest()


def download(url: str, expected: str, limit: int) -> bytes:
    data = subprocess.check_output([
        "curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
        "--max-time", "90", "--max-filesize", str(limit), url,
    ], timeout=400)
    if len(data) > limit or checksum(data) != expected:
        raise ValueError(f"Unexpected size or SHA-256 for {url}")
    return data


def inventory(release: dict) -> dict:
    tag = release["tag_name"]
    if not re.fullmatch(r"[0-9]{12}", tag) or release.get("draft") or release.get("prerelease"):
        raise ValueError("Not a stable upstream timestamp")
    assets = {a["name"]: a for a in release["assets"]}
    if len(assets) != len(release["assets"]):
        raise ValueError("Duplicate upstream asset")
    sources = {}
    for name, behavior in RULES.items():
        filename = name + ".txt"
        asset = assets[filename]
        digest = asset.get("digest") or ""
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest) or not 0 < asset["size"] <= 32 << 20:
            raise ValueError(f"Missing digest or invalid size for {filename}")
        url = f"https://github.com/{SOURCE_REPO}/releases/download/{tag}/{filename}"
        if asset["browser_download_url"] != url:
            raise ValueError(f"Unexpected asset URL for {filename}")
        sources[name] = dict(url=url, size=asset["size"], sha256=digest[7:], behavior=behavior)
    return sources


def changed(previous: dict, tag: str, sources: dict) -> bool:
    if previous.get("tag", "") > tag:
        raise ValueError("Refusing to replace newer rules with an older release")
    if previous.get("converter") != VERSION or set(previous.get("rules", {})) != set(sources):
        return True
    return any(
        previous["rules"][k]["input"][field] != v[field]
        for k, v in sources.items() for field in ("sha256", "behavior")
    )


def get_converter(folder: Path, local: Path | None) -> Path:
    if local is not None:
        if checksum(local.read_bytes()) != ARM_MAC_SHA:
            raise ValueError("Local converter is not the pinned macOS ARM64 build")
        converter = local.resolve()
    else:
        url = f"https://github.com/MetaCubeX/mihomo/releases/download/{VERSION}/{LINUX_ASSET}"
        converter = folder / "mihomo"
        converter.write_bytes(gzip.decompress(download(url, LINUX_SHA, 48 << 20)))
        converter.chmod(0o700)
    info = subprocess.check_output([converter, "-v"], text=True, cwd=folder, timeout=15)
    if not info.startswith(f"Mihomo Meta {VERSION} "):
        raise ValueError("Mihomo version mismatch")
    return converter


def acquire(name: str, meta: dict, directory: Path, cache: Path | None) -> Path:
    key = name + ".txt"
    cached = cache / key if cache else None
    data = cached.read_bytes() if cached and cached.is_file() else b""
    if checksum(data) != meta["sha256"]:
        data = download(meta["url"], meta["sha256"], meta["size"])
        if cached:
            cached.write_bytes(data)
    if len(data) != meta["size"] or b"payload:" not in data[:4096]:
        raise ValueError(f"Invalid YAML provider {key}")
    dest = directory / key
    dest.write_bytes(data)
    return dest


def convert(binary: Path, name: str, meta: dict, source: Path, output: Path) -> dict:
    result = output / f"{name}.mrs"
    decoded = source.with_suffix(".decoded")
    for fmt, src, dst in (("yaml", source, result), ("mrs", result, decoded)):
        subprocess.run([binary, "convert-ruleset", meta["behavior"], fmt, src, dst],
                       cwd=source.parent, check=True, timeout=90)
        if dst.stat().st_size == 0:
            raise ValueError(f"Empty {dst.name}")
    with decoded.open("rb") as stream:
        rows = sum(1 for row in stream if row.strip())
    if not rows:
        raise ValueError(f"Decoded empty set {name}")
    return dict(input=meta, size=result.stat().st_size, sha256=checksum(result.read_bytes()), decoded_lines=rows)


def archive_inputs(inputs: dict, output: Path):
    paths = {f"rules/{src.name}": src for src in inputs.values()}
    paths["LICENSE"] = Path(__file__).with_name("LICENSE")
    with output.open("wb") as file, gzip.GzipFile(fileobj=file, mode="wb", filename="", mtime=0) as zipped:
        with tarfile.open(mode="w", fileobj=zipped) as archive:
            for name, path in sorted(paths.items()):
                data = path.read_bytes()
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))


def build(release: dict, output: Path, local: Path | None = None, cache: Path | None = None) -> dict:
    sources = inventory(release)
    tag = release["tag_name"]
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        converter = get_converter(directory, local)
        def fetch(name: str) -> Path:
            return acquire(name, sources[name], directory, cache)

        with ThreadPoolExecutor(max_workers=4) as pool:
            inputs = dict(zip(sources, pool.map(fetch, sources)))
        rules = {}
        for name, src in inputs.items():
            rules[name] = convert(converter, name, sources[name], src, output)
            print(name, rules[name]["size"], "bytes verified", flush=True)
        archive_inputs(inputs, output / "sources.tar.gz")
        details = dict(tag=tag, source=SOURCE_REPO, converter=VERSION, rules=rules)
        (output / "manifest.json").write_text(json.dumps(details, indent=2, sort_keys=True) + "\n")
        checks = [f"{checksum(f.read_bytes())}  {f.name}\n" for f in sorted(output.iterdir())]
        (output / "SHA256SUMS").write_text("".join(checks))
        return details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("release", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build"))
    parser.add_argument("--previous", type=Path, default=Path("snapshot.json"))
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--local-arm64", type=Path)
    args = parser.parse_args()
    meta = json.loads(args.release.read_bytes())
    previous = json.loads(args.previous.read_bytes()) if args.previous.exists() else {}
    if not changed(previous, meta["tag_name"], inventory(meta)):
        print("All twelve sources are unchanged.")
        return
    build(meta, args.output, args.local_arm64, args.cache)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"tag=rules-{meta['tag_name']}-{VERSION}", file=out)


if __name__ == "__main__":
    main()
