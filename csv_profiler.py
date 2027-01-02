"""Look at a CSV file and report missing values, duplicate rows and outliers."""
import argparse
import csv
import difflib
import io
import json
import os
import re
import sys
import warnings
from collections import Counter
from collections.abc import Hashable, Iterable
from os import PathLike
from typing import Any, TypeVar

import pandas as pd

Source = str | PathLike[str]  # a file name, as a string or a path object
T = TypeVar("T")


def _sep_args(sep: str) -> dict[str, Any]:
    """pandas reads a separator longer than one character as a regex ('||' would split on empty matches), so match it literally."""
    if len(sep) > 1:
        return {"sep": re.escape(sep), "engine": "python"}
    return {"sep": sep}


def _records(f: Iterable[str], sep: str) -> Iterable[list[str]]:
    """The fields of each record in a file read with a longer separator, quote-aware. A line break inside double quotes
    belongs to the field, so a record may span several lines, as csv reads it. Fields keep their quotes."""
    pending = None  # the text of a record still inside an open quote
    first = True
    newline = "\n"  # the line break that ended the previous line; kept inside a quoted field, as the file has it (CRLF stays CRLF)
    for line in f:
        text = line.rstrip("\r\n")
        ending = line[len(text):]
        if first:  # a byte-order mark would hide a leading quote from _scan, so the first field would not be read as quoted
            text = text.lstrip("\ufeff")
            first = False
        pending = text if pending is None else pending + newline + text
        newline = ending
        fields, open_quote = _scan(pending, sep)
        if open_quote:  # the quoted field is not closed yet: the record goes on to the next line
            continue
        yield fields
        pending = None
    if pending is not None:  # a quote never closed: raise as pandas does for a single-character separator, so main() reports it
        raise pd.errors.ParserError("EOF inside string: a quoted field is never closed")


def _header_cells(path: Source, sep: str, encoding: str) -> list[str]:
    """The header row's cells as written in the file. A longer separator is split quote-aware, as in load(), so a quoted
    name holding the separator stays one cell; otherwise pandas splits it in two."""
    if len(sep) > 1:
        with open(path, encoding=encoding, newline="") as f:
            row = next((r for r in _records(f, sep) if not _is_blank_row(r)), [""])
        cells = [_unquote(v) for v in row]
        cells[0] = cells[0].lstrip("\ufeff")  # a byte-order mark is not part of the first header name
        return cells
    first = pd.read_csv(path, encoding=encoding, header=None, nrows=1, dtype=str, keep_default_na=False, **_sep_args(sep))
    return first.iloc[0].tolist()


def _header_names(path: Source, sep: str, encoding: str) -> list[str]:
    """The header names as written in the file. read_csv renames repeats (a, a.1), so read the first row again."""
    return [v for v in _header_cells(path, sep, encoding) if v.strip() != ""]  # blank or whitespace-only header cells are not names


def _blank_header_positions(path: Source, sep: str, encoding: str) -> list[int]:
    """Positions of the blank header cells, counted from the first column. A trailing comma in the header makes one."""
    return [i for i, v in enumerate(_header_cells(path, sep, encoding)) if v.strip() == ""]


def _repeated(names: list[str]) -> list[str]:
    counts = Counter(names)
    return [n for n in dict.fromkeys(names) if counts[n] > 1]


def _spaces_as_blank(df: pd.DataFrame) -> pd.DataFrame:
    """A cell holding only spaces is blank, like an empty one. pandas reads a column with such a cell as text, so make the spaces NaN and, when the rest are numbers, make the column numeric again."""
    for col in df.columns:
        s = df[col]
        if not (s.dtype == object or isinstance(s.dtype, pd.StringDtype)):  # text is object in pandas 2, the str dtype in pandas 3
            continue
        blank = s.notna() & s.astype(str).str.strip().eq("")
        if not blank.any():
            continue
        s = s.mask(blank)
        nums = pd.to_numeric(s, errors="coerce")
        df[col] = nums if (nums.notna() | s.isna()).all() else s
    return df


def _is_blank_row(row: list[str]) -> bool:
    """An empty line, or one holding only spaces or tabs. pandas skips both, so they are not rows here either."""
    return not row or (len(row) == 1 and not row[0].strip())


