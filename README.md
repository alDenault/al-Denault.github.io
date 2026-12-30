# MenoEase

MenoEase is a personal health assistant for the menopause transition, built for BINFG4070 / COMS 4995 (Group 5).
It has two jobs:

- **"Help me understand myself."** A woman logs symptoms and mood, sees her own patterns, and can ask questions in
  a chat.
- **"Help others understand me."** She chooses exactly what her partner, family or doctor can see, and they see only
  that.

> **Not medical advice.** MenoEase offers education and self-tracking support only. It does not diagnose, does not
> assess menopause stage, and does not give individual medication advice. **All personal data in this repo is
> synthetic** (made up), including every demo account.

---

## Contents

1. [Quick start: run the app in 5 minutes](#quick-start-run-the-app-in-5-minutes)
2. [What you can try](#what-you-can-try)
3. [Turn on the real AI (optional)](#turn-on-the-real-ai-optional)
4. [How MenoEase works](#how-menoease-works)
5. [What is real and what is simulated](#what-is-real-and-what-is-simulated)
6. [Repository map](#repository-map)
7. [Running the tests](#running-the-tests)
8. [Configuration reference](#configuration-reference)
9. [Troubleshooting](#troubleshooting)
10. [Team](#team)

---

## Quick start: run the app in 5 minutes

**You need:** [Python 3.10 or newer](https://www.python.org/downloads/), [Node.js 18 or newer](https://nodejs.org/)
(which includes `npm`), `git`, and a terminal that runs `bash` (macOS, Linux, or Git Bash / WSL on Windows).
No API key and no database setup are needed.

```bash
git clone https://github.com/alijin25/menoease.git
cd menoease/app
./start.sh
```

The first run takes about a minute: it creates a Python virtual environment in `app/.venv`, installs the Python
packages, installs the frontend packages, and builds the screens. Later runs start in a few seconds. When you see
`Uvicorn running on http://127.0.0.1:8000`, open one of these:

| Address | What it is |
|---|---|
| http://localhost:8000/app/ | **The MenoEase app** as a user sees it. Sign in to a demo account, or create your own. |
| http://localhost:8000/ | **Showcase page** for presenting on a laptop: the app inside a phone frame, a "Viewing as" switcher, a persona picker, a reset button, and "Let a visitor sign up". |
| http://localhost:8000/docs | Interactive API documentation (FastAPI / Swagger). |

Stop the server with `Ctrl+C`.

### Demo accounts

| Who | Email | Role in the story |
|---|---|---|
| Diane Morales | `diane@demo.menoease.app` | The main user. She tracks her symptoms and shares some of them. |
| Mark Morales | `mark@demo.menoease.app` | Her husband. Diane shares symptoms, sleep and mood with him. |
| Sofia Morales | `sofia@demo.menoease.app` | Her daughter. Diane shares mood only. |

The password for all three is **`menoease-demo`**. It is published on purpose because the data is synthetic.
You can change it with the `MENOEASE_DEMO_PASSWORD` environment variable, or switch demo sign-in off with
`MENOEASE_DEMO_LOGIN=0`.

Each browser gets its own private copy of the demo database (a "sandbox"), so visitors never see each other's
changes. "Reset demo" on the showcase page rebuilds that copy from the synthetic data and signs everyone out.

### Open it on a phone

```bash
cd app
./start.sh --phone
```

It prints an address such as `http://192.168.1.23:8000/app/`. Open it on a phone on the same Wi-Fi (campus Wi-Fi often
blocks this; a phone hotspot works). On iPhone use Share → **Add to Home Screen**, on Android ⋮ → **Add to Home
screen**, and it opens like an app. Keep the laptop running `start.sh` while you use it.

---

## What you can try

1. **Log a day.** Sign in as Diane, pick a mood on Home, log today's symptoms, then find the day on the Log tab.
2. **Ask a question.** Tap **Ask** and try "How did I sleep this week?" Then try "I have chest pain": a safety rule
   answers with urgent-care advice *before* any AI runs.
3. **Share, then check the other side.** As Diane, open Share → Mark → turn off **Sleep**. Sign in as Mark: sleep is
   gone from his view. At the top he sees "What you can do for her today", a few small ideas built only from what
   Diane shares with him.
4. **Invite someone new.** As Diane, Share → Invite someone → email `alex@example.com`, tick Mood → Create invite
   link. Open the link in a private window and sign up with that same email. Alex sees mood only. Back as Diane,
   Share → Sharing activity lists the invite, the acceptance and every view.
5. **Prepare for a doctor visit.** Share → Prepare for a doctor visit → email it or save it as a PDF.
6. **Try other personas.** On the showcase page, the persona picker loads one of nine synthetic users (heavy night
   sweats, irregular cycle, low mood, sparse tracker data, a brand-new user with no data, and more).
7. **Be a new user.** Create an account → three onboarding steps → an empty Home that is yours alone. The account menu
   has Download my data and Delete my account.

A longer list of things to try is in [`app/README.md`](app/README.md).

---

## Turn on the real AI (optional)

Without a key, every screen still works. Text that would come from the AI comes from templates instead, and the app
labels it "Demo text from a template (mock agent)".

To use the real LLM agent (OpenAI `gpt-4o-mini` by default):

1. Create a file named `.env` in the **repository root** (the `menoease/` folder). It is already in `.gitignore`;
   never commit it.

   ```bash
   OPENAI_API_KEY=sk-...
   ```

2. Optional: check that your computer can reach OpenAI with `python3 agent/check_openai.py` (run from the repo root
   with the app's virtual environment active: `source app/.venv/bin/activate`).
3. Restart `./start.sh`. The terminal prints `MENOEASE INFO: agent mode: real`, and
   http://localhost:8000/api/health shows `"agent_mode": "real"`.

If the AI fails for any reason (no credit, network down, an answer that fails a check), the app falls back to the
template text for that screen rather than showing an error.

**Population questions (SWAN), optional.** The agent can answer questions such as "How common are night sweats at
my age?" from the SWAN study. That data cannot be redistributed (ICPSR terms of use), so it is not in the repo. If you
have downloaded the 13 SWAN files from ICPSR, build the local database once with
`python3 agent/build_swan_db.py "/path/to/swan data"`. Without it, the agent simply doesn't offer SWAN answers.

---

## How MenoEase works

```
                         ┌──────────────────────────── app/frontend (React) ───────────────────────────┐
                         │  Home · Log · Share · Ask (chat)       "Sharing with you" view for family   │
                         └──────────────────────────────────────┬─────────────────────────────────────┘
                                                                │  /api/...  (bearer token + sandbox id)
┌───────────────────────────────────────────── app/backend (FastAPI) ─────────────────────────────────────────────┐
│                                                                                                                │
│   auth.py ──► who is asking?        permissions.py ──► what may they see?        db.py + schema.sql (SQLite)    │
│                                                                                                                │
│   analytics.py ──► computes EVERY number with SQL (counts, trends, averages). The AI never computes numbers.    │
│                                                                                                                │
│   writer.py ──► turns those numbers into words ──┬──► agent/  (real LLM agent, if OPENAI_API_KEY is set)        │
│                                                  └──► templates (mock agent, otherwise)                         │
│                                                                                                                │
│   safety.py ──► safety_eval/  red-flag rules BEFORE the AI, output checks AFTER it                              │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
        ▲                                ▲                                        ▲
data/synthetic/ (synthetic         new_knowledge_graph/ (sourced           data/swan/ (SWAN study
personas + wearable data)          evidence graph the agent cites)         dictionary + cleaning)
```

The design follows a few rules that run through all the code:

- **The numbers come from code, not from the AI.** `app/backend/menoease_api/analytics.py` computes every figure
  the user sees. The agent only explains results it was given, and a grounding check in `agent/agent.py` rejects any
  reply that contains a number that did not come from a tool result.
- **Private by default.** A family member sees a category (mood, sleep, symptoms, ...) only if the owner granted it.
  The server enforces this on every request in `permissions.py`, before a response or an AI prompt is built.
- **Safety before and after the AI.** A chat message is first checked by deterministic red-flag rules (chest pain,
  stroke signs, bleeding after menopause, self-harm, ...). A match returns fixed escalation text and the AI is never
  called. Every generated text is then checked again before it is shown; if it fails, a safe fallback is shown.
- **Answers cite sources.** General health answers cite facts from the knowledge graph, each traceable to a public
  health page or a ClinicalTrials.gov record.

What happens when Diane asks a question in chat:

```
message ─► red-flag rules ─► (match) fixed escalation text, stop
        └► low-mood rule ─► (match) short support message with 988, stop
        └► scrub personal identifiers from the copy sent to the LLM
        └► agent: pick a mode ─► tools (her data, within permissions; knowledge graph; SWAN) ─► LLM writes reply
        └► grounding check (numbers + citations) ─► safety review ─► shown in the app
```

---

## What is real and what is simulated

| Part | Status |
|---|---|
| Accounts, sign-in, sessions | **Real.** scrypt password hashes, random session tokens (stored hashed), 12-hour expiry, lockout after 5 wrong passwords. |
| Sharing, invites, permissions | **Real.** Email-bound single-use invite links, per-category grants, optional end dates, every view logged. |
| Analytics (all numbers) | **Real**, computed with SQL from the logged data. |
| Safety rules and output checks | **Real.** Run on every chat message and every generated text. |
| LLM agent | **Real** when `OPENAI_API_KEY` is set; template text otherwise (labelled as such in the app). |
| Knowledge graph | **Real**, built from public health pages and ClinicalTrials.gov, frozen on 2026-12-07 (591 facts from 89 sources). |
| User data (logs, sleep, heart rate, steps) | **Synthetic.** Every persona is generated. |
| Apple Health / Fitbit connection | **Simulated.** The app shows "Fitbit data connected" and lets you switch to Apple Health or turn it off, but no real account is linked. The sleep, heart-rate and step data are the same synthetic feed whatever source is shown. |
| Not built | Sending emails (invite links are copied by hand), email verification, password reset, two-factor sign-in, encryption of the database at rest, rate limiting. |

---

## Repository map

Each folder has its own README with the details.

| Folder | What it holds | README |
|---|---|---|
| `app/` | The web app: FastAPI backend (`app/backend/menoease_api/`) and React frontend (`app/frontend/src/`), plus `start.sh`. | [`app/README.md`](app/README.md) |
| `agent/` | The LLM agent: modes, tools, prompts, chat memory, grounding check, retrieval over the knowledge graph, SWAN queries. | [`agent/README.md`](agent/README.md) |
| `safety_eval/` | Red-flag rules, output safety checks, personal-identifier scrubbing, privacy tests, the evaluation scenarios and notebook. The app imports the checks from here. | [`safety_eval/README.md`](safety_eval/README.md) |
| `new_knowledge_graph/` | Pipeline that builds the sourced evidence graph, the frozen graph itself (`output/`), and an offline graph viewer (`kg_viewer.html`). | [`new_knowledge_graph/README.md`](new_knowledge_graph/README.md) |
| `data/` | Synthetic persona and wearable generators (`data/synthetic/`) and the SWAN data dictionary and cleaning scripts (`data/swan/`). | [`data/README.md`](data/README.md) |

Files that are never committed: `.env` (keys), `data/raw/` and `*.db` (the SWAN database), `app/backend/sandboxes/`
(demo databases, rebuilt automatically), `app/.venv/`, `app/frontend/node_modules/` and `app/frontend/dist/`.

---

## Running the tests

All test suites run offline: no API key is needed and the LLM is faked. Run them from the repo root with the app's
virtual environment active (created by the first `./start.sh`):

```bash
source app/.venv/bin/activate
pip install -r safety_eval/requirements.txt -r new_knowledge_graph/requirements.txt   # once

(cd app/backend && python3 -m pytest)       # app: API, accounts, invites, permissions, chat history
python3 -m pytest agent/tests               # agent: permissions, grounding, memory, SWAN safety
(cd safety_eval && python3 -m pytest)       # safety rules, privacy, scenarios
python3 -m pytest new_knowledge_graph/tests # knowledge-graph pipeline
```

On 2026-12-18 (`main` at `41df532`) these gave 211, 25, 428 and 25 passing tests, with a few skipped tests that need
an API key or optional packages. If you have a `.env` with a key, set `MENOEASE_NO_DOTENV=1` to keep the runs
offline.

To check the frontend compiles: `cd app/frontend && npm run build`.

---

## Configuration reference

All settings are environment variables. Put them in the shell or in the root `.env` file. None are required.

| Variable | Default | What it does |
|---|---|---|
| `OPENAI_API_KEY` | not set | Turns on the real LLM agent and the LLM safety reviewer. |
| `MENOEASE_AGENT_MODEL` | `gpt-4o-mini` | OpenAI model the agent uses (`MENOEASE_MODEL` also works). |
| `MENOEASE_AGENT_MODE` | auto | Set to `mock` to force template text even with a key. |
| `MENOEASE_DEMO_PASSWORD` | `menoease-demo` | Password of the demo accounts. |
| `MENOEASE_DEMO_LOGIN` | on | Set to `0` to disable signing in to the demo accounts. |
| `MENOEASE_TODAY` | today's date | Pin the app's "today" (`YYYY-MM-DD`); the tests use this. |
| `MENOEASE_DATA_DIR` | `app/backend/sandboxes` | Where the per-browser demo databases are stored. |
| `MENOEASE_KG` | `auto` | `old` switches the agent back to the first, unsourced knowledge graph. |
| `MENOEASE_SWAN_DB` | `data/raw/swandataset.db` | Path of the local SWAN database. |
| `MENOEASE_TAXONOMY` | on | Set to `0` to switch off the harm-taxonomy check on chat replies. |
| `MENOEASE_PRESIDIO` | on if installed | Set to `0` to switch off the optional Presidio name/place scrubbing. |
| `MENOEASE_NO_DOTENV` | not set | Set to `1` to ignore the `.env` file. |
| `UMLS_API_KEY` | not set | Only for rebuilding the knowledge graph. |

---

## Troubleshooting

**`./start.sh: Permission denied`.** Run `chmod +x app/start.sh`, or start it with `bash start.sh`.

**`python3: command not found` or an old Python.** Install Python 3.10+ and check with `python3 --version`. On
Windows, use Git Bash or WSL.

**"Request failed (500)" after pulling new code.** Your browser is using a demo database made by an older version.
The server normally rebuilds these by itself. If not, stop the server and run
`rm -rf app/backend/sandboxes && cd app && ./start.sh` (this only deletes throwaway demo databases), then reload.

**Signed out unexpectedly.** "Reset demo" and a cleared `sandboxes/` folder sign everyone out. Sign in again.

**Port 8000 is already in use.** Another copy is still running. Stop it with `Ctrl+C` in its terminal, or find it
with `lsof -i :8000`.

**The AI answers look like templates.** Check http://localhost:8000/api/health. `"agent_mode": "mock"` means no key
was found: make sure `.env` is in the repo root (not in `app/`) and restart.

**Changing the code with live reload.** Run `uvicorn menoease_api.main:app --reload` in `app/backend/` (with the
virtual environment active) and `npm run dev` in `app/frontend/`, then open http://localhost:5173/app/.

---

## Team

| Folder | Owner | Responsibility |
|---|---|---|
| `app/` | Li | App screens and backend, sharing and accounts, demo flow, poster |
| `data/` | Alanna | Synthetic personas, simulated wearable feed, SWAN pipeline |
| `agent/` | Zoe | LLM tools and modes, retrieval over the knowledge graph, prompts and memory |
| `safety_eval/` | Jin | Red-flag rules, LLM safety check, privacy tests, scenarios, user sessions |

Ways of working: `git pull` before you start, commit small changes in your own folder, use a pull request for changes
in someone else's folder, keep keys out of git, and label synthetic data as synthetic wherever it appears.
