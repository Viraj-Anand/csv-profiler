"""A quoted field may hold a longer-than-one-character separator; such a row must be read whole, not split or dropped."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import csv_profiler  # noqa: E402


def write(tmp_path, text, name="f.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8", newline="")
    return p


def test_quoted_field_containing_multichar_separator_is_kept_whole(tmp_path):
    p = write(tmp_path, 'id||note\n1||"a||b"\n2||c\n')
    df = csv_profiler.load(p, sep="||")
    assert list(df["note"]) == ["a||b", "c"]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_quoted_header_name_with_multichar_separator_is_one_name(tmp_path):
    # The header names "a||b" twice. Split on every "||" it would read as "a and b" and report a false duplicate.
    p = write(tmp_path, '"a||b"||"a||b"\n1||2\n')
    df = csv_profiler.load(p, sep="||")
    assert list(df.columns) == ["a||b", "a||b.1"]
    assert csv_profiler.duplicate_columns(df) == ["a||b"]


def test_quoted_field_spanning_lines_with_multichar_separator_is_one_row(tmp_path):
    # The quoted "x||<newline>y" runs over two lines. Read line by line, the "||" on the first line would start a false row.
    p = write(tmp_path, 'a||b\n"x||\ny"||1\n"z"||2\n')
    df = csv_profiler.load(p, sep="||")
    assert list(df["a"]) == ["x||\ny", "z"]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_crlf_inside_quoted_field_keeps_crlf_like_single_char_separator(tmp_path):
    # A CRLF inside a quoted field is part of the value. The "||" path must keep it as CRLF, as the ";" path does.
    multi = write(tmp_path, 'a||b\r\n"x\r\ny"||1\r\n', name="multi.csv")
    single = write(tmp_path, 'a;b\r\n"x\r\ny";1\r\n', name="single.csv")
    assert list(csv_profiler.load(multi, sep="||")["a"]) == list(csv_profiler.load(single, sep=";")["a"]) == ["x\r\ny"]


def test_stray_quote_inside_unquoted_field_does_not_swallow_following_rows(tmp_path):
    # A " later in a field (12" screen) is plain text, as in csv. Counting it as an opening quote would merge every row after it.
    p = write(tmp_path, 'item||size\nmonitor||12" screen\nlamp||3\ndesk||4\n')
    df = csv_profiler.load(p, sep="||")
    assert len(df) == 3
    assert list(df["size"]) == ['12" screen', "3", "4"]
    assert csv_profiler.wrong_width_rows(df) == 0


def test_quoted_field_with_multichar_separator_and_long_row_is_still_dropped(tmp_path):
    # The quoted row is the right width, so only the genuinely long row 3||4||5 is left out.
    p = write(tmp_path, 'a||b\n"x||y"||2\n3||4||5\n')
    df = csv_profiler.load(p, sep="||")
    assert list(df["a"]) == ["x||y"]
    assert csv_profiler.wrong_width_rows(df) == 1


def test_text_after_closing_quote_is_read_as_csv_reads_it(tmp_path):
    # csv reads "a"b as ab and ""x as x. The multi-character path must give the same values as the single-character one.
    p = write(tmp_path, 'k||v\n1||"a"b\n2||""x\n')
    df = csv_profiler.load(p, sep="||")
    assert list(df["v"]) == ["ab", "x"]


def test_unclosed_quote_with_multichar_separator_is_an_error_not_one_merged_cell(tmp_path):
    # The same file with "," raises; with "||" the rest of the file must not silently become one cell.
    p = write(tmp_path, 'a||b\n1||"x\n2||3\n4||5\n')
    with pytest.raises(pd.errors.ParserError, match="EOF inside string"):
        csv_profiler.load(p, sep="||")


def test_byte_order_mark_does_not_hide_a_quoted_first_name(tmp_path):
    # Excel writes a UTF-8 byte-order mark first. It must not stop the leading quote from opening a quoted field,
    # or the separator inside "a||b" splits the name in two and the quotes stay in the column name.
    p = tmp_path / "f.csv"
    p.write_bytes('\ufeff"a||b"||c\n1||2\n'.encode("utf-8"))
    df = csv_profiler.load(p, sep="||")
    assert list(df.columns) == ["a||b", "c"]
    assert csv_profiler.wrong_width_rows(df) == 0
