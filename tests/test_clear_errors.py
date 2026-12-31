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


def test_line_break_separator_is_rejected_in_plain_words(tmp_path):
    f = tmp_path / "ok.csv"
    f.write_text("a,b\n1,2\n")
    for sep in ("\n", "\r"):
        r = run(f, "--sep", sep)
        assert r.returncode == 2, sep
        assert "--sep must not be a line break" in r.stderr
        assert "line terminator" not in r.stderr and "Traceback" not in r.stderr


def test_blank_only_file_says_it_has_no_header_row(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("\n\n   \n")
    r = run(f)
    assert r.returncode == 1
    assert r.stderr == f"cannot read {f}: the file is empty or has no header row\n"
    assert "Traceback" not in r.stderr


def test_columns_with_no_names_is_an_error_not_a_silent_full_report(tmp_path):
    f = tmp_path / "ok.csv"
    f.write_text("a,b\n1,2\n")
    for value in ("", ",", " , "):
        r = run(f, "--columns", value)
        assert r.returncode == 2, repr(value)
        assert "--columns must name at least one column" in r.stderr
        assert r.stdout == "", repr(value)


def test_unclosed_quote_says_the_quoted_field_is_never_closed(tmp_path):
    f = tmp_path / "unclosed.csv"
    f.write_text('a,b\n1,"x\n2,3\n4,5\n')
    r = run(f)
    assert r.returncode == 1
    assert r.stderr.startswith(f"cannot read {f}: a quoted field is never closed.")
    assert "C error" not in r.stderr and "Traceback" not in r.stderr
