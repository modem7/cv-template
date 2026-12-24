"""Tests for assemble.py. No network: assets are file:// URLs."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import assemble  # noqa: E402

DATA = b"fictional asset"


class FetchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "out"
        self.source = self.tmp / "source.bin"
        self.source.write_bytes(DATA)

    def asset(self, dest, data=DATA):
        return {"url": self.source.as_uri(), "sha256": hashlib.sha256(data).hexdigest(), "dest": dest}

    def test_good_asset_is_written(self):
        assemble.fetch(self.asset("sub/file.bin"), self.out)
        self.assertEqual((self.out / "sub" / "file.bin").read_bytes(), DATA)

    def test_hash_mismatch_raises_and_writes_nothing(self):
        cache = self.tmp / "cache"
        with self.assertRaises(ValueError):
            assemble.fetch(self.asset("file.bin", b"something else"), self.out, cache)
        self.assertFalse((self.out / "file.bin").exists())
        self.assertEqual(list(cache.glob("*")), [])

    def test_a_busy_site_is_tried_again(self):
        busy = urllib.error.HTTPError("u", 429, "Too Many Requests", {"Retry-After": "30"}, None)
        replies = [busy, io.BytesIO(DATA)]
        with mock.patch("urllib.request.urlopen", side_effect=replies), mock.patch("time.sleep") as sleep:
            assemble.fetch(self.asset("file.bin"), self.out)
        sleep.assert_called_once_with(30)
        self.assertEqual((self.out / "file.bin").read_bytes(), DATA)

    def test_a_missing_file_is_not_tried_again(self):
        missing = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=missing), mock.patch("time.sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                assemble.fetch(self.asset("file.bin"), self.out)
        sleep.assert_not_called()

    def test_dest_outside_the_out_folder_is_refused(self):
        for dest in ["../escaped.bin", "sub/../../escaped.bin", str(self.tmp / "escaped.bin"), "."]:
            with self.subTest(dest=dest), self.assertRaises(ValueError):
                assemble.fetch(self.asset(dest), self.out)
        self.assertFalse((self.tmp / "escaped.bin").exists())

    def test_cache_is_used_and_a_damaged_copy_is_replaced(self):
        cache = self.tmp / "cache"
        asset = self.asset("file.bin")
        assemble.fetch(asset, self.out, cache)
        self.source.unlink()
        assemble.fetch(asset, self.out, cache)
        self.source.write_bytes(DATA)
        (cache / asset["sha256"]).write_bytes(b"damaged")
        assemble.fetch(asset, self.out, cache)
        self.assertEqual((self.out / "file.bin").read_bytes(), DATA)
        self.assertEqual((cache / asset["sha256"]).read_bytes(), DATA)

class AssembleTest(unittest.TestCase):
    def test_the_example_is_copied(self):
        web = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            # The published tree's layout: build.py and examples/ next to web/.
            tree = Path(tmp) / "tree"
            (tree / "web").mkdir(parents=True)
            for name in assemble.PAGE_FILES:
                (tree / "web" / name).write_bytes(b"page")
            (tree / "web" / "assets.json").write_text("[]", encoding="utf-8")
            (tree / "build.py").write_bytes(b"build")
            example = web.parent / "examples" / "office-administrator" / "cv.yaml"
            (tree / "examples" / "office-administrator").mkdir(parents=True)
            (tree / "examples" / "office-administrator" / "cv.yaml").write_bytes(example.read_bytes())
            (Path(tmp) / "out" / "pyodide").mkdir(parents=True)
            with mock.patch.object(assemble, "WEB", tree / "web"):
                assemble.assemble(Path(tmp) / "out")
            self.assertEqual((Path(tmp) / "out" / "example.yaml").read_bytes(), example.read_bytes())


class RefreshTest(unittest.TestCase):
    """As left by a version bump: stale wheel names, paths and hashes."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        full = self.tmp / "pyodide" / "v2.0.0" / "full"
        self.pyodide = full.as_uri()
        self.put(full / "pyodide.js", "new js")
        lock = {"typing-extensions": {"file_name": "typing_extensions-5.0-py3-none-any.whl", "sha256": "from-lock"}}
        self.put(full / "pyodide-lock.json", json.dumps({"packages": lock}))
        self.put(self.tmp / "font.ttf", "font")
        self.pypi = self.tmp / "pypi"
        wheel = {"filename": "python_docx-9.0-py3-none-any.whl", "url": "https://example.com/new/python_docx-9.0-py3-none-any.whl",
                 "digests": {"sha256": "from-pypi"}}
        self.put(self.pypi / "python-docx" / "9.0" / "json", json.dumps({"urls": [wheel]}))
        self.path = self.tmp / "assets.json"

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def write(self, docx="9.0"):
        old = (self.tmp / "pyodide" / "v1.0.0" / "full").as_uri()
        name = f"python_docx-{docx}-py3-none-any.whl"
        rows = [(f"{self.pyodide}/pyodide.js", "pyodide/pyodide.js"),
                (f"{old}/typing_extensions-4.0-py3-none-any.whl", "pyodide/typing_extensions-4.0-py3-none-any.whl"),
                (f"https://example.com/old/{name}", "pyodide/python_docx-1.0-py3-none-any.whl"),
                ((self.tmp / "font.ttf").as_uri(), "fonts/font.ttf")]
        self.put(self.path, json.dumps([{"url": u, "sha256": "stale", "dest": d} for u, d in rows]))

    def test_urls_dests_and_hashes_are_rewritten(self):
        self.write()
        assemble.refresh(self.path, self.pypi.as_uri())
        sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
        wheel, docx = "typing_extensions-5.0-py3-none-any.whl", "python_docx-9.0-py3-none-any.whl"
        wanted = [
            {"url": f"{self.pyodide}/pyodide.js", "sha256": sha("new js"), "dest": "pyodide/pyodide.js"},
            {"url": f"{self.pyodide}/{wheel}", "sha256": "from-lock", "dest": f"pyodide/{wheel}"},
            {"url": f"https://example.com/new/{docx}", "sha256": "from-pypi", "dest": f"pyodide/{docx}"},
            # No version moves this one, so changed bytes must still be refused.
            {"url": (self.tmp / "font.ttf").as_uri(), "sha256": "stale", "dest": "fonts/font.ttf"},
        ]
        lines = ",\n".join("  " + json.dumps(a) for a in wanted)
        self.assertEqual(self.path.read_bytes().decode(), f"[\n{lines}\n]\n")

    def test_a_failure_leaves_the_file_alone(self):
        self.write(docx="9.9")  # not on the index
        before = self.path.read_bytes()
        with self.assertRaises(OSError):
            assemble.refresh(self.path, self.pypi.as_uri())
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
