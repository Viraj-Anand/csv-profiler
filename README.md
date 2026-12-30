# csv-profiler

[![tests](https://github.com/Viraj-Anand/csv-profiler/actions/workflows/tests.yml/badge.svg)](https://github.com/Viraj-Anand/csv-profiler/actions/workflows/tests.yml)

A small script that looks at a CSV file and tells you about its problems: missing values, duplicate rows and outliers. Plain pandas, no other dependencies.

## Use

```
pip install .
csv-profiler sample_data/customers.csv
```

`pip install .` (run from this folder) installs the `csv-profiler` command. You can also run the script directly without installing: `pip install -r requirements.txt` then `python csv_profiler.py sample_data/customers.csv`.

For a file split by semicolons or tabs, add `--sep ';'` (or `--sep $'\t'`), before or after the file name. Add `--encoding latin-1` (or `cp1252`, etc.) for files that are not UTF-8. Add `--format markdown` to get the same findings as Markdown (a heading per section, tables for per-column results), ready to paste into an issue or a doc. `--format json` gives JSON for scripts, and `--format text` (the default) gives the plain report; `--json` is a shorthand for `--format json`. Add `--top N` to list at most N columns in each section of the report (or of the JSON); the row and column counts stay the same. Add `--strict` to exit with status 1 when any missing values, duplicate rows or outliers are found, so it can gate a CI job.

`sample_data/customers.csv` is a made-up file with problems planted on purpose. Output:

```
15 rows, 5 columns
id                 int64
name                 str
age              float64
city                 str
monthly_spend    float64

Data types:
  id: number, 15 distinct
  name: text, 13 distinct
  age: number, 11 distinct
  city: text, 3 distinct
  monthly_spend: number, 11 distinct

Missing values:
  age: 1
  city: 1
  monthly_spend: 2

Duplicate rows: 2

Duplicate column names: none

Constant columns: none

Outliers (1.5 x IQR):
  age: 1
  monthly_spend: 2
```

Markdown output for `sample_data/customers.csv` (`--format markdown --top 2`), abridged:

```
# CSV profile

15 rows, 5 columns

## Missing values

| Column | Empty cells |
| --- | --- |
| age | 1 |
| city | 1 |
```

## How it works

- **Data types:** each column's kind (number, yes/no, date or text) and how many distinct non-blank values it holds.
- **Missing values:** empty cells per column.
- **Duplicates:** rows that repeat an earlier row exactly. An `id` column is ignored, since ids are unique by design.
- **Duplicate column names:** header names that appear more than once in the file. pandas renames repeats on load (`a` becomes `a.1`), so the script reads the header again to find them. A blank header cell is shown as pandas names it, `Unnamed: N` (N is the 0-based column position), so select such a column with `--columns "Unnamed: 1"`.
- **Constant columns:** columns with a single value (or only blanks), which carry no information.
- **Outliers:** in each numeric column, values more than 1.5 x IQR below the first quartile or above the third.

## Tests

```
python -m pip install ".[test]"
python -m pytest -q
```

Use `python -m pip` and `python -m pytest` so both run from the same interpreter. If pytest fails with `ModuleNotFoundError: No module named 'pandas'`, the Python that runs pytest does not have the dependencies; install them into that interpreter (`python -m pip install -r requirements.txt`) and run again.

The tests pass on pandas 2.3 and pandas 3.1 (Python 3.11). CI installs the latest pandas, so a new pandas release is the first thing to check if a test starts failing.

## Limits

A missing or empty file, a folder given as the file, or no argument, prints a one-line error instead of a traceback. Outliers are checked per column with a simple rule, so a skewed column can show false positives. Only numeric columns are checked, and the whole file is loaded into memory.
