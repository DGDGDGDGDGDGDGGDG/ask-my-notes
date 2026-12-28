import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import traces  # noqa: E402


@pytest.fixture(autouse=True)
def traces_apart(tmp_path, monkeypatch):
    """Asking a question in a test must not add to the traces in the app's data folder."""
    monkeypatch.setattr(traces, "_path", lambda: tmp_path / "traces" / "traces.json")
