"""A yes/no column stays yes/no when a blank cell holds only spaces, the same as when the cell is empty."""
import csv_profiler as p


def _write(tmp_path, text):
    f = tmp_path / "flags.csv"
    f.write_text(text, encoding="utf-8")
    return f


def test_yes_no_with_space_only_cell_is_yes_no(tmp_path):
    # "  " reads as text, so pandas does not make the column bool; the cell is still blank
    df = p.load(_write(tmp_path, "flag,n\nTrue,1\n  ,2\nFalse,3\n"))
    assert p.column_types(df)["flag"] == ("yes/no", 2)


def test_yes_no_with_space_only_cell_matches_empty_cell(tmp_path):
    spaces = p.load(_write(tmp_path, "flag,n\nTrue,1\n  ,2\nFalse,3\n"))
    empty = p.load(_write(tmp_path, "flag,n\nTrue,1\n,2\nFalse,3\n"))
    assert p.column_types(spaces) == p.column_types(empty)


def test_padded_or_mixed_text_is_still_text(tmp_path):
    # " True" with a leading space and "maybe" are not yes/no values, so the column stays text
    df = p.load(_write(tmp_path, "flag,n\n True,1\n  ,2\nFalse,3\n"))
    assert p.column_types(df)["flag"] == ("text", 2)
    df = p.load(_write(tmp_path, "flag,n\nTrue,1\n  ,2\nmaybe,3\n"))
    assert p.column_types(df)["flag"] == ("text", 2)
