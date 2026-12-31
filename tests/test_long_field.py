"""A quoted cell longer than csv's default 128 KiB limit: profiled, not a traceback."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "csv_profiler.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_field_over_default_csv_limit_is_profiled(tmp_path):
    p = tmp_path / "long.csv"
    p.write_text('a,b\n"' + "x" * 200000 + '",2\n', encoding="utf-8")
    r = run(p)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
    assert "1 row, 2 columns" in r.stdout


def test_long_field_in_later_row_is_profiled(tmp_path):
    p = tmp_path / "long2.csv"
    p.write_text('a,b\n1,2\n3,"' + "y" * 150000 + '"\n', encoding="utf-8")
    r = run(p)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
    assert "2 rows, 2 columns" in r.stdout
