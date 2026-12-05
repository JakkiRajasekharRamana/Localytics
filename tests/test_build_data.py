"""The one-command map-data build: arguments, download skipping, step order and the manifest.

No network and no real builds: urllib and subprocess are replaced with fakes that record what they were asked.
"""

import hashlib
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_data as bd  # noqa: E402

PBF_BYTES = b"\x00\x00\x00\x0dOSMHeader fake pbf"
ARFF_BYTES = b"@RELATION rents\n@ATTRIBUTE price NUMERIC\n@DATA\n1\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Recorder:
    """Fake urlopen and subprocess.run; `events` keeps the order in which they were used."""

    def __init__(self, out, fail_step=None, fail_url=None):
        self.out, self.fail_step, self.fail_url = Path(out), fail_step, fail_url
        self.events, self.runs = [], []

    def urlopen(self, request, timeout=None):
        url = request.full_url
        assert timeout is not None, "downloads must use a timeout"
        self.events.append(("download", url))
        if url == self.fail_url:
            raise urllib.error.URLError("simulated outage")
        return io.BytesIO(PBF_BYTES if url == bd.PBF_URL else ARFF_BYTES)

    def run(self, cmd, cwd=None, env=None, capture_output=False, text=False, **kw):
        if cmd[0] == "git":
            out = "abc123\n" if cmd[1] == "rev-parse" else ""
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        script = Path(cmd[1]).name
        step = {"build_delhi_open.py": "delhi", "build_ncr.py": "ncr"}[script]
        self.events.append(("run", step))
        self.runs.append(dict(step=step, cmd=cmd, env=env, cwd=cwd))
        if step == self.fail_step:
            return subprocess.CompletedProcess(cmd, 3)
        prefix = "delhi" if step == "delhi" else "ncr"
        (self.out / f"{prefix}.json").write_text(json.dumps({"built": step}), encoding="utf-8")
        (self.out / "cities.json").write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)


