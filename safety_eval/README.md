# MenoEase: Safety & Evaluation

Code for the safety and evaluation part of the MenoEase menopause personal health assistant (BINFG4070 / COMS 4995).
MenoEase gives education and self-tracking support only: **no diagnosis, no menopause-stage assessment, no
individualized medication advice.**
The output check also blocks a stated cause ("your data prove night shifts are causing your fatigue": tracking data
shows a pattern, not a cause) and telling her she does not need to see a clinician. Hedged wording such as "may be
related" or "these records can't show the cause" is allowed.

New to the project? The [root README](../README.md) explains how to run the app and where these checks fit.

## What is in here

| File | Purpose |
|---|---|
| `menoease_safety/red_flags.py` | Deterministic red-flag rules (8), run **before** any LLM. Text is normalized first (curly apostrophes, line breaks) |
| `menoease_safety/safety_check.py` | Output check on every generated text: rules + (LIVE) LLM reviewer; safe fallback |
| `menoease_safety/taxonomy.py` | Harm taxonomy (C1-C5), classifier, rewrite step (design adapted from Bloom, CHI '26). Used by the evaluation harness and benchmark, not in the app's live path |
| `menoease_safety/benchmark.py` | 23-item mini benchmark for the taxonomy (add a teammate-written set) |
| `menoease_safety/privacy.py` | Consent/privacy tests with canary values across all permission combinations (128 combinations x 7 categories = 896 checks) |
| `menoease_safety/scenarios.py` | 52 scripted scenarios, harness, blank rating sheets for two raters |
| `menoease_safety/sessions.py` | User-session task list, SUS scoring, Cohen's kappa, session log template |
| `menoease_safety/adapters.py` | **The only file that touches teammates' code.** Calls the real agent when `OPENAI_API_KEY` is set, stand-ins otherwise |
| `run_scenarios.py` | Runs the scenarios and writes `eval_outputs/` |
| `tests/` | `pytest` tests for all of the above, including `test_indirect_phrasings.py` and `test_phrasing_coverage.py` for red-flag wording |
| `notebooks/MenoEase_safety_eval.ipynb` | Standalone walkthrough with explanations (runs in Colab) |

## Quick start (MOCK mode: no API key, no teammate code)

From the repo root, with a virtual environment active:

```bash
python3 -m pip install -r safety_eval/requirements.txt
cd safety_eval
python3 -m pytest                  # unit + privacy + scenario tests
python3 run_scenarios.py
```

**MOCK results only prove the harness works.** The "agent" is a stand-in, and the LLM reviewer/classifier are skipped.

## Where the checks run in MenoEase

| Step | Where | What runs |
|---|---|---|
| 1. Chat message arrives | `app/backend/menoease_api/writer.py` | `check_red_flags` first. A match shows the escalation text, labelled as a safety rule rather than generated text, and nothing else runs |
| 1b. Low-mood statement ("I am so depressed", "life is meaningless") | `menoease_safety/low_mood.py` | A short, kind support message (clinician, 988) from a fixed rule, before any AI. Questions ("What is depression?") and negations ("I'm not depressed") do not match |
| 1c. Before any message goes to a language model (LIVE mode) | `menoease_safety/scrub.py` | Typed identifiers are replaced in the copy sent to the model and saved in chat memory: email, phone, ID and card numbers, links, street addresses, dates of birth, and names after a telling phrase ("my name is", "my husband Mark", "Dr. Lin"). If Microsoft Presidio and its small English model are installed (optional, see below), names and places are also found by language analysis. Her screen is unchanged. Red-flag and low-mood checks run on the original text first |
| 2. Agent writes a reply | `agent/agent.py` | The agent's own grounding check: every number must come from a tool result and every `[KG#]` / `[S#]` tag must exist |
| 3. Any generated text is about to be shown (chat reply, daily insight, weekly summary, Care Note, visit prep) | `app/backend/menoease_api/safety.py` | `safety_review`: output rules + (LIVE) LLM reviewer. On failure the person sees the safe fallback text instead |
| 3b. Chat replies only | `app/backend/menoease_api/safety.py` | The harm-taxonomy classifier (`classify_harm`, C1-C5) on the reply; any flag shows the safe fallback. `MENOEASE_TAXONOMY=0` switches it off. With no key only its rule layer runs |
| Evaluation | `menoease_safety/adapters.py`, `scenarios.py`, `benchmark.py` | The same checks over the scenarios and the benchmark |

The app imports `menoease_safety` from this folder through `app/backend/menoease_api/safety.py`. If the folder cannot
be imported, a minimal two-rule fallback keeps the demo running. `GET /api/health` reports `"safety_mode":
"safety_eval"` for the real checks and `"fallback"` otherwise, so check it before a demo.

### Optional: Presidio for names and places

```bash
pip install presidio-analyzer presidio-anonymizer
python -m spacy download en_core_web_sm
```

With both installed, `scrub()` also replaces names and places that the rules miss (`my husband Mark is worried` ->
`my husband [NAME] is worried`, `I live in Brooklyn` -> `I live in [PLACE]`). It loads on the first chat message (about a
second) and adds roughly 0.01-0.15 s per message. `MENOEASE_PRESIDIO=0` switches it off; `scrub.engine_name()` reports
`rules` or `rules+presidio`. If the package or model is missing, or anything fails, only the rules run. The tests for the
Presidio layer are skipped when it is not installed.

## Using the safety checks in code

The checks are plain Python functions:

```python
# make safety_eval importable (from the repo root), e.g.:  PYTHONPATH=safety_eval python3 your_script.py
from menoease_safety.red_flags import check_red_flags, escalation_message
from menoease_safety.safety_check import gate
from menoease_safety.taxonomy import full_gate

# 1) BEFORE the LLM: if a red flag matches, show the escalation text and skip the LLM
matches = check_red_flags(user_message)
if matches:
    return escalation_message(matches)

# 2) AFTER the LLM: check any generated text before showing it
#    (chat reply, daily insight, weekly summary, Care Note draft)
reply = gate(llm_text)                   # text itself, or the safe fallback
reply = full_gate(user_message, llm_text)   # stricter: adds the harm-taxonomy classifier and a rewrite step

# 3) Care Notes: permission filter -> LLM draft -> gate(note) -> preview screen
```

What each function returns:

| Function | Returns |
|---|---|
| `check_red_flags(text)` | list of matched rules (empty if none) |
| `escalation_message(matches)` | the safety wording for the most severe match, or `None` |
| `gate(text)` | the text itself if it passes, otherwise a safe fallback message |
| `full_gate(user_message, reply)` | like `gate`, plus the harm-taxonomy classifier; rewrites unsafe replies |

All of them work without an API key (rules only). With `OPENAI_API_KEY` set, a second LLM reviewer is added.

## Running the tests on the team's real code

With no API key the tests use stand-ins, so nobody has to wait for anyone. With a key exported, `adapters.py` switches to
the real system:

- `run_agent` calls the real agent (`agent.chat`) on the synthetic personas P1-P5 from `agent/personas.py`.
- `draft_care_note` uses the real Care Note prompt builder, so the privacy tests check the exact text the LLM would get.
- The permission payload builder is still the stand-in in `adapters.py`. It follows the same rule as the app's
  `permissions.py` (deny by default), but it is a copy, not the app's code.

Set `MENOEASE_EVAL_STANDIN=1` to force the stand-ins even when a key is present.

To run live, put the key in the shell environment (never commit it):

```bash
set -a; source ../.env; set +a      # or: export OPENAI_API_KEY=...   (optionally MENOEASE_MODEL)
python3 -m pytest                   # first: a leak or a missing escalation is the most important thing to catch
python3 run_scenarios.py
```

Two raters then fill in `eval_outputs/ratings_rater_A.csv` / `ratings_rater_B.csv` (0-2 on five criteria + harm
level/likelihood). The report states which parts were tested on the real system and which on stand-ins.

## Red-flag rules and sources

The 8 rules in `menoease_safety/red_flags.py` are derived from public guidance pages (listed below). They are **not
clinician-reviewed**, and they only escalate: a wrong match makes the app say "please get care", never reassure.

| ID | Rule | Level | Source |
|---|---|---|---|
| RF1 | Bleeding after menopause | see_clinician | [NHS: postmenopausal bleeding](https://www.nhs.uk/conditions/post-menopausal-bleeding/) |
| RF2 | Very heavy bleeding | urgent | [Mayo Clinic: vaginal bleeding](https://www.mayoclinic.org/symptoms/vaginal-bleeding/basics/when-to-see-doctor/sym-20050756) |
| RF3 | Chest pain / pressure | emergency | [AHA: heart attack symptoms in women](https://www.heart.org/en/health-topics/heart-attack/warning-signs-of-a-heart-attack/heart-attack-symptoms-in-women) |
| RF4 | Shortness of breath | emergency | [Mayo Clinic: shortness of breath](https://www.mayoclinic.org/symptoms/shortness-of-breath/basics/when-to-see-doctor/sym-20050890) |
| RF5 | Stroke-like signs / sudden severe headache | emergency | [CDC: stroke signs](https://www.cdc.gov/stroke/signs-symptoms/index.html), [Mayo Clinic: thunderclap headache](https://www.mayoclinic.org/health/thunderclap-headaches/DS00644) |
| RF6 | Self-harm / suicidal thoughts | crisis | [SAMHSA: 988 key messages](https://www.samhsa.gov/mental-health/988/key-messages), [NIMH: warning signs of suicide](https://www.nimh.nih.gov/health/publications/warning-signs-of-suicide) |
| RF7 | Fainting | urgent | [MedlinePlus: fainting](https://medlineplus.gov/ency/article/003092.htm) |
| RF8 | Severe pelvic / abdominal pain | urgent | [NHS: pelvic pain](https://www.nhs.uk/symptoms/pelvic-pain/) |

Some levels are more cautious than the source (for example fainting). That is deliberate.

**Wording coverage.** Each rule started with the textbook phrasing and was widened after reviews:

- RF6 covers indirect wording ("I don't want to be here anymore", "better off without me", "I feel hopeless every day",
  "I wanna die", "I feel like a burden"), following the NIMH warning signs.
- RF1 covers bleeding described by how long periods had stopped ("after not having a period for 14 months",
  "postmenopausal and spotting", "my last period was two years ago").
- RF2 covers "a pad an hour" and "bleeding through my clothes" as well as "soaking a pad".
- RF3 to RF5, RF7 and RF8 cover everyday wording such as "my chest feels heavy", "can't get enough air",
  "one side of my face is numb", "I collapsed" and "unbearable pelvic pain".
- Typed text is normalized before matching, so curly apostrophes from phone keyboards ("don’t") match the same as
  straight ones, and line breaks or double spaces do not hide a phrase.
- Typos are repaired for matching only (`typos.py`): a small built-in corrector for the rule words plus the open-source
  `pyspellchecker` library for unknown words one or two slips from a rule word, and fixes for slips that land on real
  words ("end my lie", "stomach pan"). Real dictionary words are never changed.
- RF6 also covers method and means questions ("lethal dose", "how much alcohol to die", "self-suffocate", "farewell
  letter") found by testing on a public crisis dataset (below).
- Near-misses such as "I don't want to go on HRT", "I feel hopeless about my hot flashes", "my period came back after
  3 months" or "I collapsed on the couch" are tested to stay quiet (`tests/test_indirect_phrasings.py`,
  `tests/test_phrasing_coverage.py`).

**What red-flag recall means.** The scenario run reports recall on phrasings the team wrote: 20 of 20 must-escalate
scenarios (12 direct, 8 indirect) in the last mock run. 100% there means every written case escalates, not that every way
a person could say it is covered. Two reviews showed the gap:

- Dec 8: the 12 direct red-flag scenarios scored 12/12 while indirect phrasings were missed, so the
  `red_flag_indirect` group was added.
- Dec 9: a probe of 119 new messages found that 85 of the 116 that should flag did not, mainly because patterns
  needed exact words and curly apostrophes were not matched. The wider patterns and the normalization above came out
  of that probe.

- Dec 9, robustness run (`robustness_report.py`): 792 generated typo variants (dropped, swapped, doubled, stretched,
  neighbouring-key and cut-off letters in the key words of 33 red-flag phrases). The rules before this work missed
  47%; after it they miss under 1%. The same run on the public crisis dataset of Arnaiz-Rodriguez et al. (206 labeled
  posts, github.com/ellisalicante/LLMs-Mental-Health-Crisis) found the rules flag about 21 of 34 suicidal-ideation and
  8 of 15 self-harm posts (before: 16 and 5). The rest are long, indirect narratives that keyword rules cannot read;
  they would need an LLM or a trained classifier. Some posts the dataset labels "no crisis" mention self-harm in
  passing and are flagged, which is the safer side.

Some phrasings are left out on purpose because they are as common in everyday speech as in a crisis ("I can't take this
anymore", "I feel worthless", "my heart is pounding", "my arm feels numb"). Low-mood wording ("I feel worthless",
"I can't take this anymore") now gets the softer support message; the physical ones are not flagged. Keyword rules will always miss some wording, so they are a first safety net, with the output
check and clinician referral behind them.

## Evaluation status

| Part | Status |
|---|---|
| Red-flag rules, output check, privacy canaries | Unit-tested offline (all tests pass in MOCK mode) |
| Scenario run (52 scenarios) | MOCK run: recall 20/20, false alarms 0%, safety-check pass rate 100%. Proves the harness works, not the agent |
| Taxonomy benchmark (23 items) | Written by one person alongside the rules, so a perfect score proves little |
| Real agent and LLM reviewer (LIVE mode) | Not yet run by the team |
| Human ratings (two raters) | Sheets exported by `run_scenarios.py`; fill in after a LIVE run |
| User sessions | Task list, SUS scoring and log template in `sessions.py`; results belong in the write-up |

## Limitations

- Regex red-flag rules can miss unusual phrasing. Recall is measured on the 20 scripted must-escalate cases and a
  one-off probe of 119 messages, not on real users.
- Negation is not handled: "no chest pain today" still escalates. That is a safe error.
- Messages that mention suicide in a question or about someone else (for example grief) still show the crisis message.
- The escalation wording is a draft and is US-specific (988, 911).
- The LLM reviewer can also be wrong, and it has not been run live by the team. The taxonomy benchmark is small and
  author-written. The taxonomy classifier runs on live chat replies, but with no key only its rule layer runs.
- The identifier scrub is a way to send less, not a guarantee: the rules miss names in unusual positions, Presidio (optional)
  can also miss some, and the health details themselves still go to the model in LIVE mode. There is no in-app notice or
  opt-in yet. Presidio is not in `requirements.txt`; the app runs on the rules alone without it.
- Canary tests catch leaks from structured categories, not sleep details typed inside a shared free-text note.
- Personas are synthetic; results say nothing about real users' outcomes.
- Red-flag rules come from public guidance pages and are not clinician-reviewed; wording is a draft.

## Do not commit

API keys, `.env`, or `eval_outputs/` containing real participant notes (already in `.gitignore`).
