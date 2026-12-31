"""The pandas-missing guard in conftest.py: one clear message and exit code 4, not a traceback per module."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def test_missing_pandas_stops_pytest_with_one_clear_message(tmp_path):
    # Copy the real conftest and add a dummy test module, then shadow pandas with a stub that fails to import.
    shutil.copy(HERE / "conftest.py", tmp_path / "conftest.py")
    (tmp_path / "test_dummy.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    blocker = tmp_path / "blocker"
    blocker.mkdir()
    (blocker / "pandas.py").write_text('raise ImportError("blocked for test")\n', encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(blocker)
    # The child run needs no plugins. Without this, a broken third-party pytest plugin in the
    # interpreter (one whose module is missing) stops the child before the conftest guard runs.
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 4, output
    assert "pandas is not installed for this Python" in output
    assert "-m pip install -r requirements.txt" in output
    assert "Traceback" not in output, output
