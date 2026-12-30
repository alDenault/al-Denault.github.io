"""Load a SYNTHETIC persona (journal + wearable + age) into a MenoEase app sandbox database.

The app treats u_diane as its primary user, so a persona REPLACES her records inside one sandbox and leaves
recipients, permissions and the agent unchanged. Run as a script it is a self-test on throwaway sandboxes:

    python data/synthetic/load_personas.py
"""
import datetime as dt
import json
import os
import random
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (ROOT / "app" / "backend", ROOT, HERE):
    sys.path.insert(0, str(p))

from wearables import PERSONAS, generate  # noqa: E402

OWNER = "u_diane"        # the app's primary user id
EMPTY = {"new_user": dict(age=47)}      # just signed up: no journal entries, no wearable data
DAYS = 70                # same window as the app's demo seed
FLOW = ["medium", "medium", "light", "light", "spotting"]    # no 'heavy': the app flags heavy days for clinicians

# log_rate: chance a day is logged. symptoms: chance per logged day. sweat_extra: extra chance on night-sweat days.
# sev: weights for mild/moderate/severe. okay_at/difficult_at: symptom burden that sets the mood.
JOURNAL = {
    "sleep_disrupted": dict(log_rate=0.92, sev=[3, 5, 2], okay_at=4, difficult_at=8, cycle=None,
        symptoms={"Hot flashes / hot flushes": 0.45, "Insomnia / sleep disturbances": 0.40, "Fatigue": 0.30,
                  "Brain fog": 0.20, "Irritability": 0.15, "Night wakings": 0.05},
        sweat_extra={"Night wakings": 0.65, "Fatigue": 0.35}),
    "variable_cycle": dict(log_rate=0.90, sev=[5, 4, 1], okay_at=3, difficult_at=6, irregular=True,
        cycle=("gaps", [24, 38, 29, 44, 27, 35]),
        symptoms={"Hot flashes / hot flushes": 0.12, "Mood swings": 0.25, "Irritability": 0.20,
                  "Breast tenderness": 0.10, "Headaches": 0.10},
        sweat_extra={"Fatigue": 0.30}),
    "mood_heavy": dict(log_rate=0.65, sev=[3, 5, 2], okay_at=2, difficult_at=4, cycle=("regular", 29),
        symptoms={"Depression / low mood": 0.35, "Anxiety": 0.30, "Irritability": 0.30,
                  "Difficulty concentrating": 0.25, "Insomnia / sleep disturbances": 0.25,
                  "Mood swings": 0.20, "Hot flashes / hot flushes": 0.08},
        sweat_extra={"Fatigue": 0.30}),
    "low_symptom": dict(log_rate=0.65, sev=[7, 3, 0], okay_at=3, difficult_at=6, cycle=None,
        symptoms={"Hot flashes / hot flushes": 0.06, "Joint pain": 0.10, "Vaginal dryness": 0.08},
        sweat_extra={"Fatigue": 0.30}),
    "sparse_wearer": dict(log_rate=0.55, sev=[4, 4, 2], okay_at=4, difficult_at=7, cycle=None,
        symptoms={"Hot flashes / hot flushes": 0.25, "Fatigue": 0.20, "Joint pain": 0.15, "Brain fog": 0.15,
                  "Insomnia / sleep disturbances": 0.15},
        sweat_extra={"Fatigue": 0.30}),
    "skin_gut": dict(log_rate=0.80, sev=[5, 4, 1], okay_at=3, difficult_at=6, cycle=("regular", 30),
        symptoms={"Hair loss / thinning": 0.30, "Nausea": 0.20, "Dry / itchy skin": 0.25, "Bloating": 0.20,
                  "Fatigue": 0.08, "Mood swings": 0.06, "Spotting (irregular bleeding)": 0.03},
        sweat_extra={"Fatigue": 0.30}),
    "aches_dizzy": dict(log_rate=0.75, sev=[3, 5, 2], okay_at=4, difficult_at=7, cycle=None,
        symptoms={"Joint pain": 0.35, "Muscle aches / pain": 0.25, "Headaches": 0.12, "Dizziness": 0.12,
                  "Tinnitus / ringing in ears": 0.10, "Fatigue": 0.10, "Mood swings": 0.05,
                  "Hot flashes / hot flushes": 0.04},
        sweat_extra={"Fatigue": 0.30}),
}
NAMES = list(PERSONAS) + list(EMPTY)    # everything the loader (and the picker) can load
# Labels for the demo's persona picker (shown in the dropdown). Keys must match NAMES.
CATALOG = {
    "sleep_disrupted": dict(label="Sleep-disrupted, 51", blurb="Frequent night sweats and poor sleep. Wears her watch most nights."),
    "variable_cycle":  dict(label="Changing cycle, 46", blurb="Irregular cycle, occasional hot flushes and mood swings."),
    "mood_heavy":      dict(label="Mood-heavy, 49", blurb="Low mood, anxiety and trouble concentrating. Logs every few days."),
    "low_symptom":     dict(label="Few symptoms, 56", blurb="Logs rarely. Few symptoms, steady sleep, very active."),
    "sparse_wearer":   dict(label="Sparse tracker, 53", blurb="Wears her watch about 40% of nights. Mixed symptoms."),
    "skin_gut":        dict(label="Skin and gut changes, 48", blurb="Hair thinning, dry skin, nausea and bloating. Classic symptoms are rare."),
    "aches_dizzy":     dict(label="Aches and dizziness, 54", blurb="Joint and muscle pain, dizziness, ringing in the ears. Few hot flushes."),
    "new_user":        dict(label="Just signed up, 47", blurb="No logs and no wearable yet. Starts with onboarding."),
}

