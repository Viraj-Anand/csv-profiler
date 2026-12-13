"""Look at a CSV file and report missing values, duplicate rows and outliers."""
import pandas as pd


def load(path, sep=","):
    return pd.read_csv(path, sep=sep)


def overview(df):
    """Rows, columns and the type pandas chose for each column."""
    return f"{len(df)} rows, {len(df.columns)} columns\n" + df.dtypes.to_string()


def missing_values(df):
    """Number of empty cells per column, only for columns that have any."""
    counts = df.isna().sum()
    return counts[counts > 0]


def duplicate_rows(df):
    """Rows that repeat an earlier row exactly (ignoring the id column if there is one)."""
    return int(df.drop(columns="id", errors="ignore").duplicated().sum())


def constant_columns(df):
    """Columns holding a single value (or only blanks), which carry no information."""
    return [col for col in df if df[col].nunique(dropna=False) <= 1]


def outliers(df):
    """Per numeric column, how many values lie more than 1.5 x IQR outside the quartiles."""
    found = {}
    for col in df.select_dtypes("number"):
        q1, q3 = df[col].quantile([0.25, 0.75])
        spread = 1.5 * (q3 - q1)
        n = int(((df[col] < q1 - spread) | (df[col] > q3 + spread)).sum())
        if n:
            found[col] = n
    return found


def report(df):
    lines = [overview(df), "", "Missing values:"]
    miss = missing_values(df)
    lines += [f"  {col}: {n}" for col, n in miss.items()] or ["  none"]
    lines += ["", f"Duplicate rows: {duplicate_rows(df)}", "", f"Constant columns: {', '.join(constant_columns(df)) or 'none'}",
              "", "Outliers (1.5 x IQR):"]
    out = outliers(df)
    lines += [f"  {col}: {n}" for col, n in out.items()] or ["  none"]
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Profile a CSV file: missing values, duplicates, outliers.")
    ap.add_argument("file")
    ap.add_argument("--sep", default=",", help="column separator, e.g. ';' or $'\\t'")
    args = ap.parse_args()
    try:
        df = load(args.file, args.sep)
    except (OSError, ValueError) as e:  # ValueError covers empty, malformed and non-UTF-8 files
        sys.exit(f"cannot read {args.file}: {e}")
    print(report(df))
