"""Missing, empty and blank-only files get one plain sentence on stderr and exit status 1, never a traceback."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "csv_profiler.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_missing_file_says_no_such_file(tmp_path):
    missing = tmp_path / "nope.csv"
    r = run(missing)
    assert r.returncode == 1
    assert r.stderr.startswith(f"cannot read {missing}: no such file.")
    assert "Errno" not in r.stderr and "Traceback" not in r.stderr


def test_empty_file_says_it_has_no_header_row(tmp_path):
    f = tmp_path / "empty.csv"
    f.write_text("")
    r = run(f)
    assert r.returncode == 1
    assert r.stderr == f"cannot read {f}: the file is empty or has no header row\n"
    assert "No columns to parse" not in r.stderr and "Traceback" not in r.stderr


def test_blank_only_file_says_it_has_no_header_row(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("\n\n   \n")
    r = run(f)
    assert r.returncode == 1
    assert r.stderr == f"cannot read {f}: the file is empty or has no header row\n"
    assert "Traceback" not in r.stderr