def _allow_long_fields() -> None:
    """csv rejects a field over 128 KiB by default ("field larger than field limit"), which would crash on a valid file with a long text cell. Raise the limit to the largest C long (csv takes a C long, 32 bits on Windows)."""
    csv.field_size_limit(max(csv.field_size_limit(), 2**31 - 1))


def _split_fields(line: str, sep: str) -> list[str]:
    """Split a line on a longer separator, leaving separators inside double quotes alone. Fields keep their quotes,
    so joining them with sep gives the line back unchanged."""
    return _scan(line, sep)[0]


def _scan(line: str, sep: str) -> tuple[list[str], bool]:
    """The fields of a line, split as _split_fields does, and whether the line ends inside an open quoted field. As in csv,
    a field is quoted only when its first character is a double quote: a quote mark later in a field (12" screen) is text,
    so it must not open a quote that swallows the following rows."""
    fields, cur, quoted, i = [], [], False, 0
    while i < len(line):
        if quoted:
            if line.startswith('""', i):  # an escaped "" inside quotes stays inside the field
                cur.append('""')
                i += 2
                continue
            if line[i] == '"':
                quoted = False  # the closing quote
        elif line[i] == '"' and not cur:  # a quote at the start of a field opens a quoted field
            quoted = True
        elif line.startswith(sep, i):
            fields.append("".join(cur))
            cur = []
            i += len(sep)
            continue
        cur.append(line[i])
        i += 1
    fields.append("".join(cur))
    return fields, quoted


def _field_counts(path: Source, sep: str, encoding: str) -> list[int]:
    """Number of fields on each non-blank line, header line first. Quoted separators count as one field, for any separator."""
    _allow_long_fields()
    with open(path, encoding=encoding, newline="") as f:
        if len(sep) == 1:
            return [len(row) for row in csv.reader(f, delimiter=sep) if not _is_blank_row(row)]
        return [len(row) for row in _records(f, sep) if not _is_blank_row(row)]


def _strip_trailing_blanks(cells: list[str]) -> list[str]:
    """The cells up to the last one that is not blank."""
    end = len(cells)
    while end and not cells[end - 1].strip():
        end -= 1
    return cells[:end]


def _wrong_width_rows(path: Source, sep: str, encoding: str) -> int:
    """Data rows with a different number of fields from the header. pandas silently drops the extra fields of a long row and fills a short row with blanks.
    A row wider than the header whose extra fields are all empty (as in "1,2,") loses nothing, so it is not counted."""
    _allow_long_fields()
    width = None
    slack = 0  # trailing blank header cells (from a trailing comma): load() drops them when no row fills them, so short rows may lack them
    count = 0
    with open(path, encoding=encoding, newline="") as f:
        if len(sep) == 1:
            rows = csv.reader(f, delimiter=sep)
        else:
            rows = ([_unquote(field) for field in fields] for fields in _records(f, sep))
        for row in rows:
            if _is_blank_row(row):
                continue
            if width is None:
                width = len(row)
                slack = len(row) - len(_strip_trailing_blanks(row))
            elif len(row) < width - slack or (len(row) > width and any(cell.strip() for cell in row[width:])):
                count += 1
    return count


UNIT_SEP = "\x1f"  # the separator a longer-than-one-character sep is rewritten to; pandas reads it with normal quoting


def _unquote(field: str) -> str:
    """A field as csv reads it: a leading quote opens it, "" stands for one quote, and the closing quote ends it.
    Any text after the closing quote is kept as it is, so "a"b reads as ab."""
    if not field.startswith('"'):
        return field
    out, i = [], 1
    while i < len(field):
        if field[i] == '"':
            if field.startswith('""', i):
                out.append('"')
                i += 2
                continue
            return "".join(out) + field[i + 1:]  # the closing quote; the rest is plain text
        out.append(field[i])
        i += 1
    return "".join(out)  # the quote was never closed