def wearable_rows(name, start, end, seed):
    """wearable_daily rows in the app's format. The night-sweat dates come from the generator, so the journal agrees."""
    res = generate(name, start, end, seed)
    rng = random.Random(f"{seed}-{name}-extra")
    sweat = set(res["sweat_dates"])
    rows = [(OWNER, r["summary_date"], r["sleep_minutes"],
             rng.randint(3, 5) if r["summary_date"] in sweat else rng.randint(0, 2),
             r["resting_hr"], r["steps"], "synthetic", f"{r['summary_date']}T08:{rng.randint(0, 59):02d}")
            for r in res["wearable"]]
    return rows, res["sweat_dates"]


def period_flows(rng, start, end, cycle):
    flows, starts = {}, set()
    if not cycle:
        return flows, starts
    kind, val = cycle
    day = start + dt.timedelta(days=rng.randint(0, 10))
    i = 0
    while day <= end:
        starts.add(day.isoformat())
        for j, flow in enumerate(FLOW):
            x = day + dt.timedelta(days=j)
            if x <= end:
                flows[x.isoformat()] = flow
        gap = val[i % len(val)] if kind == "gaps" else int(round(rng.gauss(val, 1.5)))
        day += dt.timedelta(days=max(21, gap))
        i += 1
    return flows, starts


def build_journal(name, start, end, sweat_dates, seed):
    spec = JOURNAL[name]
    rng = random.Random(f"{seed}-{name}-journal")
    flows, starts = period_flows(rng, start, end, spec["cycle"])
    sweat = set(sweat_dates)
    out, day = [], start
    while day <= end:
        k = day.isoformat()
        rolled = rng.random() < spec["log_rate"]
        flow = flows.get(k, "none")
        if rolled or flow != "none":                       # period days are always logged
            is_sweat = k in sweat
            syms = {}
            if is_sweat:
                syms["Night sweats"] = (2 if rng.random() < 0.5 else 1, None)
            for s in sorted(set(spec["symptoms"]) | (set(spec["sweat_extra"]) if is_sweat else set())):
                p = spec["symptoms"].get(s, 0.0) + (spec["sweat_extra"].get(s, 0.0) if is_sweat else 0.0)
                if rng.random() < min(0.95, p):
                    sev = rng.choices([1, 2, 3], weights=spec["sev"])[0]
                    eps = rng.randint(2, 4) + 2 * (sev - 1) if s == "Hot flashes / hot flushes" else None
                    syms[s] = (sev, eps)
            if spec.get("irregular") and k in starts:
                syms["Irregular periods"] = (1, None)
            burden = sum(v[0] for v in syms.values())
            mood = "difficult" if burden >= spec["difficult_at"] else ("okay" if burden >= spec["okay_at"] else "good")
            if is_sweat:
                quality = "poor" if rng.random() < 0.5 else "interrupted"
            elif "Insomnia / sleep disturbances" in syms:
                quality = "interrupted"
            else:
                quality = "restful"
            trig = (["Poor sleep"] if quality == "poor" else []) + (["Caffeine"] if rng.random() < 0.30 else []) \
                + (["Stress"] if rng.random() < 0.15 else [])
            out.append(dict(date=k, mood=mood, sleep_quality=quality, period_flow=flow, symptoms=syms, triggers=trig))
        day += dt.timedelta(days=1)
    return out


