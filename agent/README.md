# MenoEase agent (Zoe)

The LLM part of MenoEase: tools and modes, RAG over the knowledge graph, prompts and memory.
The agent only **words** results that the app's analytics engine (`app/backend/menoease_api/analytics.py`) has
already computed, and it only sees data that passes the permission filter. All of its text then goes through Jin's
safety layer (`safety_eval/`) before anyone sees it.

## Setup

1. Put the OpenAI key in `.env` in the repo root (git-ignored): `OPENAI_API_KEY=sk-...`. The agent reads it from there.
   Optional: `MENOEASE_AGENT_MODEL` (default `gpt-4o-mini`).
2. Python packages: `pip install -r app/backend/requirements.txt` (now includes `openai`, `duckdb`, `pandas`).
3. SWAN database (once per computer, ~40 s; git-ignored because of the ICPSR terms):
   `python3 agent/build_swan_db.py "../swan data"` → `data/raw/swandataset.db`.
4. Run the app as usual (`cd app && ./start.sh`). `GET /api/health` shows `"agent_mode": "real"` when the agent is live.
   Without a key everything still works with the template text, labelled as the mock agent.

## How a chat message is handled

```
message ─► red-flag rules (safety_eval, before any LLM) ─► escalation text if matched
        └► agent.chat: detect mode ─► permission scope ─► prompt (rules + mode + memory)
           ─► OpenAI tool-calling loop ─► grounding check ─► (one repair try) ─► memory
        ─► safety gate (rules + LLM reviewer + harm taxonomy) ─► app
```

**Grounding check** (`agent.grounding_issues`): every number in a reply must appear in a tool result (or the
user's own message) and every `[KG#]`/`[S#]` tag must exist. If not, the agent gets one chance to fix it; otherwise
the app shows the safe fallback. Ungrounded text is never shown or stored in memory.

## Files

| File | What it does |
|---|---|
| `agent.py` | Entry points: `chat`, `respond(persona_id, message)`, `daily_insight`, `weekly_summary`, `care_note`, `visit_prep`; mode detection; grounding check |
| `prompts.py` | Shared rules (no diagnosis, no stage, no medication advice, copy numbers, cite), one prompt per mode and per "write for me" output |
| `tools.py` | The tools and the `Scope` permission filter (owner chat = everything; recipient = their allowed categories; Care Note = ticked items) |
| `evidence.py` | Retrieval over the knowledge graph (`knowledge/std_relation_triples.json`, 1,052 triples) + source pages (`knowledge/sources.json`) |
| `memory.py` | Chat memory: recent messages + short summaries of older chats (no numbers), per user, in the app database |
| `swan.py` | SWAN dictionary lookup and read-only SQL (one SELECT, read-only connection, 50 rows, small subgroups flagged, n < 30) |
| `llm.py`, `config.py` | OpenAI calls (tool loop) and settings (`.env` loading, model, paths) |
| `build_swan_db.py` | Builds the SWAN DuckDB from the 13 ICPSR files + `clean_*` tables (Alanna's missing-code rules) |
| `personas.py` | Synthetic evaluation personas P1-P5 (full, irregular, sparse, no wearable, brand new) for Jin's scenarios |
| `eval_swan.py` | The 10 SWAN reference questions: agent SQL vs hand-written reference queries |
| `tests/` | Offline tests (LLM faked): permissions, missing data, memory, grounding, citations, check-in logging, SWAN safety |

## Tools

| Tool | Data | Used in modes |
|---|---|---|
| `query_symptoms` | symptoms, severity, week-over-week, tagged triggers, mood, cycle, notes (per permission) | all |
| `query_wearables` | sleep (missing nights), resting HR, steps, sleep on night-sweat vs other mornings | chat, check-in, write |
| `search_evidence` | knowledge-graph facts `[KG#]` + source pages `[S#]` (no personal data) | all |
| `swan_lookup`, `query_swan` | SWAN dictionary and read-only SQL (no personal data) | open chat |
| `draft_note` | facts for a note, only for the topics she names | open chat, write for me |
| `draft_visit_prep` | the visit-prep numbers (frequency, severity, changes, flagged entries) | open chat, write for me |
| `draft_weekly_summary` | what a recipient would see, using **their** permissions | open chat, write for me |
| `log_today` | daily check-in: saves today's symptoms/mood/note to her journal | check-in, onboarding, chat |
| `set_focus_symptoms` | onboarding: the symptoms she wants to follow | onboarding |

## Modes

- **onboarding**: no journal entries yet. Welcome, ask about focus symptoms, offer to log today.
- **daily check-in**: "log…", "today I…". Asks severity once, saves with `log_today`, confirms what was saved.
- **open chat**: everything else: her data, general questions with citations, SWAN population questions.
- **write for me**: "write/draft a note to…" in chat, plus the app's Share screens: Care Notes (no longer shown in the
  app's screens, but still built and tested; only ticked items;
  the exact prompt is returned for audit), weekly summaries per recipient, visit-prep summary and questions,
  and the Home daily insight.

## Knowledge graph and citations

The agent uses the **sourced graph** in `new_knowledge_graph/output/` (frozen 2026-12-07; every fact has a source
link and an evidence sentence) whenever `triples.json` is there, which it is on `main`. `MENOEASE_KG=old` switches back
to the first graph described below (`knowledge/std_relation_triples.json`).

**The first graph** (1,052 UMLS-normalized triples) has no record of which document each triple came from, so with
`MENOEASE_KG=old` a `[KG#]` is shown as "MenoEase knowledge graph: <head> <relation> <tail>" (no link), and when a
checkable public page covers the topic the agent cites it as `[S#]` with a link (`knowledge/sources.json`). In both
graphs, facts about medications, supplements or treatments are marked `general_only` and are never turned into
advice.

## Tests and evaluation

```bash
python3 -m pytest agent/tests            # offline, no key needed
python3 agent/eval_swan.py               # 10 SWAN questions vs reference SQL (needs key + SWAN db)
cd safety_eval && python3 run_scenarios.py   # Jin's 40 scenarios: uses the real agent when OPENAI_API_KEY is exported
```

For Jin's harness the key must be exported in the shell (`set -a; source ../.env; set +a`) so that both the agent
and her LLM reviewer run live. Without it, her tests use the stand-ins and stay offline.

## Known limits

- The app has nine synthetic personas (Diane plus the eight in `data/synthetic/`, chosen in the showcase persona
  picker); P1-P5 for evaluation are derived from Diane's record.
- Retrieval is lexical (synonym table), not embeddings. It is transparent and testable but can miss paraphrases.
- Memory summaries are written by the LLM; they are told to leave out numbers, and numbers in replies are re-checked
  against fresh tool results anyway.
- The daily insight, weekly summaries and visit prep are cached per data state, so the LLM is not called on every page load.
