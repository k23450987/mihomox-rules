# MihomoX Rules

[![Build verified MRS](https://github.com/k23450987/mihomox-rules/actions/workflows/convert.yml/badge.svg)](https://github.com/k23450987/mihomox-rules/actions/workflows/convert.yml) · [Latest release](https://github.com/k23450987/mihomox-rules/releases/latest) · [Source inventory](https://github.com/k23450987/mihomox-rules/releases/latest/download/manifest.json)

Public MRS builds of twelve [Loyalsoldier/clash-rules](https://github.com/Loyalsoldier/clash-rules) providers for Mihomo. Downloads work without a GitHub account. This project contains no proxy nodes or subscription credentials.

## Use a provider

Merge the desired entries from [providers.yaml](providers.yaml) into the existing `rule-providers` mapping. Keep the names used by your `RULE-SET` entries and choose their policies and order in your own configuration.

```yaml
rule-providers:
  apple:
    type: http
    behavior: domain
    format: mrs
    url: https://github.com/k23450987/mihomox-rules/releases/latest/download/apple.mrs
    path: ./providers/loyalsoldier/apple.mrs
    interval: 86400
```

| Behavior | Files (append `.mrs`) |
| --- | --- |
| `domain` | `reject`, `icloud`, `apple`, `proxy`, `direct`, `private`, `gfw`, `greatfire`, `tld-not-cn` |
| `ipcidr` | `telegramcidr`, `cncidr`, `lancidr` |

Keep classical providers such as `applications` in their original format. To pin a complete snapshot, use `/releases/download/<release-tag>/` in place of `/releases/latest/download/`. If GitHub is unreachable during startup, pre-download the files and use local `file` providers.

## Updates and verification

GitHub Actions checks the upstream release at 00:17 and 12:17 UTC and accepts manual runs on `main`. The example client interval is one day. When inputs or the pinned converter change, the job verifies each upstream digest and size, converts the files using [Mihomo v1.19.36](https://github.com/MetaCubeX/mihomo/releases/tag/v1.19.36), and decodes every result. It compares GitHub's draft asset digests with local digests before publishing. A successful release records its inventory in `snapshot.json`. Unchanged inputs skip publication.

Each release includes the twelve MRS files, `manifest.json`, `SHA256SUMS`, and `sources.tar.gz` with the corresponding upstream YAML and license. Download all assets and run `sha256sum -c SHA256SUMS` in the download directory. To inspect or rebuild locally on Linux x86-64, use Python 3.10+, curl, and the GitHub CLI.

```sh
python3 -B -m unittest -v
gh api repos/Loyalsoldier/clash-rules/releases/latest > upstream.json
python3 -B convert.py upstream.json --previous ignored.json --output local-build
```

Use a new output directory and a nonexistent `--previous` file to force a local rebuild. On Apple silicon add `--local-arm64 /path/to/mihomo` with the pinned official macOS ARM64 binary. Only the Actions publishing step needs write access.

## License

[GPL-3.0](LICENSE). The upstream maintainers and their [source projects](https://github.com/Loyalsoldier/clash-rules#readme) curate the rules. This repository performs format conversion and publishes the corresponding sources.
