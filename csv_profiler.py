"""Look at a CSV file and report missing values, duplicate rows and outliers."""
import re
import sys
from collections import Counter

import pandas as pd


def _sep_args(sep):
    """pandas reads a separator longer than one character as a regex ('||' would split on empty matches), so match it literally."""
    if len(sep) > 1:
        return {"sep": re.escape(sep), "engine": "python"}
    return {"sep": sep}


def _header_names(path, sep, encoding):
    """The header names as written in the file. read_csv renames repeats (a, a.1), so read the first row again."""
    first = pd.read_csv(path, encoding=encoding, header=None, nrows=1, dtype=str, keep_default_na=False, **_sep_args(sep))
    return [v for v in first.iloc[0].tolist() if v.strip() != ""]  # blank or whitespace-only header cells are not names


def _repeated(names):
    counts = Counter(names)
    return [n for n in dict.fromkeys(names) if counts[n] > 1]


def _spaces_as_blank(df):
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


def load(path, sep=",", encoding="utf-8"):
    df = pd.read_csv(path, encoding=encoding, index_col=False, **_sep_args(sep))  # index_col=False: a row with an extra trailing field must not turn the first column into the index
    df = _spaces_as_blank(df)
    df.attrs["duplicate_columns"] = _repeated(_header_names(path, sep, encoding))
    return df


def duplicate_columns(df):
    """Header names that appear more than once in the file, in header order. Recorded by load()."""
    return list(df.attrs.get("duplicate_columns", []))


def overview(df):
    """Rows, columns and the type pandas chose for each column."""
    r, c = len(df), len(df.columns)
    return f"{r} row{'' if r == 1 else 's'}, {c} column{'' if c == 1 else 's'}\n" + df.dtypes.to_string()


def _blank_mask(s):
    """True for empty cells and cells holding only spaces."""
    return s.isna() | s.astype(str).str.strip().eq("")


def missing_values(df):
    """Number of empty cells per column, only for columns that have any."""
    counts = pd.Series({col: int(_blank_mask(df.iloc[:, i]).sum()) for i, col in enumerate(df.columns)}, dtype="int64")
    return counts[counts > 0]


def duplicate_rows(df):
    """Rows that repeat an earlier row exactly, ignoring id columns ("ID", " Id " count too)."""
    ids = [c for c in df.columns if str(c).strip().lower() == "id"]
    rest = df.drop(columns=ids)
    if rest.columns.empty:  # pandas finds no duplicates in a frame with no columns; here every row is the same blank row
        return max(len(df) - 1, 0)
    return int(rest.duplicated().sum())


def constant_columns(df):
    """Columns holding a single value (or only blanks), which carry no information."""
    def blank_as_na(s):  # " ", "" and empty cells all count as the same blank
        return s.where(~(s.isna() | s.astype(str).str.strip().eq("")))
    return [col for col in df if len(df) and blank_as_na(df[col]).nunique(dropna=False) <= 1]


def outliers(df):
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


def column_types(df):
    """Per column, a plain kind (number, yes/no, date, text or empty when it has no values) and how many distinct non-blank values it holds."""
    out = {}
    for col in df.columns:
        s = df[col]
        vals = s.dropna()
        vals = vals[vals.astype(str).str.strip() != ""]
        if not len(vals):  # an all-blank column is read as float64 NaN; it is not a number column
            kind = "empty"
        elif pd.api.types.is_bool_dtype(s) or vals.map(pd.api.types.is_bool).all():  # blanks make it object dtype
            kind = "yes/no"
        elif pd.api.types.is_numeric_dtype(s):
            kind = "number"
        elif pd.api.types.is_datetime64_any_dtype(s):
            kind = "date"
        else:
            kind = "text"
        out[col] = (kind, int(vals.nunique()))
    return out


