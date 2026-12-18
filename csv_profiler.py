"""Look at a CSV file and report missing values, duplicate rows and outliers."""
import pandas as pd


def load(path, sep=",", encoding="utf-8"):
    return pd.read_csv(path, sep=sep, encoding=encoding)


def overview(df):
    """Rows, columns and the type pandas chose for each column."""
    return f"{len(df)} rows, {len(df.columns)} columns\n" + df.dtypes.to_string()


def missing_values(df):
    """Number of empty cells per column, only for columns that have any."""
    counts = (df.isna() | df.astype(str).apply(lambda c: c.str.strip().eq(""))).sum()
    return counts[counts > 0]


def duplicate_rows(df):
    """Rows that repeat an earlier row exactly, ignoring id columns ("ID", " Id " count too)."""
    ids = [c for c in df.columns if str(c).strip().lower() == "id"]
    return int(df.drop(columns=ids).duplicated().sum())


def constant_columns(df):
    """Columns holding a single value (or only blanks), which carry no information."""
    return [col for col in df if len(df) and df[col].nunique(dropna=False) <= 1]


def outliers(df):
    """Per numeric column, how many values lie more than 1.5 x IQR outside the quartiles."""
    found = {}
    for col in df.select_dtypes("number"):
        if df[col].notna().sum() < 4:
            continue
        q1, q3 = df[col].quantile([0.25, 0.75])
        if not q3 > q1:
            continue
        spread = 1.5 * (q3 - q1)
        n = int(((df[col] < q1 - spread) | (df[col] > q3 + spread)).sum())
        if n:
            found[col] = n
    return found


def column_types(df):
    """Per column, a plain kind (number, yes/no, date or text) and how many distinct non-blank values it holds."""
    out = {}
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_bool_dtype(s):
            kind = "yes/no"
        elif pd.api.types.is_numeric_dtype(s):
            kind = "number"
        elif pd.api.types.is_datetime64_any_dtype(s):
            kind = "date"
        else:
            kind = "text"
        vals = s.dropna()
        vals = vals[vals.astype(str).str.strip() != ""]
        out[col] = (kind, int(vals.nunique()))
    return out


def _pick(df, columns):
    if columns is None:
        return df
    bad = [c for c in columns if c not in df.columns]
    if bad:
        raise SystemExit(f"unknown column(s): {', '.join(bad)}")
    return df[columns]


def report(df, columns=None):
    df = _pick(df, columns)
    lines = [overview(df), "", "Data types:"]
    lines += [f"  {col}: {kind}, {n} distinct" for col, (kind, n) in column_types(df).items()] or ["  none"]
    lines += ["", "Missing values:"]
    miss = missing_values(df)
    lines += [f"  {col}: {n}" for col, n in miss.items()] or ["  none"]
    lines += ["", f"Duplicate rows: {duplicate_rows(df)}", "", f"Constant columns: {', '.join(map(str, constant_columns(df))) or 'none'}",
              "", "Outliers (1.5 x IQR):"]
    out = outliers(df)
    lines += [f"  {col}: {n}" for col, n in out.items()] or ["  none"]
    return "\n".join(lines)


def profile(df, columns=None):
    """The same findings as report(), as a dict of plain Python types (JSON-serialisable)."""
    df = _pick(df, columns)
    miss = missing_values(df)
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "dtypes": {str(col): str(dt) for col, dt in df.dtypes.items()},
        "missing": {str(col): int(n) for col, n in miss.items()},
        "duplicate_rows": duplicate_rows(df),
        "constant_columns": [str(col) for col in constant_columns(df)],
        "outliers": {str(col): int(n) for col, n in outliers(df).items()},
        "column_types": {str(col): {"kind": kind, "distinct": n} for col, (kind, n) in column_types(df).items()},
    }


if __name__ == "__main__":
    import argparse
    import json
    import sys

    ap = argparse.ArgumentParser(description="Profile a CSV file: missing values, duplicates, outliers.")
    ap.add_argument("file")
    ap.add_argument("--sep", default=",", help="column separator, e.g. ';' or $'\\t'")
    ap.add_argument("--encoding", default="utf-8", help="file encoding, e.g. latin-1 or cp1252")
    ap.add_argument("--json", action="store_true", help="output JSON instead of text report")
    ap.add_argument("--columns", help="comma-separated columns to profile")
    args = ap.parse_args()
    cols = [c.strip() for c in (args.columns or "").split(",") if c.strip()] or None
    if args.sep == "\\t":  # a typed backslash-t means a tab
        args.sep = "\t"
    try:
        df = load(args.file, args.sep, args.encoding)
    except (OSError, ValueError, LookupError) as e:  # ValueError: empty/malformed/wrong encoding; LookupError: unknown encoding name
        sys.exit(f"cannot read {args.file}: {e}")
    if args.json:
        print(json.dumps(profile(df, cols), indent=2))
    else:
        print(report(df, cols))