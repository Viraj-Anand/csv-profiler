import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import csv_profiler as p

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "customers.csv"


def test_missing_values_only_lists_columns_with_gaps():
    df = pd.DataFrame({"a": [1, None, 3], "b": ["x", "y", "z"]})
    assert p.missing_values(df).to_dict() == {"a": 1}


def test_duplicates_ignore_the_id_column():
    df = pd.DataFrame({"id": [1, 2, 3], "v": ["a", "a", "b"]})
    assert p.duplicate_rows(df) == 1
    assert p.duplicate_rows(pd.DataFrame({"v": ["a", "b"]})) == 0


def test_duplicate_rows_when_the_only_column_is_an_id(tmp_path):
    f = tmp_path / "ids.csv"
    f.write_text("id\n1\n1\n2\n")  # ignoring the id, every row is the same empty row: rows 2 and 3 repeat row 1
    assert p.duplicate_rows(p.load(f)) == 2
    assert p.duplicate_rows(pd.DataFrame({"id": []})) == 0


def test_duplicate_rows_ignores_id_whatever_its_case():
    assert p.duplicate_rows(pd.DataFrame({" ID ": [1, 2], "v": ["a", "a"]})) == 1
    assert p.duplicate_rows(pd.DataFrame({0: [1, 1], 1: ["a", "a"]})) == 1  # int column names
    assert p.duplicate_rows(pd.DataFrame({"idea": [1, 2], "v": ["a", "a"]})) == 0  # not an id


def test_outliers_flag_extreme_values_only():
    df = pd.DataFrame({"x": [10, 11, 12, 11, 10, 500], "name": list("abcdef")})
    assert p.outliers(df) == {"x": 1}
    assert p.outliers(pd.DataFrame({"x": [1, 2, 3, 4]})) == {}


def test_sample_file_has_the_planted_problems():
    df = p.load(SAMPLE)
    assert p.missing_values(df).to_dict() == {"age": 1, "city": 1, "monthly_spend": 2}
    assert p.duplicate_rows(df) == 2
    assert p.outliers(df) == {"age": 1, "monthly_spend": 2}


def test_cli_exits_with_a_message_on_bad_input(tmp_path):
    import subprocess

    empty = tmp_path / "empty.csv"
    empty.write_text("")
    binary = tmp_path / "binary.csv"
    binary.write_bytes(b"\xff\xfe\x00\x81bad")
    for args in ([], [str(tmp_path / "nope.csv")], [str(empty)], [str(binary)]):  # a ragged file is reported, not rejected: see test_ragged_rows.py
        r = subprocess.run([sys.executable, str(SAMPLE.parent.parent / "csv_profiler.py"), *args], capture_output=True, text=True)
        assert r.returncode != 0 and r.stderr and "Traceback" not in r.stderr


def test_report_covers_every_section_for_the_sample_file():
    text = p.report(p.load(SAMPLE))
    for part in ("rows,", "Missing values:", "Duplicate rows: 2", "Outliers (1.5 x IQR):"):
        assert part in text
    assert "none" not in text.split("Duplicate rows")[0].split("Missing values:")[1]


def test_load_reads_semicolon_files_with_sep(tmp_path):
    f = tmp_path / "semi.csv"
    f.write_text("a;b\n1;x\n2;y\n")
    df = p.load(f, sep=";")
    assert list(df.columns) == ["a", "b"]
    assert len(df) == 2


def test_multi_character_separator_is_literal_not_a_regex(tmp_path):
    f = tmp_path / "pipes.csv"
    f.write_text("a||b\n1||x\n2||y\n")  # pandas used to read "||" as a regex and split into garbage columns
    df = p.load(f, sep="||")
    assert list(df.columns) == ["a", "b"]
    assert df["a"].tolist() == [1, 2]
    assert p.duplicate_columns(df) == []