def load_persona(conn, name, seed=42):
    """Replace u_diane's journal, wearable rows and age in this sandbox with persona `name`."""
    from menoease_api import analytics, seed as app_seed
    end = app_seed.today() - dt.timedelta(days=1)          # today stays empty, like the app's own seed
    start = end - dt.timedelta(days=DAYS - 1)
    if name in EMPTY:                                      # just signed up: nothing logged, nothing synced
        w_rows, sweat_dates, journal = [], [], []
        age = EMPTY[name]["age"]
    else:
        w_rows, sweat_dates = wearable_rows(name, start, end, seed)
        journal = build_journal(name, start, end, sweat_dates, seed)
        age = PERSONAS[name]["age"]

    ids = "SELECT id FROM journal_entries WHERE user_id=?"
    conn.execute(f"DELETE FROM entry_symptoms WHERE entry_id IN ({ids})", (OWNER,))
    conn.execute(f"DELETE FROM entry_triggers WHERE entry_id IN ({ids})", (OWNER,))
    conn.execute("DELETE FROM journal_entries WHERE user_id=?", (OWNER,))
    conn.execute("DELETE FROM wearable_daily WHERE user_id=?", (OWNER,))

    sid = {r[1]: r[0] for r in conn.execute("SELECT id, name FROM symptoms")}
    tid = {r[1]: r[0] for r in conn.execute("SELECT id, name FROM triggers")}
    conn.executemany("INSERT INTO wearable_daily(user_id, summary_date, sleep_minutes, awakenings, resting_hr, "
                     "steps, source, synced_at) VALUES (?,?,?,?,?,?,?,?)", w_rows)
    for e in journal:
        stamp = f"{e['date']}T21:30"
        eid = conn.execute(
            "INSERT INTO journal_entries(user_id, entry_date, mood, sleep_quality, period_flow, note, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (OWNER, e["date"], e["mood"], e["sleep_quality"], e["period_flow"], None, stamp, stamp)).lastrowid
        conn.executemany("INSERT INTO entry_symptoms(entry_id, symptom_id, severity, episodes) VALUES (?,?,?,?)",
                         [(eid, sid[n], s, ep) for n, (s, ep) in e["symptoms"].items()])
        conn.executemany("INSERT INTO entry_triggers(entry_id, trigger_id) VALUES (?,?)",
                         [(eid, tid[t]) for t in e["triggers"]])

    conn.execute("UPDATE users SET age=? WHERE id=?", (age, OWNER))
    conn.execute("UPDATE users SET blurb=? WHERE id=?", (CATALOG[name]["blurb"], OWNER))
    
    focus = []
    if name not in EMPTY:
        focus = [n for n, _ in sorted(JOURNAL[name]["symptoms"].items(), key=lambda kv: -kv[1])][:4]
        if PERSONAS[name]["sweat_rate"] >= 0.10:
            focus = ["Night sweats"] + focus[:3]
    conn.execute("UPDATE profiles SET focus_symptoms=? WHERE user_id=?", (json.dumps([sid[n] for n in focus]), OWNER))

    if name in EMPTY:        # just signed up: no tracker connected yet (Home shows no "connected" badge)
        conn.execute("UPDATE profiles SET wearable_source=NULL WHERE user_id=?", (OWNER,))
    if name in EMPTY:        # just signed up: nobody invited yet, so no recipients and no shared reports
        conn.execute("DELETE FROM visit_reports WHERE owner_id=?", (OWNER,))
        conn.execute("DELETE FROM users WHERE role='recipient'")     # cascades to share_recipients and permissions

    # the stored visit report for the clinician was built from the old records: rebuild it from the new ones
    row = conn.execute("SELECT appointment_date FROM visit_reports WHERE owner_id=?", (OWNER,)).fetchone()
    if row:
        payload = analytics.visit_prep(conn, OWNER, 30, row[0])
        payload["questions"] = payload["questions"][:3]
        conn.execute("UPDATE visit_reports SET period_start=?, period_end=?, payload=? WHERE owner_id=?",
                     (payload["range"][0], payload["range"][1], json.dumps(payload), OWNER))
    conn.commit()
    return dict(persona=name, wearable_days=len(w_rows), journal_days=len(journal), sweat_nights=len(sweat_dates))


def main():
    os.environ["MENOEASE_DATA_DIR"] = tempfile.mkdtemp(prefix="menoease_personas_")   # never the real sandboxes
    from menoease_api import analytics, db
    for name in NAMES:
        conn = db.connect(db.create())
        load_persona(conn, name)
        s30, e30 = analytics.window(30)
        lg = analytics.logging_stats(conn, OWNER, s30, e30)
        top = analytics.symptom_frequency(conn, OWNER, s30, e30, limit=4)
        gl = analytics.glance(conn, OWNER)
        print(f"\n{name}")
        print(f"  journal: {lg['days_logged']}/{lg['days_total']} days logged in the last 30")
        print("  top symptoms:", ", ".join(f"{x['short']} {x['days']}d" for x in top) or "none")
        print("  sleep vs night sweats:", analytics.sleep_vs_symptom(conn, OWNER, s30, e30))
        print(f"  last 7 nights: {gl['nights_missing']} missing, avg sleep {analytics.fmt_minutes(gl['avg_sleep_minutes'])}")
        print("  cycle lengths:", analytics.cycle(conn, OWNER)["cycle_lengths"] or "none logged")
        print("  flagged entries (90 days):", len(analytics.flagged_entries(conn, OWNER, *analytics.window(90))))
        conn.close()


if __name__ == "__main__":
    main()