"""Rows whose field count differs from the header: counted and reported, not silently dropped by pandas."""
import json
import subprocess
import sys
import warnings
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import csv_profiler  # noqa: E402

SCRIPT = ROOT / "csv_profiler.py"


def write(tmp_path, text, name="f.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8", newline="")
    return p


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_clean_file_has_no_ragged_rows(tmp_path):
    p = write(tmp_path, "a,b\n1,2\n3,4\n")
    assert csv_profiler.wrong_width_rows(csv_profiler.load(p)) == 0


def test_long_row_is_counted_and_reported(tmp_path):
    p = write(tmp_path, "a,b\n1,2\n3,4,5\n6,7\n")
    df = csv_profiler.load(p)
    assert csv_profiler.wrong_width_rows(df) == 1
    assert "Rows with a different field count: 1" in csv_profiler.report(df)
    assert csv_profiler.profile(df)["ragged_rows"] == 1


def test_long_row_in_middle_is_skipped_not_fatal(tmp_path):
    # pandas raises ParserError for this layout unless the long row is skipped
    p = write(tmp_path, "a,b\n1,2\n3,4,5\n6,7\n")
    df = csv_profiler.load(p)
    assert df["a"].tolist() == [1, 6]


def test_long_first_data_row_is_skipped(tmp_path):
    # pandas keeps a long row when it is the first data row and cuts off its extra field; it must be left out
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    df = csv_profiler.load(p)
    assert df["a"].tolist() == [4]
    assert df["b"].tolist() == [5]
    assert csv_profiler.wrong_width_rows(df) == 1


def test_long_first_data_row_multi_character_separator(tmp_path):
    p = write(tmp_path, "a||b\n1||2||3\n4||5\n")
    df = csv_profiler.load(p, sep="||")
    assert df["a"].tolist() == [4]
    assert csv_profiler.wrong_width_rows(df) == 1


def test_long_first_row_with_quoted_separator_is_skipped(tmp_path):
    # the quoted comma is one field, so the first row is not long and must be kept
    p = write(tmp_path, 'a,b\n"x, y",2\n3,4,5\n6,7\n')
    df = csv_profiler.load(p)
    assert df["a"].tolist() == ["x, y", "6"]  # the column holds text, so 6 is text too
    assert csv_profiler.wrong_width_rows(df) == 1


def test_trailing_empty_field_is_kept_and_not_counted(tmp_path):
    # "1,2," has an empty extra field: load() keeps the row, so nothing is lost and it is not a wrong-width row
    p = write(tmp_path, "a,b\n1,2,\n3,4\n")
    df = csv_profiler.load(p)
    assert df["a"].tolist() == [1, 3]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_trailing_empty_field_multi_character_separator(tmp_path):
    p = write(tmp_path, 'a||b\n1||2||""\n3||4\n')
    df = csv_profiler.load(p, sep="||")
    assert df["a"].tolist() == [1, 3]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_short_row_is_counted(tmp_path):
    p = write(tmp_path, "a,b,c\n1,2,3\n4,5\n")
    assert csv_profiler.wrong_width_rows(csv_profiler.load(p)) == 1


def test_rows_without_trailing_comma_are_not_counted_under_stray_header(tmp_path):
    # "id,name," has a stray blank column that load() drops, so rows of two fields are correct
    p = write(tmp_path, "id,name,\n1,a\n2,b\n")
    df = csv_profiler.load(p)
    assert list(df.columns) == ["id", "name"]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_really_short_row_under_stray_header_is_counted(tmp_path):
    p = write(tmp_path, "id,name,\n1\n2,b\n")
    assert csv_profiler.wrong_width_rows(csv_profiler.load(p)) == 1


def test_trailing_comma_header_multi_character_separator(tmp_path):
    p = write(tmp_path, "id||name||\n1||a\n2||b\n")
    df = csv_profiler.load(p, sep="||")
    assert list(df.columns) == ["id", "name"]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_quoted_comma_is_one_field(tmp_path):
    # "x, y" is a single field, so this row matches the two-column header
    p = write(tmp_path, 'a,b\n1,"x, y"\n2,z\n')
    assert csv_profiler.wrong_width_rows(csv_profiler.load(p)) == 0


def test_blank_lines_are_not_counted(tmp_path):
    p = write(tmp_path, "a,b\n1,2\n\n3,4\n")
    assert csv_profiler.wrong_width_rows(csv_profiler.load(p)) == 0


@pytest.mark.parametrize("blank", ["   ", "\t", " \t "])
def test_whitespace_only_line_is_not_a_row(tmp_path, blank):
    # pandas skips a line of spaces or tabs; it must not be reported as a row of the wrong width
    p = write(tmp_path, f"a,b\n1,2\n{blank}\n3,4\n")
    df = csv_profiler.load(p)
    assert len(df) == 2
    assert csv_profiler.wrong_width_rows(df) == 0


def test_whitespace_only_line_multi_character_separator(tmp_path):
    p = write(tmp_path, "a||b\n1||2\n   \n3||4\n")
    df = csv_profiler.load(p, sep="||")
    assert len(df) == 2
    assert csv_profiler.wrong_width_rows(df) == 0


def test_strict_passes_with_trailing_whitespace_line(tmp_path):
    # a trailing line of spaces is common in exported files and must not fail a CI gate
    p = write(tmp_path, "a,b\n1,2\n3,4\n5,6\n7,8\n   \n")
    assert run(p, "--strict").returncode == 0


def test_multi_character_separator(tmp_path):
    p = write(tmp_path, "a||b\n1||2\n3||4||5\n")
    df = csv_profiler.load(p, sep="||")
    assert csv_profiler.wrong_width_rows(df) == 1


def test_load_emits_no_pandas_warning(tmp_path):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        csv_profiler.load(p)
    assert not [w for w in caught if issubclass(w.category, pd.errors.ParserWarning)]


def test_cli_text_reports_count_and_no_stderr(tmp_path):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    r = run(p)
    assert r.returncode == 0
    assert "Rows with a different field count: 1" in r.stdout
    assert r.stderr == ""


def test_cli_json_has_ragged_rows_key(tmp_path):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    r = run(p, "--json")
    assert json.loads(r.stdout)["ragged_rows"] == 1


def test_cli_markdown_has_ragged_rows_line(tmp_path):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    r = run(p, "--format", "markdown")
    assert "## Rows with a different field count" in r.stdout
    assert "- Rows with a different field count: 1" in r.stdout


def test_strict_fails_on_ragged_rows_alone(tmp_path):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")  # no missing values, duplicates or outliers
    assert run(p, "--strict").returncode == 1


def test_strict_passes_on_clean_file(tmp_path):
    p = write(tmp_path, "a,b\n1,2\n3,4\n5,6\n7,8\n")
    assert run(p, "--strict").returncode == 0


@pytest.mark.parametrize("columns", ["a", "b"])
def test_columns_filter_does_not_hide_ragged_count(tmp_path, columns):
    p = write(tmp_path, "a,b\n1,2,3\n4,5\n")
    df = csv_profiler.load(p)
    assert csv_profiler.profile(df, [columns])["ragged_rows"] == 1
