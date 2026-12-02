"""Look at a CSV file and report missing values, duplicate rows and outliers."""
import pandas as pd


def load(path):
    return pd.read_csv(path)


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
