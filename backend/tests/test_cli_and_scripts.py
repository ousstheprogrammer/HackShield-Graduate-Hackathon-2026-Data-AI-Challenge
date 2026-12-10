import json
import subprocess
import sys

from app.config import REPO_ROOT
from scripts.vehide_inspect import inspect


def test_cli_dataset_runs_and_prints_all_cases():
    out = subprocess.run([sys.executable, "-m", "app.cli", "dataset"], cwd=REPO_ROOT / "backend", capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    for cid in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        assert cid in out.stdout
    assert "COVERED" in out.stdout and "NOT_COVERED" in out.stdout


def test_cli_sample_json_validates():
    out = subprocess.run([sys.executable, "-m", "app.cli", "sample", "--json"], cwd=REPO_ROOT / "backend", capture_output=True, text=True, timeout=120)
    assert json.loads(out.stdout)["decision"]["decision"] == "covered"


def test_vehide_inspect_handles_missing_dir_and_via_json(tmp_path):
    assert "error" in inspect(tmp_path / "nope")
    (tmp_path / "img1.jpg").write_bytes(b"x")
    (tmp_path / "annos.json").write_text(json.dumps({"img1.jpg": {"regions": {"0": {"region_attributes": {"damage": "dent"}}}}}), encoding="utf-8")
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    r = inspect(tmp_path)
    assert r["n_images"] == 1 and r["annotations"]["annos.json"]["region_attribute_keys"] == {"damage": 1}
    assert "error" in r["annotations"]["bad.json"]
