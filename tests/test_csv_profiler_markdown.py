import inspect
import json
import subprocess
import sys
import typing
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import csv_profiler  # noqa: E402

SCRIPT = ROOT / "csv_profiler.py"
SAMPLE = ROOT / "sample_data" / "customers.csv"


def make_df():
    # same frame as test_csv_profiler_json.make_df: a has an outlier, b a missing cell, c is constant
    return pd.DataFrame({
        "a": [1, 2, 2, 3, 4, 100],
        "b": ["x", "y", "y", "z", None, "w"],
        "c": ["k"] * 6,
    })


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_markdown_has_title_and_every_section():
    md = csv_profiler.markdown_report(make_df())
    assert md.startswith("# CSV profile\n")
    for heading in ["## Data types", "## Missing values", "## Duplicates",
                    "## Constant columns", "## Outliers (1.5 x IQR)"]:
        assert heading in md
    assert md.endswith("\n")


def test_markdown_tables_match_profile():
    df = make_df()
    md = csv_profiler.markdown_report(df)
    assert "| Column | Empty cells |" in md
    assert "| b | 1 |" in md
    assert "| a | 1 |" in md  # one outlier in column a
    assert "- Duplicate rows: 1" in md
    assert "| c | text | text | 1 |" not in md  # kind is not repeated as the pandas dtype
    # the pandas dtype depends on the version (object on pandas 2, str on pandas 3), so use the frame's own dtype
    assert f"| c | {df['c'].dtype} | text | 1 |" in md
    assert "- c" in md  # constant column listed


def test_markdown_counts_match_text_report():
    df = make_df()
    p = csv_profiler.profile(df)
    md = csv_profiler.markdown_report(df)
    assert f"{p['rows']} rows, {p['columns']} columns" in md
    for col, n in p["missing"].items():
        assert f"| {col} | {n} |" in md


def test_markdown_says_none_for_empty_sections():
    df = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": ["p", "q", "r", "s", "t"]})
    md = csv_profiler.markdown_report(df)
    assert "## Missing values\n\nNone." in md
    assert "## Outliers (1.5 x IQR)\n\nNone." in md
    assert "## Constant columns\n\nNone." in md
    assert "Duplicate column names: none" in md


def test_markdown_escapes_pipes_and_markup_in_names():
    df = pd.DataFrame({"a|b": [1, None], "*x*": ["p", "q"]})
    md = csv_profiler.markdown_report(df)
    assert "| a\\|b |" in md
    assert "\\*x\\*" in md
    # unescaped pipes would add cells: a row has 3 pipes in the 2-cell missing table, 5 in the 4-cell types table
    rows = [line for line in md.splitlines() if line.startswith("| a\\|b")]
    assert len(rows) == 2
    assert sorted(line.replace("\\|", "").count("|") for line in rows) == [3, 5]


def test_markdown_flattens_line_breaks_in_values():
    df = pd.DataFrame({"first\nline": [1, None]})
    md = csv_profiler.markdown_report(df)
    assert "| first line |" in md


def test_markdown_respects_columns_and_top():
    md = csv_profiler.markdown_report(make_df(), columns=["a", "b"], top=1)
    assert "| c |" not in md
    assert "| a |" in md
    # top=1 keeps only the first column of each list: b is absent from the data-types table
    # (it still appears once in the missing-values table, which is also limited to the first item)
    assert md.count("| b |") == 1


def test_markdown_lists_duplicate_header_names(tmp_path):
    f = tmp_path / "dup.csv"
    f.write_text("a,a,b\n1,2,3\n4,5,6\n")
    md = csv_profiler.markdown_report(csv_profiler.load(f))
    assert "Duplicate column names: a" in md


def test_cli_format_markdown_matches_function(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f, "--format", "markdown")
    assert r.returncode == 0, r.stderr
    assert r.stdout == csv_profiler.markdown_report(csv_profiler.load(f)) + "\n"


def test_cli_format_markdown_sample_file():
    r = run(SAMPLE, "--format", "markdown", "--top", "2")
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("# CSV profile\n")


def test_cli_format_text_is_default(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    assert run(f, "--format", "text").stdout == run(f).stdout


def test_cli_format_json_same_as_json_flag(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    assert run(f, "--format", "json").stdout == run(f, "--json").stdout
    assert json.loads(run(f, "--format", "json").stdout)["rows"] == 6


def test_json_flag_with_matching_format_is_allowed(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f, "--json", "--format", "json")
    assert r.returncode == 0, r.stderr


def test_json_flag_conflicts_with_other_format(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f, "--json", "--format", "markdown")
    assert r.returncode == 2
    assert "--json cannot be combined with --format markdown" in r.stderr


def test_format_rejects_unknown_value(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f, "--format", "html")
    assert r.returncode == 2
    assert "invalid choice" in r.stderr


def test_strict_still_works_with_markdown(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,x\n2,\n")
    r = run(bad, "--format", "markdown", "--strict")
    assert r.returncode == 1
    assert "## Missing values" in r.stdout


PUBLIC = [
    csv_profiler.load, csv_profiler.duplicate_columns, csv_profiler.overview,
    csv_profiler.missing_values, csv_profiler.duplicate_rows, csv_profiler.constant_columns,
    csv_profiler.outliers, csv_profiler.column_types, csv_profiler.report,
    csv_profiler.markdown_report, csv_profiler.profile, csv_profiler.main,
]


@pytest.mark.parametrize("func", PUBLIC, ids=lambda f: f.__name__)
def test_public_functions_have_type_hints(func):
    sig = inspect.signature(func)
    for name, param in sig.parameters.items():
        assert param.annotation is not inspect.Parameter.empty, f"{func.__name__}({name}) has no type hint"
    assert sig.return_annotation is not inspect.Signature.empty, f"{func.__name__} has no return type hint"


def test_type_hints_resolve():
    for func in PUBLIC:
        typing.get_type_hints(func)  # raises if a hint names something undefined
