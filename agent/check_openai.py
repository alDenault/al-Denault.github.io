"""Quick check that this computer can call OpenAI with the key in MenoEase/.env.

    python3 agent/check_openai.py

Prints the exact error if the call fails (bad key, no credit, blocked network, SSL certificates...).
"""
import os
import pathlib
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agent import config  # noqa: E402  (loads .env)

key = os.environ.get("OPENAI_API_KEY", "")
print("python:", sys.executable)
print("key loaded:", bool(key), "| starts with sk-:", key.startswith("sk-"), "| length:", len(key),
      "| has spaces/quotes:", any(c in key for c in " '\""))
print("model:", config.MODEL)
try:
    import openai
    print("openai package:", openai.__version__)
except ImportError:
    sys.exit("openai is NOT installed in this Python. Run: source app/.venv/bin/activate  (or pip install openai)")
try:
    from agent import llm
    print("reply:", llm.complete("Reply with the single word OK.", "ping", temperature=0))
    print("SUCCESS: OpenAI works from this computer.")
except Exception:
    traceback.print_exc()
    print("\nFAILED: send this error to Claude.")
