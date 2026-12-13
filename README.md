# csv-profiler

[![tests](https://github.com/Viraj-Anand/csv-profiler/actions/workflows/tests.yml/badge.svg)](https://github.com/Viraj-Anand/csv-profiler/actions/workflows/tests.yml)

A small script that looks at a CSV file and tells you about its problems: missing values, duplicate rows and outliers. Plain pandas, no other dependencies.

## Use

```
pip install -r requirements.txt
python csv_profiler.py sample_data/customers.csv
```

For a file split by semicolons or tabs, add `--sep ';'` (or `--sep $'\t'`), before or after the file name. Add `--encoding latin-1` (or `cp1252`, etc.) for files that are not UTF-8. Add `--json` to get the same findings as JSON for scripts.

`sample_data/customers.csv` is a made-up file with problems planted on purpose. Output:

```
15 rows, 5 columns
id                 int64
name              object
age              float64
city              object
monthly_spend    float64

Missing values:
  age: 1
  city: 1
  monthly_spend: 2

Duplicate rows: 2

Outliers (1.5 x IQR):
  age: 1
  monthly_spend: 2
```

## How it works

- **Missing values:** empty cells per column.
- **Duplicates:** rows that repeat an earlier row exactly. An `id` column is ignored, since ids are unique by design.
- **Constant columns:** columns with a single value (or only blanks), which carry no information.
- **Outliers:** in each numeric column, values more than 1.5 x IQR below the first quartile or above the third.

## Tests

```
python -m pytest
```

## Limits

A missing or empty file, or no argument, prints a one-line error instead of a traceback. Outliers are checked per column with a simple rule, so a skewed column can show false positives. Only numeric columns are checked, and the whole file is loaded into memory.