@pytest.fixture
def env(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    out.mkdir()
    (out / "gurgaon.json").write_text("{}", encoding="utf-8")
    rec = Recorder(out)
    monkeypatch.setattr(bd.urllib.request, "urlopen", rec.urlopen)
    monkeypatch.setattr(bd.subprocess, "run", rec.run)
    monkeypatch.setattr(bd, "check_modules", lambda: None)
    return dict(raw=raw, out=out, rec=rec, argv=["--raw-dir", str(raw), "--out", str(out)])


# ---------------------------------------------------------------- arguments


def test_defaults_run_everything_into_the_repo_folders():
    args = bd.parse_args([])
    assert args.step == "all"
    assert args.pbf is None and args.rents is None and not args.force
    assert args.raw_dir == bd.ROOT / "data" / "raw"
    assert args.out == bd.ROOT / "web" / "public" / "data"
    assert bd.steps_for("all") == ["download", "delhi", "ncr"]


def test_local_files_and_single_steps_parse():
    args = bd.parse_args(["delhi", "--pbf", "a.pbf", "--rents", "b.arff", "--force", "--timeout", "5"])
    assert (args.step, args.pbf, args.rents, args.force, args.timeout) == ("delhi", Path("a.pbf").resolve(), Path("b.arff").resolve(), True, 5.0)
    assert args.pbf.is_absolute()  # the build steps run from the repo root
    assert bd.steps_for("ncr") == ["ncr"]


def test_unknown_step_is_rejected(capsys):
    with pytest.raises(SystemExit):
        bd.parse_args(["crawl"])


def test_help_points_to_the_data_requirements(capsys):
    with pytest.raises(SystemExit):
        bd.parse_args(["--help"])
    assert "requirements.txt" in capsys.readouterr().out


def test_urls_are_the_working_ones():
    assert bd.RENTS_URL == "https://data.openml.org/datasets/0004/43837/dataset_43837.arff"
    assert bd.PBF_URL == "https://download.bbbike.org/osm/bbbike/NewDelhi/NewDelhi.osm.pbf"


# ---------------------------------------------------------------- step order and commands


def test_all_downloads_then_builds_delhi_then_ncr_then_writes_the_manifest(env):
    assert bd.main(env["argv"]) == 0
    assert env["rec"].events == [("download", bd.PBF_URL), ("download", bd.RENTS_URL), ("run", "delhi"), ("run", "ncr")]
    assert (env["raw"] / bd.PBF_NAME).read_bytes() == PBF_BYTES
    assert (env["raw"] / bd.RENTS_NAME).read_bytes() == ARFF_BYTES
    assert (env["out"] / "manifest.json").is_file()


def test_build_commands_use_this_python_and_the_repo(env):
    bd.main(env["argv"])
    delhi, ncr = env["rec"].runs
    assert delhi["cmd"][0] == ncr["cmd"][0] == sys.executable
    assert delhi["cmd"][1:3] == [str(bd.PIPELINE / "build_delhi_open.py"), "--more"]
    d = delhi["cmd"]
    assert d[d.index("--pbf") + 1] == str(env["raw"] / bd.PBF_NAME)
    assert d[d.index("--rents") + 1] == str(env["raw"] / bd.RENTS_NAME)
    assert d[d.index("--localytics") + 1] == str(bd.ROOT)
    assert d[d.index("--out") + 1] == str(env["out"])
    n = ncr["cmd"]
    assert n[1] == str(bd.PIPELINE / "build_ncr.py")
    assert n[n.index("--localytics") + 1] == str(bd.ROOT)
    assert n[n.index("--data") + 1] == str(env["out"])
    assert ncr["env"]["PYTHONPATH"].split(bd.os.pathsep)[0] == str(bd.PIPELINE)


def test_a_failing_step_stops_the_build_and_is_named(env, capsys):
    env["rec"].fail_step = "delhi"
    assert bd.main(env["argv"]) == 1
    assert ("run", "ncr") not in env["rec"].events
    assert "step 'delhi' failed (exit code 3)" in capsys.readouterr().err
    assert not (env["out"] / "manifest.json").exists()


def test_gurgaon_only_explains_and_never_crawls(env, capsys):
    assert bd.main(["gurgaon", *env["argv"]]) == 0
    assert env["rec"].events == []
    assert "build_city.py" in capsys.readouterr().out


def test_delhi_alone_needs_its_inputs(env, capsys):
    assert bd.main(["delhi", *env["argv"]]) == 1
    assert "step 'delhi' failed" in capsys.readouterr().err
    assert env["rec"].events == []


# ---------------------------------------------------------------- downloads


def seed(env, pbf=PBF_BYTES, arff=ARFF_BYTES, manifest_shas=None):
    env["raw"].mkdir(parents=True, exist_ok=True)
    (env["raw"] / bd.PBF_NAME).write_bytes(pbf)
    (env["raw"] / bd.RENTS_NAME).write_bytes(arff)
    if manifest_shas is not None:
        inputs = {k: {"sha256": v} for k, v in manifest_shas.items()}
        (env["out"] / "manifest.json").write_text(json.dumps({"inputs": inputs}), encoding="utf-8")


def test_download_is_skipped_when_the_checksum_matches_the_last_manifest(env):
    seed(env, manifest_shas={"osm_pbf": sha(PBF_BYTES), "rents": sha(ARFF_BYTES)})
    assert bd.main(["download", *env["argv"]]) == 0
    assert env["rec"].events == []


def test_download_runs_again_when_the_checksum_differs(env):
    seed(env, pbf=b"old extract", manifest_shas={"osm_pbf": sha(PBF_BYTES), "rents": sha(ARFF_BYTES)})
    assert bd.main(["download", *env["argv"]]) == 0
    assert env["rec"].events == [("download", bd.PBF_URL)]
    assert (env["raw"] / bd.PBF_NAME).read_bytes() == PBF_BYTES


def test_download_runs_again_without_a_previous_manifest(env):
    seed(env)
    bd.main(["download", *env["argv"]])
    assert [e[1] for e in env["rec"].events] == [bd.PBF_URL, bd.RENTS_URL]


def test_force_downloads_even_when_the_checksum_matches(env):
    seed(env, manifest_shas={"osm_pbf": sha(PBF_BYTES), "rents": sha(ARFF_BYTES)})
    bd.main(["download", "--force", *env["argv"]])
    assert [e[1] for e in env["rec"].events] == [bd.PBF_URL, bd.RENTS_URL]


def test_local_files_are_used_instead_of_downloading(env, tmp_path):
    pbf, arff = tmp_path / "mine.pbf", tmp_path / "mine.arff"
    pbf.write_bytes(PBF_BYTES)
    arff.write_bytes(ARFF_BYTES)
    assert bd.main([*env["argv"], "--pbf", str(pbf), "--rents", str(arff)]) == 0
    assert env["rec"].events == [("run", "delhi"), ("run", "ncr")]
    d = env["rec"].runs[0]["cmd"]
    assert d[d.index("--pbf") + 1] == str(pbf)
    inputs = json.loads((env["out"] / "manifest.json").read_text())["inputs"]
    assert inputs["osm_pbf"]["source"] == str(pbf.resolve())
    assert inputs["rents"]["sha256"] == sha(ARFF_BYTES)


def test_a_failed_download_says_how_to_continue_by_hand(env, capsys):
    env["rec"].fail_url = bd.RENTS_URL
    assert bd.main(env["argv"]) == 1
    err = capsys.readouterr().err
    assert "step 'download' failed" in err and bd.RENTS_URL in err and "--rents PATH" in err
    assert not (env["raw"] / (bd.RENTS_NAME + ".part")).exists()
    assert ("run", "delhi") not in env["rec"].events


def test_an_html_error_page_is_not_accepted_as_data(env, monkeypatch, capsys):
    monkeypatch.setattr(bd.urllib.request, "urlopen", lambda req, timeout=None: io.BytesIO(b"<html>not found</html>"))
    assert bd.main(["download", *env["argv"]]) == 1
    assert "did not return a valid osm_pbf file" in capsys.readouterr().err


# ---------------------------------------------------------------- manifest


def test_manifest_records_inputs_outputs_commit_and_command(env):
    assert bd.main(env["argv"]) == 0
    m = json.loads((env["out"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["built_at"].endswith("Z")
    assert m["git"] == {"commit": "abc123", "dirty": False}
    assert m["command"] == "python scripts/build_data.py " + " ".join(env["argv"])
    assert m["steps"] == ["download", "delhi", "ncr"]
    pbf = m["inputs"]["osm_pbf"]
    assert pbf["source"] == bd.PBF_URL
    assert (pbf["bytes"], pbf["sha256"]) == (len(PBF_BYTES), sha(PBF_BYTES))
    assert m["inputs"]["rents"]["source"] == bd.RENTS_URL
    assert m["inputs"]["gurgaon.json"]["sha256"] == sha(b"{}")
    assert set(m["outputs"]) == {"delhi.json", "ncr.json", "cities.json"}
    for name, entry in m["outputs"].items():
        data = (env["out"] / name).read_bytes()
        assert entry == {"bytes": len(data), "sha256": sha(data)}
    assert "manifest.json" not in m["outputs"]


def test_a_second_build_skips_the_downloads_recorded_by_the_first(env):
    bd.main(env["argv"])
    env["rec"].events.clear()
    assert bd.main(env["argv"]) == 0
    assert env["rec"].events == [("run", "delhi"), ("run", "ncr")]


def test_download_alone_does_not_write_a_manifest(env):
    bd.main(["download", *env["argv"]])
    assert not (env["out"] / "manifest.json").exists()


def test_manifest_without_git_still_writes(env, monkeypatch):
    monkeypatch.setattr(bd, "git_info", lambda: None)
    bd.main(env["argv"])
    assert json.loads((env["out"] / "manifest.json").read_text())["git"] is None
