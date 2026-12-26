from copy import deepcopy
from pathlib import Path
import os
import tempfile
import unittest

from convert import RULES, SOURCE_REPO, VERSION, archive_inputs, changed, inventory
from publish import verify_assets


def release():
    tag = "202601020304"
    return {"tag_name": tag, "assets": [
        dict(name=n + ".txt", size=100, digest="sha256:" + "b" * 64,
             browser_download_url=f"https://github.com/{SOURCE_REPO}/releases/download/{tag}/{n}.txt")
        for n in RULES
    ]}


class RulesTests(unittest.TestCase):
    def test_fixed_providers(self):
        sources = inventory(release())
        self.assertEqual(len(sources), 12)
        self.assertEqual(sum(v["behavior"] == "ipcidr" for v in sources.values()), 3)
        self.assertNotIn("applications", sources)

    def test_incomplete_or_ambiguous(self):
        for failure in ("missing", "duplicate", "redirect", "bad_digest", "oversize", "invalid_tag"):
            item = release()
            assets = item["assets"]
            if failure == "missing":
                assets.pop()
            elif failure == "duplicate":
                assets.append(assets[0])
            elif failure == "redirect":
                assets[0]["browser_download_url"] = "https://example.test/untrusted"
            elif failure == "bad_digest":
                assets[0]["digest"] = "none"
            elif failure == "oversize":
                assets[0]["size"] = 1 << 30
            else:
                item["tag_name"] = "../invalid"
            with self.subTest(failure), self.assertRaises((KeyError, ValueError)):
                inventory(item)

    def test_changed_content_only(self):
        sources = inventory(release())
        old = dict(converter=VERSION, tag="202601020301", rules={n: {"input": v} for n, v in sources.items()})
        self.assertTrue(changed({}, old["tag"], sources))
        self.assertFalse(changed(old, "202601030000", sources))
        with self.assertRaises(ValueError):
            changed(old, "202501030000", sources)
        new = deepcopy(sources)
        new["icloud"]["sha256"] = "a" * 64
        self.assertTrue(changed(old, "202601030000", new))

    def test_source_archive_is_reproducible(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "apple.txt"
            source.write_text("payload: []")
            first, second = folder / "a.gz", folder / "b.gz"
            archive_inputs({"apple": source}, first)
            os.utime(source, (1, 1))
            archive_inputs({"apple": source}, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_complete_assets_required(self):
        files = [k + ".mrs" for k in RULES] + ["manifest.json", "SHA256SUMS", "sources.tar.gz"]
        local = {k: "sha256:" + "e" * 64 for k in files}
        remote = [dict(name=k, digest=v, state="uploaded") for k, v in local.items()]
        verify_assets(local, remote)
        for bad in (remote[:-1], remote + [remote[0]], remote[1:] + [dict(remote[0], digest="changed")]):
            with self.assertRaises(ValueError):
                verify_assets(local, bad)
