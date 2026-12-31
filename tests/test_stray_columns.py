import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "csv_profiler.py"
sys.path.insert(0, str(ROOT))
import csv_profiler as p


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_trailing_comma_header_adds_no_column(tmp_path):
    f = tmp_path / "trail.csv"
    f.write_text("id,name,\n1,a,\n2,b,\n")
    df = p.load(f)
    assert list(df.columns) == ["id", "name"]
    assert df.shape == (2, 2)


def test_trailing_comma_is_not_reported_as_missing(tmp_path):
    f = tmp_path / "trail.csv"
    f.write_text("id,name,\n1,a,\n2,b,\n")
    r = run(f)
    assert r.returncode == 0, r.stderr
    assert "Unnamed" not in r.stdout


def test_trailing_comma_file_passes_strict(tmp_path):
    f = tmp_path / "trail.csv"
    f.write_text("id,name,\n1,a,\n2,b,\n")
    assert run(f, "--strict").returncode == 0


def test_blank_header_with_data_is_kept(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("id,,name,\n1,x,a,\n2,y,b,\n")
    df = p.load(f)
    assert list(df.columns) == ["id", "Unnamed: 1", "name"]
    assert df["Unnamed: 1"].tolist() == ["x", "y"]


def test_blank_header_with_partial_data_is_kept(tmp_path):
    f = tmp_path / "partial.csv"
    f.write_text("id,,name,\n1,x,a,\n2,,b,\n")
    df = p.load(f)
    assert "Unnamed: 1" in df.columns


def test_gitignore_lists_venv():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert ".venv/" in lines


def test_gitignore_lists_build_artifacts():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    for pattern in ("build/", "dist/", "*.egg-info/"):
        assert pattern in lines