def _without_long_rows(path: Source, sep: str, encoding: str) -> io.StringIO:
    """The file's text with blank lines and every data row wider than the header left out. pandas keeps a long row
    when it is the first data row (its extra fields are cut off), so such rows are removed here, before pandas reads.
    A longer separator is rewritten as UNIT_SEP, because pandas ignores quotes when the separator is a regex."""
    buf = io.StringIO()
    width = None  # header width, set by the first non-blank line
    _allow_long_fields()
    writer = csv.writer(buf, delimiter=sep if len(sep) == 1 else UNIT_SEP, lineterminator="\n")
    with open(path, encoding=encoding, newline="") as f:
        if len(sep) == 1:
            rows = csv.reader(f, delimiter=sep)
        else:
            rows = ([_unquote(field) for field in fields] for fields in _records(f, sep))
        for row in rows:
            if _is_blank_row(row):
                continue
            if width is None:
                row[0] = row[0].lstrip("\ufeff")  # a byte-order mark is not part of the first header name
                width = len(row)
            elif len(row) > width:
                if any(cell.strip() for cell in row[width:]):
                    continue  # real data beyond the header: left out
                row = row[:width]  # only empty trailing fields, as in "ann,1," under a two-column header: kept
            writer.writerow(row)
    buf.seek(0)
    return buf


def load(path: Source, sep: str = ",", encoding: str = "utf-8", decimal: str = ".") -> pd.DataFrame:
    counts = _field_counts(path, sep, encoding)
    source: Source | io.StringIO = path
    read_sep = sep
    if len(sep) > 1:  # quoted fields may hold the separator, so always rewrite (see _without_long_rows)
        source, read_sep = _without_long_rows(path, sep, encoding), UNIT_SEP
    elif counts and max(counts[1:], default=0) > counts[0]:
        source = _without_long_rows(path, sep, encoding)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", pd.errors.ParserWarning)  # a long row is counted and reported below, not only warned about
        # index_col=False: a row with an extra trailing field must not turn the first column into the index.
        # on_bad_lines="skip": a row with more fields than the header is left out (pandas otherwise raises
        # ParserError when the bad row is not the first one); _without_long_rows removes long rows first, so this is a backstop.
        # decimal: "," reads "1,5" as the number 1.5 (European files); otherwise such a column is text.
        df = pd.read_csv(source, encoding=encoding, index_col=False, on_bad_lines="skip", decimal=decimal, **_sep_args(read_sep))
    df = _spaces_as_blank(df)
    # A blank header cell with no data under it is a stray column (e.g. a trailing comma in the header), not a field:
    # drop it so it is not reported as an all-missing column or counted by --strict. Blank headers with data are kept.
    stray = [i for i in _blank_header_positions(path, sep, encoding) if i < df.shape[1] and df.iloc[:, i].isna().all()]
    if stray:
        df = df.iloc[:, [i for i in range(df.shape[1]) if i not in stray]]
    df.attrs["duplicate_columns"] = _repeated(_header_names(path, sep, encoding))
    df.attrs["wrong_width_rows"] = _wrong_width_rows(path, sep, encoding)
    return df


def duplicate_columns(df: pd.DataFrame) -> list[str]:
    """Header names that appear more than once in the file, in header order. Recorded by load()."""
    return list(df.attrs.get("duplicate_columns", []))


def wrong_width_rows(df: pd.DataFrame) -> int:
    """Data rows whose field count differs from the header's. A property of the file, recorded by load()."""
    return int(df.attrs.get("wrong_width_rows", 0))


def overview(df: pd.DataFrame) -> str:
    """Rows, columns and the type pandas chose for each column."""
    r, c = len(df), len(df.columns)
    return f"{r} row{'' if r == 1 else 's'}, {c} column{'' if c == 1 else 's'}\n" + df.dtypes.to_string()


def _blank_mask(s: pd.Series) -> pd.Series:
    """True for empty cells and cells holding only spaces."""
    return s.isna() | s.astype(str).str.strip().eq("")


def missing_values(df: pd.DataFrame) -> pd.Series:
    """Number of empty cells per column, only for columns that have any."""
    counts = pd.Series({col: int(_blank_mask(df.iloc[:, i]).sum()) for i, col in enumerate(df.columns)}, dtype="int64")
    return counts[counts > 0]


def duplicate_rows(df: pd.DataFrame) -> int:
    """Rows that repeat an earlier row exactly, ignoring id columns ("ID", " Id " count too)."""
    ids = [c for c in df.columns if str(c).strip().lower() == "id"]
    rest = df.drop(columns=ids)
    if rest.columns.empty:  # pandas finds no duplicates in a frame with no columns; here every row is the same blank row
        return max(len(df) - 1, 0)
    return int(rest.duplicated().sum())


def constant_columns(df: pd.DataFrame) -> list[Hashable]:
    """Columns holding a single value (or only blanks), which carry no information."""
    def blank_as_na(s: pd.Series) -> pd.Series:  # " ", "" and empty cells all count as the same blank
        return s.where(~(s.isna() | s.astype(str).str.strip().eq("")))
    return [col for col in df if len(df) and blank_as_na(df[col]).nunique(dropna=False) <= 1]


