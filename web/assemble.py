#!/usr/bin/env python3
"""Build the folder that is deployed as the web form. Standard library only.

    python web/assemble.py --out DIR [--cache DIR]
    python web/assemble.py --refresh

It copies the page, bridge.py, linkedin.py and build.py, then downloads the files listed in
assets.json and checks each against its pinned SHA-256.

--refresh is for after a version bump in assets.json: it rewrites the URLs that
follow from the new versions, and their hashes. Other hashes are kept, so a file
that no version moves is still refused if its bytes change.
"""

import argparse
import hashlib
import json
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

WEB = Path(__file__).resolve().parent
PAGE_FILES = ["index.html", "app.js", "style.css", "bridge.py", "linkedin.py"]
PYPI = "https://pypi.org/pypi"
PYODIDE_DIR = re.compile(r"/pyodide/v[^/]+/full/")


RETRY_WAITS = (5, 20, 60)  # seconds; a download site that is busy usually answers again


def _read(url):
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if wait is None or not (error.code == 429 or error.code >= 500):
                raise
            asked = error.headers.get("Retry-After", "") if error.headers else ""
            if asked.isdigit():
                wait = min(max(int(asked), wait), 120)
            print(f"HTTP {error.code} from {url}, trying again in {wait} seconds", flush=True)
            time.sleep(wait)


def _matches(data, sha256):
    return hashlib.sha256(data).hexdigest() == sha256


def fetch(asset, out, cache=None):
    """Put one asset at out/dest. Nothing is written unless the hash matches."""
    out = Path(out).resolve()
    dest = (out / asset["dest"]).resolve()
    if out not in dest.parents:
        raise ValueError(f"dest is outside the output folder: {asset['dest']}")
    cached = Path(cache) / asset["sha256"] if cache else None
    data = cached.read_bytes() if cached and cached.is_file() else None
    if data is None or not _matches(data, asset["sha256"]):
        data = _read(asset["url"])
        if not _matches(data, asset["sha256"]):
            raise ValueError(f"hash mismatch for {asset['url']}")
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(data)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def assemble(out, cache=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name in PAGE_FILES:
        shutil.copyfile(WEB / name, out / name)
    shutil.copyfile(WEB.parent / "build.py", out / "build.py")
    # "Try an example" loads it.
    shutil.copyfile(WEB.parent / "examples" / "office-administrator" / "cv.yaml", out / "example.yaml")
    assets = json.loads((WEB / "assets.json").read_text(encoding="utf-8"))
    for asset in assets:
        fetch(asset, out, cache)
    # The page passes these to loadPackage.
    wheels = [Path(a["dest"]).name for a in assets if a["dest"].endswith(".whl")]
    (out / "pyodide" / "wheels.json").write_text(json.dumps(wheels), encoding="utf-8")


def refresh(path=WEB / "assets.json", pypi=PYPI):
    """Rewrite assets.json to suit the versions now in its URLs. Nothing is written if anything fails.

    pyodide.js's URL names the Pyodide version, whose lock file names that release's wheels.
    A wheel from PyPI names its own version in its file name.
    """
    assets = json.loads(path.read_text(encoding="utf-8"))
    pyodide = next(a["url"] for a in assets if a["dest"] == "pyodide/pyodide.js")
    base = pyodide.rsplit("/", 1)[0]
    lock = json.loads(_read(f"{base}/pyodide-lock.json"))["packages"]
    for asset in assets:
        url = PYODIDE_DIR.sub(PYODIDE_DIR.search(pyodide)[0], asset["url"])
        name = url.rsplit("/", 1)[1]
        if name.endswith(".whl"):
            package, version = name.split("-")[:2]
            package = package.replace("_", "-").lower()
            if PYODIDE_DIR.search(url):
                url, asset["sha256"] = f"{base}/{lock[package]['file_name']}", lock[package]["sha256"]
            else:
                files = json.loads(_read(f"{pypi}/{package}/{version}/json"))["urls"]
                found = next(f for f in files if f["filename"] == name)
                url, asset["sha256"] = found["url"], found["digests"]["sha256"]
            asset["dest"] = f"pyodide/{url.rsplit('/', 1)[1]}"
        elif PYODIDE_DIR.search(url):
            asset["sha256"] = hashlib.sha256(_read(url)).hexdigest()
        asset["url"] = url
    lines = ",\n".join("  " + json.dumps(a) for a in assets)
    path.write_bytes(f"[\n{lines}\n]\n".encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="folder to write the site to")
    action.add_argument("--refresh", action="store_true", help="rewrite assets.json after a version bump")
    parser.add_argument("--cache", type=Path, help="folder that keeps downloads between runs")
    args = parser.parse_args()
    if args.refresh:
        refresh()
        print("assets.json rewritten")
        return
    assemble(args.out, args.cache)
    print(f"Site written to {args.out}")


if __name__ == "__main__":
    main()
