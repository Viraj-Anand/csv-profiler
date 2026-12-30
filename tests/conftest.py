"""Test setup: if pandas is missing for the interpreter running pytest, stop with one clear message.

Without this, every test module fails at import with a bare "No module named 'pandas'" traceback.
"""
import sys

import pytest

try:
    import pandas  # noqa: F401
except ImportError:
    pytest.exit(
        f"pandas is not installed for this Python ({sys.executable}).\n"
        "Install the project's dependencies into this interpreter, then run pytest again:\n"
        f"  {sys.executable} -m pip install -r requirements.txt",
        returncode=4,
    )
