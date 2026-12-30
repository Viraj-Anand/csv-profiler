import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import csv_profiler  # noqa: E402

SCRIPT = ROOT / "csv_profiler.py"


def make_df():
    # a: one outlier (100); b: one missing cell; c: constant; rows 1 and 2 are identical
    return pd.DataFrame({
        "a": [1, 2, 2, 3, 4, 100],
        "b": ["x", "y", "y", "z", None, "w"],
        "c": ["k"] * 6,
    })


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def test_profile_exact():
    df = make_df()
    assert csv_profiler.profile(df) == {
        "rows": 6,
        "columns": 3,
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
        "missing": {"b": 1},
        "duplicate_rows": 1,
        "ragged_rows": 0,
        "duplicate_columns": [],
        "constant_columns": ["c"],
        "outliers": {"a": 1},
        "column_types": {
            "a": {"kind": "number", "distinct": 5},
            "b": {"kind": "text", "distinct": 4},
            "c": {"kind": "text", "distinct": 1},
        },
    }


def test_profile_column_types_match_report_section():
    df = make_df()
    text = csv_profiler.report(df)
    section = text.split("Data types:")[1].split("Missing values:")[0]
    for col, info in csv_profiler.profile(df)["column_types"].items():
        assert f"  {col}: {info['kind']}, {info['distinct']} distinct" in section


def test_profile_is_json_serialisable_with_plain_types():
    p = csv_profiler.profile(make_df())
    assert json.loads(json.dumps(p)) == p
    assert type(p["rows"]) is int and type(p["duplicate_rows"]) is int
    assert all(type(v) is int for v in p["missing"].values())
    assert all(type(v) is int for v in p["outliers"].values())


def test_cli_json(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f, "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["rows"] == 6


def test_cli_text_unchanged(tmp_path):
    f = tmp_path / "d.csv"
    make_df().to_csv(f, index=False)
    r = run(f)
    assert r.returncode == 0, r.stderr
    assert "Missing values:" in r.stdout
    assert r.stdout == csv_profiler.report(csv_profiler.load(f)) + "\n"


def test_strict_exit_codes(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,x\n2,\n")
    ok = tmp_path / "ok.csv"
    ok.write_text("a,b\n1,x\n2,y\n")
    assert run(bad, "--strict").returncode == 1
    assert run(bad).returncode == 0
    assert run(ok, "--strict").returncode == 0
