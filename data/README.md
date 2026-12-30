# MenoEase data (Alanna)

Two kinds of data feed MenoEase. **Neither contains any real person's records in this repo.**

| Folder | What it is | Used by |
|---|---|---|
| `synthetic/` | Generators for the synthetic demo personas: daily symptom journals, mood, cycle, and a simulated wearable feed (sleep, resting heart rate, steps). | The app, when a demo sandbox is created or the showcase persona picker is used |
| `swan/` | The data dictionary and cleaning scripts for SWAN (Study of Women's Health Across the Nation), a long-running study of women through menopause. | The agent, to answer population questions ("how common is this at my age?") |

## `synthetic/`: demo personas and wearable data

Everything here is **generated**. Values are made to look realistic (weekly rhythm, slow drift, noise, runs of
missing nights, and night-sweat nights that also show worse sleep and a higher resting heart rate), but none of it
comes from a real person or a real device.

| File | What it does |
|---|---|
| `wearables.py` | Generates daily sleep minutes, resting heart rate and steps for each persona, and returns the night-sweat dates so the journal can log the same days. |
| `load_personas.py` | Builds a persona's journal (symptoms, severity, mood, cycle) on top of the wearable data and writes it into an app sandbox database. Defines `CATALOG`, the list shown in the persona picker. |

The app imports `load_personas.py` directly (`app/backend/menoease_api/db.py`), so you do not need to run anything
for the demo. A persona replaces the main user's (Diane's) records inside one browser's sandbox; recipients and
sharing settings stay the same. The personas are:

| id | Story |
|---|---|
| `sleep_disrupted` | Frequent night sweats and poor sleep; wears her watch most nights |
| `variable_cycle` | Irregular cycle, occasional hot flushes and mood swings |
| `mood_heavy` | Low mood, anxiety and trouble concentrating; logs every few days |
| `low_symptom` | Logs rarely; few symptoms, steady sleep, very active |
| `sparse_wearer` | Wears her watch about 40% of nights; mixed symptoms |
| `skin_gut` | Hair thinning, dry skin, nausea and bloating; classic symptoms are rare |
| `aches_dizzy` | Joint and muscle pain, dizziness, ringing in the ears; few hot flushes |
| `new_user` | Just signed up: no logs and no wearable data, starts with onboarding |

The original "Diane" story (hot flushes and night sweats worsening over three weeks) is seeded separately by
`app/backend/menoease_api/seed.py`.

Run them on their own (from the repo root, with the app's virtual environment active):

```bash
python3 data/synthetic/wearables.py       # writes data/synthetic/wearable_<persona>.csv (git-ignored) and prints a summary
python3 data/synthetic/load_personas.py   # self-test: loads every persona into throwaway sandboxes
```

The app shows this wearable feed as "Fitbit data connected" (or Apple Health). **That connection is simulated:** no
real Apple Health or Fitbit account is ever linked.

## `swan/`: SWAN dictionary and cleaning

The SWAN data itself is **not in the repo**: the ICPSR terms of use do not allow sharing it. What is committed is
`dictionary.csv`, a description of every SWAN variable (table, column, type, description, possible values,
missing-value codes, visit number), plus scripts that prepared and checked it.

To use SWAN locally you need the 13 SWAN study files from [ICPSR](https://www.icpsr.umich.edu/) (free account and
data-use agreement). Then, from the repo root:

```bash
python3 agent/build_swan_db.py "/path/to/swan data"    # ~40 s, writes data/raw/swandataset.db (git-ignored)
```

That script loads each study into the table name used in `dictionary.csv` and adds `clean_*` tables in which SWAN's
missing-value codes (such as -9, -8, -7, -1) and blank text are set to NULL, using the same rules as
`build_clean_views.py`.

| Script | What it does |
|---|---|
| `prepare_dictionary.py` | Adds the `available`, `missing_codes` and `visit_no` columns to `dictionary.csv`. |
| `fix_possible_values.py` | Repairs the "possible values" text where it disagrees with the data; keeps the original in `possible_values_original`. |
| `review_repairs.py` | Prints a random sample of repaired rows for a manual check. |
| `build_clean_views.py` | Original version of the missing-code cleaning (as views); `agent/build_swan_db.py` now builds the same as tables. |
| `audit_db.py`, `verify_views.py`, `check_values.py`, `check_ages.py` | Sanity checks on the built database: tables present, missing codes removed, value ranges and ages plausible. |
| `find_vars.py` | Search the dictionary: `python3 data/swan/find_vars.py hot flash`. |

Run them from the repo root. The check scripts and `fix_possible_values.py` need `data/raw/swandataset.db`; the
others only read `dictionary.csv`. Without that database the app and
agent still work; the agent just cannot answer SWAN questions.