def test_cli_accepts_sep_before_or_after_the_file(tmp_path):
    import subprocess

    f = tmp_path / "semi.csv"
    f.write_text("a;b\n1;x\n2;y\n")
    for args in ([str(f), "--sep", ";"], ["--sep", ";", str(f)], ["--sep=;", str(f)]):
        r = subprocess.run([sys.executable, str(SAMPLE.parent.parent / "csv_profiler.py"), *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert r.stdout.startswith("2 rows, 2 columns")


def test_constant_columns_flags_single_value_columns():
    df = pd.DataFrame({"a": [1, 2], "same": ["x", "x"], "blank": [None, None]})
    assert p.constant_columns(df) == ["same", "blank"]
    assert p.constant_columns(p.load(SAMPLE)) == []


def test_constant_columns_counts_all_blank_cells_as_one_value(tmp_path):
    f = tmp_path / "blanks.csv"
    f.write_text("a,b,c\n , ,x\n,  ,x\n")  # a and b hold only blanks (space, empty, spaces); c has one value
    assert p.constant_columns(p.load(f)) == ["a", "b", "c"]


def test_report_and_profile_handle_integer_column_names():
    df = pd.DataFrame([[1, 7, "a"], [2, 7, "b"]])  # labels 0, 1, 2; column 1 is constant
    assert "Constant columns: 1" in p.report(df)
    assert p.profile(df)["constant_columns"] == ["1"]


def test_encoding_option_reads_latin1_and_rejects_unknown_names(tmp_path):
    import subprocess
    f = tmp_path / "l1.csv"
    f.write_bytes("name,n\ncaf\u00e9,1\n".encode("latin-1"))
    assert p.load(f, encoding="latin-1")["name"][0] == "caf\u00e9"
    script = str(SAMPLE.parent.parent / "csv_profiler.py")
    ok = subprocess.run([sys.executable, script, str(f), "--encoding", "latin-1"], capture_output=True, text=True)
    assert ok.returncode == 0
    bad = subprocess.run([sys.executable, script, str(f), "--encoding", "nope"], capture_output=True, text=True)
    assert bad.returncode == 1 and "cannot read" in bad.stderr and "Traceback" not in bad.stderr


def test_outliers_count_infinite_values_without_hiding_the_column():
    df = pd.DataFrame({"x": [1, 2, 3, 4, float("inf")], "y": [1, 2, 3, 4, float("-inf")]})
    assert p.outliers(df) == {"x": 1, "y": 1}  # used to report nothing, with a numpy warning


def test_outliers_count_infinite_values_in_short_columns():
    # too few values for quartiles, so only the infinite values can count; they were silently dropped before
    df = pd.DataFrame({"x": [1, 2, float("inf")], "y": [float("inf"), float("nan"), float("nan")]})
    assert p.outliers(df) == {"x": 1, "y": 1}


def test_outliers_flag_values_when_the_middle_half_is_one_value():
    # Q1 == Q3 (IQR is 0), so 100 lies outside the quartiles and must still be reported
    df = pd.DataFrame({"x": [1, 1, 1, 1, 1, 1, 1, 1, 1, 100]})
    assert p.outliers(df) == {"x": 1}


def test_outliers_skip_tiny_nan_and_constant_columns():
    df = pd.DataFrame({"nan": [float("nan")] * 6, "few": [1, 2, 100, None, None, None], "flat": [5] * 6,
                       "ok": [1, 2, 3, 4, 5, 1000]})
    assert p.outliers(df) == {"ok": 1}


def test_columns_subset_and_unknown():
    df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
    assert p.profile(df, ["a"])["columns"] == 1
    with pytest.raises(SystemExit, match="unknown column"):
        p.profile(df, ["a", "zz"])


def test_unknown_column_error_suggests_the_close_name_and_lists_the_file_columns():
    df = pd.DataFrame({"customer_name": ["a"], "age": [1]})
    with pytest.raises(SystemExit) as e:
        p.profile(df, ["custmer_name", "zzz"])
    msg = str(e.value)
    assert msg.startswith("unknown column(s): 'custmer_name' (did you mean 'customer_name'?), 'zzz'.")
    assert "Columns in this file: customer_name, age" in msg


def test_cli_unknown_column_is_one_plain_line_with_the_file_columns(tmp_path):
    import subprocess
    f = tmp_path / "c.csv"
    f.write_text("id,name\n1,ann\n")
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--columns", "nmae"],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert r.stderr == ("unknown column(s): 'nmae' (did you mean 'name'?). "
                        "Columns in this file: id, name\n")
    assert "Traceback" not in r.stderr


def test_whitespace_only_cells_count_as_missing():
    df = pd.DataFrame({"a": ["x", "  ", ""], "b": [1, 2, 3]})
    assert p.missing_values(df).to_dict() == {"a": 2}


def test_cli_accepts_backslash_t_separator_and_spaced_columns(tmp_path):
    import subprocess
    f = tmp_path / "d.tsv"
    f.write_text("a\tb\tc\n1\t2\t3\n")
    out = subprocess.run([sys.executable, p.__file__, str(f), "--sep", "\\t", "--columns", "a, b"],
                         capture_output=True, text=True)
    assert out.returncode == 0 and "1 row, 2 columns" in out.stdout, out.stderr + out.stdout


def test_cli_typed_backslash_t_is_tab_and_empty_column_names_ignored(tmp_path):
    import subprocess
    f = tmp_path / "t.tsv"
    f.write_text("a\tb\n1\t2\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--sep", "\\t", "--columns", "a,,b"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "unknown column" not in r.stderr


def test_cli_columns_match_padded_header_names_exactly(tmp_path):
    import json
    import subprocess
    f = tmp_path / "pad.csv"
    f.write_text(" ID ,v\n1,a\n2,b\n")  # the header really has spaces around "ID"
    script = str(Path(p.__file__))
    r = subprocess.run([sys.executable, script, str(f), "--columns", " ID ", "--json"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert list(json.loads(r.stdout)["dtypes"]) == [" ID "]
    r = subprocess.run([sys.executable, script, str(f), "--columns", "v, v"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr  # spaces after a comma are still trimmed
    assert "2 rows, 1 column\n" in r.stdout  # a name asked for twice is one column, not a crash


def test_duplicate_column_names_are_read_from_the_header(tmp_path):
    import json
    import subprocess
    f = tmp_path / "dup.csv"
    f.write_text("a,b,a,,,a,\n1,2,3,4,5,6,7\n")  # a repeats three times; the blank header cells are not names
    df = p.load(f)
    assert p.duplicate_columns(df) == ["a"]  # read_csv renamed the repeats to a.1, a.2
    assert "Duplicate column names: a\n" in p.report(df)
    assert p.profile(df)["duplicate_columns"] == ["a"]
    assert p.duplicate_columns(p.load(SAMPLE)) == []
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--json"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["duplicate_columns"] == ["a"]


def test_duplicate_column_names_ignore_whitespace_only_headers(tmp_path):
    f = tmp_path / "ws.csv"
    f.write_text("a, ,a, \n1,2,3,4\n")  # the two space-only header cells are blank, not a repeated name
    df = p.load(f)
    assert p.duplicate_columns(df) == ["a"]


def test_duplicate_column_names_respect_columns_option(tmp_path):
    import json
    import subprocess
    f = tmp_path / "dupcols.csv"
    f.write_text("a,a,b\n1,2,3\n")
    df = p.load(f)
    assert p.profile(df, ["b"])["duplicate_columns"] == []  # a is repeated, but not selected
    assert "Duplicate column names: none\n" in p.report(df, ["b"])
    assert p.profile(df, ["a"])["duplicate_columns"] == ["a"]  # selected, so it is reported
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--columns", "b", "--json"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["duplicate_columns"] == []


def test_duplicate_column_names_none_for_the_sample_file():
    text = p.report(p.load(SAMPLE))
    assert "Duplicate column names: none\n" in text
    assert p.profile(p.load(SAMPLE))["duplicate_columns"] == []


def test_constant_columns_empty_frame():
    assert p.constant_columns(pd.DataFrame({"a": [], "b": []})) == []


def test_column_types_summarises_each_column():
    df = pd.DataFrame({"n": [1, 2, None], "flag": [True, False, True],
                       "day": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-02"]),
                       "t": ["a", " ", "a"]})
    assert p.column_types(df) == {"n": ("number", 2), "flag": ("yes/no", 2), "day": ("date", 2), "t": ("text", 1)}


def test_iso_date_text_column_is_date(tmp_path):
    f = tmp_path / "when.csv"
    f.write_text("when,n\n2024-01-01,1\n2024-02-29,2\n2024-01-01,3\n", encoding="utf-8")
    assert p.column_types(p.load(f))["when"] == ("date", 2)


def test_iso_date_with_time_is_date(tmp_path):
    f = tmp_path / "stamps.csv"
    f.write_text("at\n2024-01-31T10:30:00\n2024-01-31 09:00\n2024-01-31T10:30:00Z\n", encoding="utf-8")
    assert p.column_types(p.load(f))["at"] == ("date", 3)


def test_text_that_only_looks_like_a_date_stays_text(tmp_path):
    f = tmp_path / "bad.csv"
    # 2024-02-30 does not exist; 01/02/2024 is ambiguous; the last column mixes in a non-date
    f.write_text("impossible,slashes,mixed\n2024-02-30,2024/01/01,2024-01-01\n2024-01-05,01/02/2024,hello\n", encoding="utf-8")
    kinds = {c: k for c, (k, _) in p.column_types(p.load(f)).items()}
    assert kinds == {"impossible": "text", "slashes": "text", "mixed": "text"}


def test_column_types_all_blank_column_is_empty_not_number(tmp_path):
    f = tmp_path / "blank.csv"
    f.write_text("a,b\n1,\n2,\n", encoding="utf-8")
    df = p.load(f)
    assert p.column_types(df) == {"a": ("number", 2), "b": ("empty", 0)}
    assert "  b: empty, 0 distinct" in p.report(df)


def test_space_only_cell_does_not_turn_a_number_column_into_text(tmp_path):
    f = tmp_path / "sp.csv"
    f.write_text("n,id\n1,a\n , b\n2,c\n3,d\n4,e\n100,f\n")  # the blank cell in n is a space, not empty
    df = p.load(f)
    assert p.column_types(df)["n"] == ("number", 5)  # pandas made n text, so 100 was never checked
    assert p.outliers(df) == {"n": 1}
    assert p.missing_values(df).to_dict() == {"n": 1}


def test_yes_no_column_with_blank_cells_is_still_yes_no(tmp_path):
    f = tmp_path / "flags.csv"
    f.write_text("flag,n\nTrue,1\n,2\nFalse,\n")  # the blank cells make pandas read "flag" as object dtype
    assert p.column_types(p.load(f)) == {"flag": ("yes/no", 2), "n": ("number", 2)}


def test_report_has_data_types_section_per_column():
    text = p.report(pd.DataFrame({"n": [1, 2], "t": ["x", "y"]}))
    section = text.split("Data types:")[1].split("Missing values:")[0]
    assert "n: number, 2 distinct" in section and "t: text, 2 distinct" in section
    assert "Data types:\n  n: number" in text


def _section_lines(text, header):
    """Indented lines under a report section header, up to the first unindented line."""
    lines = text.split("\n")
    body = lines[lines.index(header) + 1:]
    out = []
    for line in body:
        if not line.startswith("  "):
            break
        out.append(line)
    return out


def test_report_and_profile_top_limits_each_section_only():
    df = p.load(SAMPLE)  # 5 columns; 3 with gaps; 2 with outliers
    text = p.report(df, top=1)
    assert text.startswith("15 rows, 5 columns\n")
    assert len(_section_lines(text, "Data types:")) == 1
    assert len(_section_lines(text, "Missing values:")) == 1
    assert len(_section_lines(text, "Outliers (1.5 x IQR):")) == 1
    assert "Duplicate rows: 2" in text and "Constant columns: none" in text
    d = p.profile(df, top=1)
    assert d["rows"] == 15 and d["columns"] == 5
    assert len(d["dtypes"]) == len(d["column_types"]) == 1
    assert len(d["missing"]) == len(d["outliers"]) == 1
    assert d["duplicate_rows"] == 2


def test_top_none_leaves_output_unchanged():
    df = p.load(SAMPLE)
    assert p.report(df, top=None) == p.report(df)
    assert p.profile(df, top=None) == p.profile(df)
    assert len(_section_lines(p.report(df), "Data types:")) == 5
    assert len(_section_lines(p.report(df), "Missing values:")) == 3


def test_cli_top_limits_output_and_rejects_zero(tmp_path):
    import subprocess
    script = str(Path(p.__file__))
    ok = subprocess.run([sys.executable, script, str(SAMPLE), "--top", "1"], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert len(_section_lines(ok.stdout, "Data types:")) == 1
    bad = subprocess.run([sys.executable, script, str(SAMPLE), "--top", "0"], capture_output=True, text=True)
    assert bad.returncode == 2 and "must be at least 1" in bad.stderr and "Traceback" not in bad.stderr


def test_header_only_csv_profiles_without_error(tmp_path):
    f = tmp_path / "hdr.csv"
    f.write_text("a,b\n")
    df = p.load(f)
    assert len(df) == 0 and list(df.columns) == ["a", "b"]
    d = p.profile(df)
    assert d["rows"] == 0 and d["columns"] == 2
    assert d["missing"] == {} and d["outliers"] == {} and d["constant_columns"] == []
    assert d["duplicate_rows"] == 0
    assert "0 rows, 2 columns" in p.report(df)


def test_rows_with_an_extra_trailing_field_do_not_shift_the_columns(tmp_path):
    # pandas treated the first column as the index here, so every value moved one column left
    f = tmp_path / "trail.csv"
    f.write_text("name,score\nann,1,\nbob,2,\n")
    df = p.load(f)
    assert list(df.columns) == ["name", "score"]
    assert df["name"].tolist() == ["ann", "bob"]
    assert df["score"].tolist() == [1, 2]


def test_cli_text_report_survives_unencodable_column_names(tmp_path):
    import os
    import subprocess
    f = tmp_path / "u.csv"
    f.write_text("\u540d\u524d,n\nx,1\ny,2\n", encoding="utf-8")  # the CJK header cannot be encoded in ascii/cp1252
    env = {**os.environ, "PYTHONIOENCODING": "ascii"}
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f)], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
    assert "2 rows, 2 columns" in r.stdout
    assert "\\u540d\\u524d" in r.stdout  # escaped, not crashed


def test_cli_says_when_the_path_is_a_folder(tmp_path):
    import subprocess
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1, r.stderr
    assert "it is a folder, not a CSV file" in r.stderr
    assert "Traceback" not in r.stderr


def test_cli_rejects_empty_separator_without_traceback(tmp_path):
    import subprocess
    f = tmp_path / "d.csv"
    f.write_text("a,b\n1,2\n")
    r = subprocess.run([sys.executable, str(Path(p.__file__)), str(f), "--sep", ""], capture_output=True, text=True)
    assert r.returncode == 2, r.stderr
    assert "--sep must not be empty" in r.stderr
    assert "Traceback" not in r.stderr


def test_cli_says_which_encoding_to_pass_when_the_file_is_not_utf8(tmp_path):
    import subprocess
    f = tmp_path / "excel.csv"
    f.write_bytes("name,city\ncaf\u00e9,Z\u00fcrich\n".encode("cp1252"))  # the way Excel on Windows often saves
    script = str(Path(p.__file__))
    r = subprocess.run([sys.executable, script, str(f)], capture_output=True, text=True)
    assert r.returncode == 1, r.stdout
    assert "not valid utf-8 text" in r.stderr and "--encoding" in r.stderr and "cp1252" in r.stderr
    assert "Traceback" not in r.stderr and "codec" not in r.stderr  # the raw codec message is not shown
    ok = subprocess.run([sys.executable, script, str(f), "--encoding", "cp1252"], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
