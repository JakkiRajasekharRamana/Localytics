"""Rebuild the Delhi + Delhi NCR map data in web/public/data/ with one command, and record where it came from.

Steps (run in this order by `all`, the default):
  download  fetch the raw inputs into data/raw/ (the BBBike "NewDelhi" OpenStreetMap extract and the
            New Delhi rental listings ARFF, OpenML dataset 43837); skipped when a file is already there
            and its sha256 matches the last manifest, unless --force
  delhi     pipeline/build_delhi_open.py --more  -> delhi*.json/csv/geojson
  ncr       pipeline/build_ncr.py               -> ncr*.json/csv/geojson (Delhi + the committed Gurugram data)
Then web/public/data/manifest.json records the build time, git commit, every input (source, size, sha256),
every output (size, sha256) and the command used.

`gurgaon` only explains how the Gurugram data is produced; it never crawls.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PBF_URL = "https://download.bbbike.org/osm/bbbike/NewDelhi/NewDelhi.osm.pbf"
# OpenML dataset 43837, "New Delhi Rental Listings". The older openml.org/data/v1/download/22102662/... link is dead.
RENTS_URL = "https://data.openml.org/datasets/0004/43837/dataset_43837.arff"
PBF_NAME = "NewDelhi.osm.pbf"
RENTS_NAME = "New-Delhi-Rental-Listings.arff"

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "pipeline"
RAW_DIR = ROOT / "data" / "raw"
DATA_OUT = ROOT / "web" / "public" / "data"
MANIFEST_NAME = "manifest.json"
DOWNLOAD_TIMEOUT_S = 60
DATA_MODULES = ("numpy", "osmium", "shapely", "scipy")  # what build_delhi_open.py and build_ncr.py import

STEPS = ("download", "delhi", "ncr")
CHOICES = ("all", *STEPS, "gurgaon")
OUTPUT_FILES = (
    "delhi.json", "delhi-shapes.geojson", "delhi-details.json", "delhi-societies.csv", "delhi-units.csv",
    "ncr.json", "ncr-shapes.geojson", "ncr-details.json", "ncr-societies.csv", "ncr-units.csv",
    "cities.json",
)
GURGAON_INPUTS = ("gurgaon.json", "gurgaon-shapes.geojson", "gurgaon-details.json")
GURGAON_SOURCE = "Flat Finder Gurugram crawl (pipeline/build_city.py), committed in web/public/data/"

GURGAON_HELP = """\
Gurugram data (web/public/data/gurgaon*) is not rebuilt by this script. It comes from Flat Finder's crawl of
Magicbricks listings, OpenStreetMap shapes and verified research, and is committed as built. To refresh it
(slow, polite, cached and resumable; run it only when you mean to crawl):

  cd pipeline
  python mb_crawl.py list gurgaon && python mb_crawl.py projects gurgaon
  python osm_fetch.py gurgaon
  python build_city.py gurgaon            # -> web/public/data/gurgaon*.json

