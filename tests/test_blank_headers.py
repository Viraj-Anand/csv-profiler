import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "csv_profiler.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_blank_header_is_reported_as_unnamed(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("a,,b\n1,2,3\n4,5,6\n")
    r = run(f)
    assert r.returncode == 0, r.stderr
    assert "2 rows, 3 columns" in r.stdout
    assert "Unnamed: 1" in r.stdout


def test_unnamed_column_can_be_selected_with_columns(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("a,,b\n1,2,3\n4,5,6\n")
    r = run(f, "--columns", "Unnamed: 1")
    assert r.returncode == 0, r.stderr
    assert "2 rows, 1 column" in r.stdout
    assert "Unnamed: 1" in r.stdout
