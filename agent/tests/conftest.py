import os
import pathlib
import sys
import tempfile

os.environ["MENOEASE_TODAY"] = "2026-12-11"                       # pin the demo clock
os.environ["MENOEASE_NO_DOTENV"] = "1"                            # offline: the LLM is faked in these tests
os.environ["MENOEASE_KG"] = "old"                                 # tests use the first graph (fixed size); new graph tested below
os.environ.pop("OPENAI_API_KEY", None)
os.environ["MENOEASE_DATA_DIR"] = tempfile.mkdtemp(prefix="menoease_agent_test_")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))     # repo root, so `import agent` works

import pytest                                                          # noqa: E402


@pytest.fixture
def conn():
    import agent                                                       # noqa: F401  (adds app/backend to sys.path)
    from menoease_api import db
    c = db.connect(db.create())
    yield c
    c.close()


@pytest.fixture
def live(monkeypatch):
    """Pretend the agent is live without calling OpenAI (tests inject fake LLM functions)."""
    from agent import config
    monkeypatch.setattr(config, "live", lambda: True)