def _pick(df, columns):
    if columns is None:
        return df
    bad = [c for c in columns if c not in df.columns]
    if bad:
        raise SystemExit(f"unknown column(s): {', '.join(bad)}")
    return df[list(dict.fromkeys(columns))]  # a name asked for twice is still one column


def _head(items, top):
    """First `top` items of a list, or all of them when top is None."""
    items = list(items)
    return items if top is None else items[:top]


def report(df, columns=None, top=None):
    dups = duplicate_columns(df)  # a property of the file, so read before columns are picked
    df = _pick(df, columns)
    dups = [d for d in dups if d in df.columns]
    lines = [overview(df), "", "Data types:"]
    lines += [f"  {col}: {kind}, {n} distinct" for col, (kind, n) in _head(column_types(df).items(), top)] or ["  none"]
    lines += ["", "Missing values:"]
    miss = missing_values(df)
    lines += [f"  {col}: {n}" for col, n in _head(miss.items(), top)] or ["  none"]
    lines += ["", f"Duplicate rows: {duplicate_rows(df)}", "",
              f"Duplicate column names: {', '.join(map(str, _head(dups, top))) or 'none'}", "",
              f"Constant columns: {', '.join(map(str, _head(constant_columns(df), top))) or 'none'}",
              "", "Outliers (1.5 x IQR):"]
    out = outliers(df)
    lines += [f"  {col}: {n}" for col, n in _head(out.items(), top)] or ["  none"]
    return "\n".join(lines)


def profile(df, columns=None, top=None):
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
        "duplicate_columns": [str(col) for col in _head(dups, top)],
        "constant_columns": [str(col) for col in _head(constant_columns(df), top)],
        "outliers": {str(col): int(n) for col, n in _head(outliers(df).items(), top)},
        "column_types": {str(col): {"kind": kind, "distinct": n} for col, (kind, n) in _head(column_types(df).items(), top)},
    }


def _positive_int(s):
    import argparse
    try:
        n = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a whole number, got {s!r}")
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main(argv=None):
    """Command-line entry point (the `csv-profiler` console script, or `python csv_profiler.py`)."""
    import argparse
    import json
    sys.stdout.reconfigure(errors="backslashreplace")  # a header the console code page cannot encode must not crash the text report

    ap = argparse.ArgumentParser(description="Profile a CSV file: missing values, duplicates, outliers.")
    ap.add_argument("file")
    ap.add_argument("--sep", default=",", help="column separator, e.g. ';' or $'\\t'")
    ap.add_argument("--encoding", default="utf-8", help="file encoding, e.g. latin-1 or cp1252")
    ap.add_argument("--json", action="store_true", help="output JSON instead of text report")
    ap.add_argument("--columns", help="comma-separated columns to profile")
    ap.add_argument("--top", type=_positive_int, default=None, metavar="N", help="list at most N columns in each report section")
    ap.add_argument("--strict", action="store_true", help="exit with status 1 if any missing values, duplicate rows or outliers are found (for CI)")
    args = ap.parse_args(argv)
    wanted = [c for c in (args.columns or "").split(",") if c.strip()]
    if args.sep == "\\t":  # a typed backslash-t means a tab
        args.sep = "\t"
    if args.sep == "":  # pandas rejects an empty separator with a confusing ValueError; say so up front
        ap.error("--sep must not be empty")
    try:
        df = load(args.file, args.sep, args.encoding)
    except (OSError, ValueError, LookupError) as e:  # ValueError: empty/malformed/wrong encoding; LookupError: unknown encoding name
        sys.exit(f"cannot read {args.file}: {e}")
    # a name matches the header exactly ("  ID " stays as written), else with the spaces around it trimmed ("a, b")
    cols = [c if c in df.columns else c.strip() for c in wanted] or None
    if args.json:
        print(json.dumps(profile(df, cols, args.top), indent=2))
    else:
        print(report(df, cols, args.top))
    if args.strict:
        p = profile(df, cols)
        if p["missing"] or p["duplicate_rows"] or p["outliers"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())