def outliers(df: pd.DataFrame) -> dict[Hashable, int]:
    """Per numeric column, how many values lie more than 1.5 x IQR outside the quartiles. Infinite values always count."""
    found = {}
    for col in df.select_dtypes("number"):
        s = df[col]
        n = int(s.abs().eq(float("inf")).sum())  # inf always counts, even in a column too short for quartiles
        finite = s[s.abs() < float("inf")]  # NaN drops out here too; inf would make the quartiles NaN
        if s.notna().sum() >= 4 and not finite.empty:  # too few values make the quartiles meaningless
            q1, q3 = finite.quantile([0.25, 0.75])
            spread = 1.5 * (q3 - q1)  # zero when the middle half is one value, so any other value counts
            n += int(((finite < q1 - spread) | (finite > q3 + spread)).sum())
        if n:
            found[col] = n
    return found


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?")


def _iso_dates(vals: pd.Series) -> bool:
    """True when every value is an ISO 8601 date (2024-01-31), optionally with a time. Only this form is read as a date: 01/02/2024 could be either month first or day first."""
    text = vals.astype(str).str.strip()
    return bool(text.str.fullmatch(_ISO_DATE).all() and pd.to_datetime(text, format="ISO8601", errors="coerce", utc=True).notna().all())


_BOOL_SPELLINGS = {"True", "TRUE", "true", "False", "FALSE", "false"}  # the spellings pandas reads as yes/no


def column_types(df: pd.DataFrame) -> dict[Hashable, tuple[str, int]]:
    """Per column, a plain kind (number, yes/no, date, text or empty when it has no values) and how many distinct non-blank values it holds."""
    out = {}
    for col in df.columns:
        s = df[col]
        vals = s.dropna()
        vals = vals[vals.astype(str).str.strip() != ""]
        if not len(vals):  # an all-blank column is read as float64 NaN; it is not a number column
            kind = "empty"
        elif (pd.api.types.is_bool_dtype(s) or vals.map(pd.api.types.is_bool).all()  # blanks make it object dtype
              or vals.isin(_BOOL_SPELLINGS).all()):  # a cell of only spaces stops pandas making it bool; the text is still yes/no
            kind = "yes/no"
        elif pd.api.types.is_numeric_dtype(s):
            kind = "number"
        elif pd.api.types.is_datetime64_any_dtype(s) or _iso_dates(vals):  # read_csv leaves dates as text, so check the text too
            kind = "date"
        else:
            kind = "text"
        out[col] = (kind, int(vals.nunique()))
    return out


def _unknown_columns_message(bad: list[str], df: pd.DataFrame) -> str:
    """Names the unknown columns, suggests the closest real name for each, and lists the file's columns so a typo is easy to fix."""
    names = [str(c) for c in df.columns]
    parts = []
    for name in bad:
        close = difflib.get_close_matches(name, names, n=1)
        parts.append(f"{name!r} (did you mean {close[0]!r}?)" if close else repr(name))
    listing = ", ".join(names) if names else "none"
    return f"unknown column(s): {', '.join(parts)}. Columns in this file: {listing}"


def _pick(df: pd.DataFrame, columns: list[str] | None) -> pd.DataFrame:
    if columns is None:
        return df
    bad = [c for c in columns if c not in df.columns]
    if bad:
        raise SystemExit(_unknown_columns_message(bad, df))
    return df[list(dict.fromkeys(columns))]  # a name asked for twice is still one column


def _head(items: Iterable[T], top: int | None) -> list[T]:
    """First `top` items of a list, or all of them when top is None."""
    seq = list(items)
    return seq if top is None else seq[:top]


