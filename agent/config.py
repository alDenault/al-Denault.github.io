"""Settings for the MenoEase agent.

The OpenAI key is read from the environment, or from MenoEase/.env (git-ignored) if it is not already set.
Never put the key in code or commit it.
"""
import os
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
AGENT_DIR = REPO_ROOT / "agent"


def _load_dotenv(path: pathlib.Path = REPO_ROOT / ".env"):
    """Minimal .env reader (KEY=value per line). Existing environment variables win.
    Set MENOEASE_NO_DOTENV=1 to skip it (the offline test suites do)."""
    if os.environ.get("MENOEASE_NO_DOTENV") or not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

MODEL = os.environ.get("MENOEASE_AGENT_MODEL") or os.environ.get("MENOEASE_MODEL", "gpt-4o-mini")
TEMPERATURE = float(os.environ.get("MENOEASE_AGENT_TEMPERATURE", "0.3"))
MAX_TOOL_STEPS = 6

KG_PATH = pathlib.Path(os.environ.get("MENOEASE_KG_PATH", AGENT_DIR / "knowledge" / "std_relation_triples.json"))   # first graph
NEW_KG_DIR = REPO_ROOT / "new_knowledge_graph" / "output"                                                          # sourced graph
# Which graph the agent uses: "auto" = the new sourced graph when it has been built, otherwise the first graph.
KG_CHOICE = os.environ.get("MENOEASE_KG", "auto")
SOURCES_PATH = AGENT_DIR / "knowledge" / "sources.json"
SWAN_DB_PATH = pathlib.Path(os.environ.get("MENOEASE_SWAN_DB", REPO_ROOT / "data" / "raw" / "swandataset.db"))
SWAN_DICTIONARY_PATH = REPO_ROOT / "data" / "swan" / "dictionary.csv"
SWAN_MIN_N = int(os.environ.get("MENOEASE_SWAN_MIN_N", "30"))     # subgroups smaller than this are flagged

# Memory: keep this many recent messages verbatim, summarize older ones, load this many past summaries.
MEMORY_RECENT_MESSAGES = 6
MEMORY_SUMMARIZE_AFTER = 10
MEMORY_SUMMARIES_LOADED = 3


def live() -> bool:
    """True when an OpenAI key is available and the agent is not forced into mock mode."""
    return bool(os.environ.get("OPENAI_API_KEY")) and os.environ.get("MENOEASE_AGENT_MODE", "").lower() != "mock"
