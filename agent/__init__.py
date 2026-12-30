"""MenoEase agent (owner: Zoe): LLM tools and modes, RAG over the knowledge graph, prompts and memory.

Entry points (agent/agent.py): respond, chat, daily_insight, weekly_summary, care_note, visit_prep.
The app (app/backend/menoease_api/writer.py) calls these and falls back to its templates when the agent is
not live (no OPENAI_API_KEY) or returns nothing.
"""
import pathlib
import sys

_BACKEND = pathlib.Path(__file__).resolve().parents[1] / "app" / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))        # so the agent can import the app's analytics + permission filter