def report(df: pd.DataFrame, columns: list[str] | None = None, top: int | None = None) -> str:
    dups = duplicate_columns(df)  # a property of the file, so read before columns are picked
    df = _pick(df, columns)
    dups = [d for d in dups if d in df.columns]
    lines = [overview(df), "", "Data types:"]
    lines += [f"  {col}: {kind}, {n} distinct" for col, (kind, n) in _head(column_types(df).items(), top)] or ["  none"]
    lines += ["", "Missing values:"]
    miss = missing_values(df)
    lines += [f"  {col}: {n}" for col, n in _head(miss.items(), top)] or ["  none"]
    lines += ["", f"Duplicate rows: {duplicate_rows(df)}", "",
              f"Rows with a different field count: {wrong_width_rows(df)}", "",
              f"Duplicate column names: {', '.join(map(str, _head(dups, top))) or 'none'}", "",
              f"Constant columns: {', '.join(map(str, _head(constant_columns(df), top))) or 'none'}",
              "", "Outliers (1.5 x IQR):"]
    out = outliers(df)
    lines += [f"  {col}: {n}" for col, n in _head(out.items(), top)] or ["  none"]
    return "\n".join(lines)


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|])")


def _md(value: object) -> str:
    """A value as text that is safe in a Markdown table cell or list item: markup characters are escaped and line breaks flattened."""
    return _MD_SPECIAL.sub(r"\\\1", " ".join(str(value).splitlines()))


def _md_table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(_md(v) for v in row) + " |" for row in rows]
    return lines


def _md_list(items: list[object]) -> list[str]:
    return [f"- {_md(item)}" for item in items] or ["None."]


def markdown_report(df: pd.DataFrame, columns: list[str] | None = None, top: int | None = None) -> str:
    """The same findings as report(), as Markdown: a heading per section, tables for per-column findings and lists for the rest."""
    d = profile(df, columns, top)
    rows, cols = d["rows"], d["columns"]
    lines = ["# CSV profile", "",
             f"{rows} row{'' if rows == 1 else 's'}, {cols} column{'' if cols == 1 else 's'}", "",
             "## Data types", ""]
    lines += _md_table(["Column", "Pandas type", "Kind", "Distinct values"],
                       [[col, dt, d["column_types"][col]["kind"], d["column_types"][col]["distinct"]]
                        for col, dt in d["dtypes"].items()])
    lines += ["", "## Missing values", ""]
    lines += _md_table(["Column", "Empty cells"], [[col, n] for col, n in d["missing"].items()]) if d["missing"] else ["None."]
    lines += ["", "## Duplicates", "",
              f"- Duplicate rows: {d['duplicate_rows']}",
              f"- Duplicate column names: {', '.join(_md(c) for c in d['duplicate_columns']) or 'none'}",
              "", "## Rows with a different field count", "",
              f"- Rows with a different field count: {d['ragged_rows']}",
              "", "## Constant columns", ""]
    lines += _md_list(d["constant_columns"])
    lines += ["", "## Outliers (1.5 x IQR)", ""]
    lines += _md_table(["Column", "Outliers"], [[col, n] for col, n in d["outliers"].items()]) if d["outliers"] else ["None."]
    return "\n".join(lines) + "\n"


def profile(df: pd.DataFrame, columns: list[str] | None = None, top: int | None = None) -> dict[str, Any]:
    """The same findings as report(), as a dict of plain Python types (JSON-serialisable)."""
    dups = duplicate_columns(df)
    df = _pick(df, columns)
    dups = [d for d in dups if d in df.columns]
    miss = missing_values(df)
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "dtypes": {str(col): str(dt) for col, dt in _head(df.dtypes.items(), top)},
        "missing": {str(col): int(n) for col, n in _head(miss.items(), top)},
        "duplicate_rows": duplicate_rows(df),
        "ragged_rows": wrong_width_rows(df),
        "duplicate_columns": [str(col) for col in _head(dups, top)],
        "constant_columns": [str(col) for col in _head(constant_columns(df), top)],
        "outliers": {str(col): int(n) for col, n in _head(outliers(df).items(), top)},
        "column_types": {str(col): {"kind": kind, "distinct": n} for col, (kind, n) in _head(column_types(df).items(), top)},
    }


