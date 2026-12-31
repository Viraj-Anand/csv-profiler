"""A semicolon file read with the default comma gets a hint on stderr, and only then."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "csv_profiler.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_semicolon_file_without_sep_gets_a_hint(tmp_path):
    f = tmp_path / "semi.csv"
    f.write_text("a;b\n1;2\n3;4\n")
    r = run(f)
    assert r.returncode == 0
    assert "hint: the file has one column" in r.stderr
    assert "--sep ';'" in r.stderr


def test_no_hint_when_sep_is_given(tmp_path):
    f = tmp_path / "semi.csv"
    f.write_text("a;b\n1;2\n3;4\n")
    r = run(f, "--sep", ";")
    assert r.returncode == 0
    assert "hint" not in r.stderr


def test_no_hint_for_normal_comma_file(tmp_path):
    f = tmp_path / "comma.csv"
    f.write_text("a,b\n1,2\n")
    r = run(f)
    assert r.returncode == 0
    assert "hint" not in r.stderr


def test_hint_does_not_pollute_json_stdout(tmp_path):
    import json
    f = tmp_path / "semi.csv"
    f.write_text("a;b\n1;2\n3;4\n")
    r = run(f, "--json")
    assert r.returncode == 0
    json.loads(r.stdout)  # stdout must still be pure JSON
    assert "hint" in r.stderr
