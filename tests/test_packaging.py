import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data" / "customers.csv"


def _pyproject():
    with open(ROOT / "pyproject.toml", "rb") as f:
        return tomllib.load(f)


def test_pyproject_declares_name_version_and_python():
    project = _pyproject()["project"]
    assert project["name"] == "csv-profiler"
    assert project["version"]
    assert project["requires-python"] == ">=3.11"


def test_runtime_dependencies_are_pandas_only_and_tests_are_optional():
    project = _pyproject()["project"]
    assert project["dependencies"] == ["pandas"]
    assert "pytest" in project["optional-dependencies"]["test"]


def test_console_script_points_at_an_existing_main():
    import csv_profiler

    target = _pyproject()["project"]["scripts"]["csv-profiler"]
    module, _, attr = target.partition(":")
    assert module == "csv_profiler" and attr == "main"
    assert callable(getattr(csv_profiler, attr))


def test_setuptools_packages_the_module():
    assert _pyproject()["tool"]["setuptools"]["py-modules"] == ["csv_profiler"]


def test_main_runs_on_the_sample_file(capsys):
    import csv_profiler

    csv_profiler.main([str(SAMPLE)])
    assert capsys.readouterr().out.startswith("15 rows, 5 columns\n")


def test_main_json_flag(capsys):
    import csv_profiler

    csv_profiler.main([str(SAMPLE), "--json", "--top", "2"])
    out = capsys.readouterr().out
    assert '"rows": 15' in out


def test_main_exits_with_argparse_error_on_bad_top(capsys):
    import csv_profiler

    with pytest.raises(SystemExit) as e:
        csv_profiler.main([str(SAMPLE), "--top", "0"])
    assert e.value.code == 2
    assert "must be at least 1" in capsys.readouterr().err


def test_module_still_runs_as_a_script():
    r = subprocess.run([sys.executable, str(ROOT / "csv_profiler.py"), str(SAMPLE)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("15 rows, 5 columns\n")