def _positive_int(s: str) -> int:
    try:
        n = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a whole number, got {s!r}")
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point (the `csv-profiler` console script, or `python csv_profiler.py`)."""
    # a header the console code page cannot encode must not crash the text report
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="backslashreplace")

    ap = argparse.ArgumentParser(description="Profile a CSV file: missing values, duplicates, outliers.")
    ap.add_argument("file")
    ap.add_argument("--sep", default=",", help="column separator, e.g. ';' or $'\\t'")
    ap.add_argument("--encoding", default="utf-8", help="file encoding, e.g. latin-1 or cp1252")
    ap.add_argument("--decimal", default=".", help="decimal mark in number columns: '.' (the default) or ',' (e.g. 1,5 in European files)")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default=None,
                    help="report format: text (the default), markdown (tables, for docs or issues) or json")
    ap.add_argument("--json", action="store_true", help="same as --format json")
    ap.add_argument("--columns", help="comma-separated columns to profile")
    ap.add_argument("--top", type=_positive_int, default=None, metavar="N", help="list at most N columns in each report section")
    ap.add_argument("--strict", action="store_true", help="exit with status 1 if any missing values, duplicate rows, rows with a different field count or outliers are found (for CI)")
    args = ap.parse_args(argv)
    if args.json:
        if args.format not in (None, "json"):
            ap.error(f"--json cannot be combined with --format {args.format}")
        args.format = "json"
    fmt = args.format or "text"
    wanted = [c for c in (args.columns or "").split(",") if c.strip()]
    if args.columns is not None and not wanted:  # "--columns ','" or "--columns ''" would otherwise profile every column silently
        ap.error("--columns must name at least one column, e.g. --columns id,name")
    if args.sep == "\\t":  # a typed backslash-t means a tab
        args.sep = "\t"
    if args.sep == "":  # pandas rejects an empty separator with a confusing ValueError; say so up front
        ap.error("--sep must not be empty")
    if "\n" in args.sep or "\r" in args.sep:  # pandas refuses a line terminator as separator; say so in plain words
        ap.error("--sep must not be a line break (\\n or \\r)")
    if len(args.decimal) != 1:  # pandas accepts exactly one decimal character
        ap.error(f"--decimal must be a single character, got {args.decimal!r}")
    if args.decimal == args.sep:  # "1,5" cannot be split into fields and read as a number at the same time
        hint = ' (European files use ";" as the separator: add --sep ";")' if args.decimal == "," else ""
        ap.error("--decimal and --sep must be different characters" + hint)
    if os.path.isdir(args.file):  # on Windows, opening a folder fails with "Permission denied"; say what is wrong
        sys.exit(f"cannot read {args.file}: it is a folder, not a CSV file")
    if not os.path.exists(args.file):  # otherwise the OSError text is "[Errno 2] No such file or directory: ..."
        sys.exit(f"cannot read {args.file}: no such file. Check the path and the folder you run the command from.")
    try:
        df = load(args.file, args.sep, args.encoding, args.decimal)
    except UnicodeDecodeError:  # a ValueError, so it must come first: the bytes are not in this encoding
        sys.exit(f"cannot read {args.file}: it is not valid {args.encoding} text. Pass the file's encoding with --encoding, "
                 "e.g. cp1252 for a file saved by Excel on Windows, or latin-1.")
    except pd.errors.EmptyDataError:  # a ValueError, so it must come before the generic one: no text, or no header line
        sys.exit(f"cannot read {args.file}: the file is empty or has no header row")
    except pd.errors.ParserError as e:  # a ValueError: pandas' own wording is "Error tokenizing data. C error: ..."
        if "EOF inside string" in str(e):  # a quote mark opens a field that is never closed
            sys.exit(f"cannot read {args.file}: a quoted field is never closed. Look for a \" that has no matching \" after it.")
        sys.exit(f"cannot read {args.file}: {e}")
    except (OSError, ValueError, LookupError, csv.Error) as e:  # ValueError: malformed; LookupError: unknown encoding name; csv.Error: a line csv cannot split
        sys.exit(f"cannot read {args.file}: {e}")
    if args.sep == "," and len(df.columns) == 1 and any(ch in str(df.columns[0]) for ch in ";\t"):
        # a semicolon or tab file read with the default comma gives one column; say so on stderr (stdout may be JSON)
        print("hint: the file has one column, but its header contains ';' or a tab. "
              "If the file is separated by those, add --sep ';' (or --sep \"\\t\").", file=sys.stderr)
    # a name matches the header exactly ("  ID " stays as written), else with the spaces around it trimmed ("a, b")
    cols = [c if c in df.columns else c.strip() for c in wanted] or None
    if fmt == "json":
        print(json.dumps(profile(df, cols, args.top), indent=2))
    elif fmt == "markdown":
        print(markdown_report(df, cols, args.top))
    else:
        print(report(df, cols, args.top))
    if args.strict:
        p = profile(df, cols)
        if p["missing"] or p["duplicate_rows"] or p["ragged_rows"] or p["outliers"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
