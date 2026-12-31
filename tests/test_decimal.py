"""--decimal: comma-decimal files (European style, 1,5 for one and a half) read as numbers."""
import subprocess
import sys
from pathlib import Path

import csv_profiler as p

EU = "id;price\n1;1,5\n2;2,25\n3;\n4;1000,0\n5;1,75\n"


def _write(tmp_path, text):
    f = tmp_path / "eu.csv"
    f.write_text(text, encoding="utf-8")
    return f


def test_comma_decimal_column_is_a_number_column(tmp_path):
    df = p.load(_write(tmp_path, EU), sep=";", decimal=",")
    assert df["price"].dtype.kind == "f"
    assert p.column_types(df)["price"] == ("number", 4)


def test_comma_decimal_outliers_are_found(tmp_path):
    df = p.load(_write(tmp_path, EU), sep=";", decimal=",")
    assert p.outliers(df) == {"price": 1}  # 1000,0 lies far outside the rest


def test_without_decimal_comma_column_stays_text(tmp_path):
    # the old behaviour, kept as the default: "1,5" is not a number with a dot as the decimal mark
    df = p.load(_write(tmp_path, EU), sep=";")
    assert p.column_types(df)["price"][0] == "text"
    assert p.outliers(df) == {}


def test_cli_decimal_option_reports_number_and_outlier(tmp_path):
    f = _write(tmp_path, EU)
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--sep", ";", "--decimal", ",", "--json"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    import json
    out = json.loads(r.stdout)
    assert out["column_types"]["price"]["kind"] == "number"
    assert out["outliers"] == {"price": 1}


def test_cli_decimal_must_be_one_character(tmp_path):
    f = _write(tmp_path, EU)
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--sep", ";", "--decimal", ",,"],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert "--decimal must be a single character" in r.stderr
    assert "Traceback" not in r.stderr


def test_decimal_same_as_separator_is_rejected_not_silently_misread(tmp_path):
    f = _write(tmp_path, "a,b\n1,5,2\n")
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--decimal", ","],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert "--decimal and --sep must be different characters" in r.stderr
    assert "Traceback" not in r.stderr



def test_decimal_comma_with_default_separator_suggests_semicolon(tmp_path):
    f = _write(tmp_path, "a;b\n1,5;2\n")
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--decimal", ","],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert '--sep ";"' in r.stderr
    assert "Traceback" not in r.stderr