Brochure and floor-plan OCR (brochure_ocr.py, found_ocr.py, hrera.py) needs macOS (Apple Vision).
See docs/flat-finder/README.md. Then rebuild the combined map: python scripts/build_data.py ncr
"""


class BuildError(Exception):
    """A step failed; the message says which and what to do."""


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="build_data.py",
        description="Rebuild the Delhi and Delhi NCR map data (web/public/data/) with provenance.",
        epilog="Install the dependencies first:\n"
               "  pip install -r requirements.txt   (includes osmium, shapely, scipy, numpy)\n"
               "`all` runs download, delhi, ncr. `gurgaon` only prints how Gurugram data is made.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("step", nargs="?", default="all", choices=CHOICES, help="what to run (default: all)")
    ap.add_argument("--pbf", type=Path, help="use this local OpenStreetMap .pbf instead of downloading")
    ap.add_argument("--rents", type=Path, help="use this local rental listings .arff instead of downloading")
    ap.add_argument("--force", action="store_true", help="download again even if the checksum matches")
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR, help="where downloads go (default: data/raw)")
    ap.add_argument("--out", type=Path, default=DATA_OUT, help="map data folder (default: web/public/data)")
    ap.add_argument("--timeout", type=float, default=DOWNLOAD_TIMEOUT_S, help="network timeout in seconds")
    args = ap.parse_args(argv)
    # The build steps run from the repository root, so make every path absolute first.
    for name in ("pbf", "rents", "raw_dir", "out"):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).resolve())
    return args


def steps_for(step):
    return list(STEPS) if step == "all" else [step]


# ---------------------------------------------------------------- files and manifest


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def describe(path):
    path = Path(path)
    return {"bytes": path.stat().st_size, "sha256": sha256_of(path)}


def display_path(path):
    path = Path(path).resolve()
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def load_manifest(out):
    path = Path(out) / MANIFEST_NAME
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def git_info():
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    except OSError:
        return None
    if head.returncode != 0:
        return None
    return {"commit": head.stdout.strip(), "dirty": bool(status.stdout.strip())}


def write_manifest(args, inputs, steps_run, argv):
    out = Path(args.out)
    outputs = {name: describe(out / name) for name in OUTPUT_FILES if (out / name).is_file()}
    manifest = {
        "schema": 1,
        "built_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "git": git_info(),
        "command": shlex.join(["python", "scripts/build_data.py", *argv]),
        "steps": steps_run,
        "python": sys.version.split()[0],
        "inputs": inputs,
        "outputs": outputs,
    }
    path = out / MANIFEST_NAME
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[manifest] wrote {display_path(path)} ({len(inputs)} inputs, {len(outputs)} outputs)")
    return manifest


# ---------------------------------------------------------------- download


def raw_inputs(args):
    """(key, url, local override, default path) for each downloaded input."""
    raw = Path(args.raw_dir)
    return [("osm_pbf", PBF_URL, args.pbf, raw / PBF_NAME), ("rents", RENTS_URL, args.rents, raw / RENTS_NAME)]


def looks_valid(key, path):
    head = Path(path).read_bytes()[:65536]
    if key == "rents":
        return b"@attribute" in head.lower()
    return not head.lstrip().startswith(b"<")  # an HTML error page instead of a .pbf


def fetch(url, dest, timeout, flag):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "localytics-data-build"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, open(tmp, "wb") as f:
            for block in iter(lambda: response.read(1 << 20), b""):
                f.write(block)
    except (urllib.error.URLError, OSError, ValueError) as e:
        tmp.unlink(missing_ok=True)
        raise BuildError(f"step 'download' failed: could not fetch {url} ({e}). Download it manually "
                         f"(for example in a browser) and pass the file with {flag} PATH.") from e
    os.replace(tmp, dest)


def resolve_input(key, url, override, default):
    """Where an input is and where it came from, without downloading."""
    if override is not None:
        return Path(override), str(Path(override).resolve())
    return default, url


def download(args):
    previous = load_manifest(args.out).get("inputs", {})
    for key, url, override, dest in raw_inputs(args):
        flag = "--pbf" if key == "osm_pbf" else "--rents"
        if override is not None:
            if not Path(override).is_file():
                raise BuildError(f"step 'download' failed: {flag} {override} does not exist")
            print(f"[download] {key}: using local file {override}")
            continue
        known = previous.get(key, {}).get("sha256")
        if dest.is_file() and not args.force and known and sha256_of(dest) == known:
            print(f"[download] {key}: {display_path(dest)} matches the last manifest, skipped")
            continue
        print(f"[download] {key}: {url} -> {display_path(dest)}")
        fetch(url, dest, args.timeout, flag)
        if not looks_valid(key, dest):
            raise BuildError(f"step 'download' failed: {url} did not return a valid {key} file "
                             f"(saved at {dest}). Download it manually and pass it with {flag} PATH.")


def collect_inputs(args):
    inputs = {}
    for key, url, override, default in raw_inputs(args):
        path, source = resolve_input(key, url, override, default)
        if path.is_file():
            inputs[key] = {"source": source, "path": display_path(path), **describe(path)}
    for key, path, source in (
        ("delhi_boundary", ROOT / "data" / "delhi_boundary.geojson",
         "DataMeet Municipal Spatial Data (CC BY-SA 2.5 India)"),
        ("areas_sqlite", ROOT / "data" / "areas.sqlite",
         "Localytics database: nearby places and cached PM2.5 readings"),
    ):
        if path.is_file():
            inputs[key] = {"source": source, "path": display_path(path), **describe(path)}
    for name in GURGAON_INPUTS:
        path = Path(args.out) / name
        if path.is_file():
            inputs[name] = {"source": GURGAON_SOURCE, "path": display_path(path), **describe(path)}
    return inputs


# ---------------------------------------------------------------- build steps


def check_modules():
    missing = [m for m in DATA_MODULES if importlib.util.find_spec(m) is None]
    if missing:
        raise BuildError(f"missing Python packages for the data build: {', '.join(missing)}. "
                         "Install them with: pip install -r requirements.txt")


def run_step(name, cmd, env=None):
    print(f"[{name}] {shlex.join(str(c) for c in cmd)}", flush=True)
    result = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=env)
    if result.returncode != 0:
        raise BuildError(f"step '{name}' failed (exit code {result.returncode}): {shlex.join(str(c) for c in cmd)}")


def build_delhi(args):
    paths = []
    for key, url, override, default in raw_inputs(args):
        path, _ = resolve_input(key, url, override, default)
        if not path.is_file():
            flag = "--pbf" if key == "osm_pbf" else "--rents"
            raise BuildError(f"step 'delhi' failed: {path} is missing. Run the download step first "
                             f"or pass {flag} PATH.")
        paths.append(path)
    check_modules()
    pbf, rents = paths
    run_step("delhi", [sys.executable, PIPELINE / "build_delhi_open.py", "--more", "--pbf", pbf,
                       "--rents", rents, "--localytics", ROOT, "--out", args.out])


def build_ncr(args):
    check_modules()
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(PIPELINE), env.get("PYTHONPATH")) if p)
    run_step("ncr", [sys.executable, PIPELINE / "build_ncr.py", "--localytics", ROOT, "--data", args.out], env=env)


ACTIONS = {"download": download, "delhi": build_delhi, "ncr": build_ncr}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parse_args(argv)
    if args.step == "gurgaon":
        print(GURGAON_HELP)
        return 0
    steps = steps_for(args.step)
    try:
        for step in steps:
            ACTIONS[step](args)
        if any(s in steps for s in ("delhi", "ncr")):
            write_manifest(args, collect_inputs(args), steps, argv)
    except BuildError as e:
        print(f"build_data: error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
