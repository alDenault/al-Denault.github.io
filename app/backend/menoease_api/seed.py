"""Synthetic demo persona: Diane Morales, 49, and the two family members she shares with.

EVERYTHING HERE IS SYNTHETIC. The generator is deterministic (fixed random seed), and dates are relative to
"today" so the demo always shows the last 10 weeks. Today itself is left empty so a visitor can log it.

The story the data tells (so the demo has something real to find):
  * hot flashes and night sweats become more frequent and stronger over the last 3 weeks
  * on mornings after night sweats, the simulated tracker shows about an hour less sleep
  * brain fog, fatigue and irritability rise in stressful (grading) weeks
  * afternoon coffee and wine make same-day hot flashes / night sweats more likely
  * a 4-day logging gap (long weekend away) stays missing, and 2 wearable days never synced
  * one heavy-bleeding day ~9 weeks ago is flagged in visit prep as something to discuss with a clinician
"""
import datetime as dt
import json
import os
import random

DAYS = 70

SYMPTOMS = {
    "Skin and hair": ["Body odor changes", "Dry / itchy skin", "Dry eyes", "Hair loss / thinning", "Nail changes", "Skin changes"],
    "Digestive system": ["Bloating", "Dental problems", "Dry mouth", "Metallic taste", "Nausea", "Weight gain"],
    "Menstrual cycle or genitourinary system": [
        "Bladder sensitivity / urinary urgency", "Breast tenderness", "Heavy periods / flooding", "Irregular periods",
        "Low libido / low sex drive", "Painful sex (dyspareunia)", "Spotting (irregular bleeding)", "Urinary incontinence",
        "Urinary tract infections (UTIs)", "Vaginal dryness"],
    "Mind and cognition": ["Brain fog", "Confusion / mental confusion", "Difficulty concentrating", "Memory problems"],
    "Mood and sense of self": ["Anxiety", "Depression / low mood", "Irritability", "Lack of confidence", "Mood swings", "Panic attacks", "Rage / anger"],
    "Musculoskeletal system": ["Cramps", "Joint pain", "Muscle aches / pain"],
    "Nervous system": [
        "Burning mouth / tongue", "Dizziness", "Electric shock sensations", "Formication (crawling skin sensation)", "Headaches",
        "Heart palpitations", "Hot flashes / hot flushes", "Migraines", "Night sweats", "Tinnitus / ringing in ears"],
    "Others": ["Fatigue", "Insomnia / sleep disturbances", "Night wakings", "Vivid dreams"],
}
COMMON = {"Hot flashes / hot flushes", "Night sweats", "Insomnia / sleep disturbances", "Night wakings", "Brain fog",
          "Difficulty concentrating", "Fatigue", "Irritability", "Anxiety", "Mood swings", "Depression / low mood",
          "Joint pain", "Headaches", "Irregular periods", "Vaginal dryness", "Bladder sensitivity / urinary urgency"}
TRIGGERS = ["Stress", "Caffeine", "Alcohol", "Spicy food", "Poor sleep", "Exercise", "Travel", "Warm room"]

USERS = [
    ("u_diane", "Diane Morales", "primary", None, 49, "High school teacher, late 40s. Tracks symptoms and shares with family."),
    ("u_mark", "Mark Morales", "recipient", "Husband", 52, "Starts with symptoms, sleep and mood. Weekly summary on Sundays."),
    ("u_sofia", "Sofia Morales", "recipient", "Daughter", 20, "Away at college. Sees her mood check-ins only."),
]
PERMISSIONS = {
    "u_mark": ("live", ["symptoms", "sleep", "mood"]),
    "u_sofia": ("live", ["mood"]),
}
NOTES = {
    -1: "Woke up twice drenched. Tired and foggy at work.",
    -3: "Hot flash in the middle of class, had to step out for a minute.",
    -6: "Grading all weekend. Short fuse with everyone.",
    -16: "Period started, lighter than last time.",
    -20: "Good walk with Mark, slept better.",
    -33: "Forgot words in a meeting. Frustrating.",
    -45: "Knee and hands ache in the morning.",
    -63: "Very heavy day, soaked through a pad in about an hour twice.",
}


def today() -> dt.date:
    """Demo clock. Set MENOEASE_TODAY=YYYY-MM-DD to pin it (tests do)."""
    pinned = os.environ.get("MENOEASE_TODAY")
    return dt.date.fromisoformat(pinned) if pinned else dt.date.today()


def seed(conn):
    rng = random.Random(4070)
    t0 = today()
    now = dt.datetime.combine(t0, dt.time(8, 12)).isoformat(timespec="minutes")

    conn.executemany("INSERT INTO users(id, display_name, role, relationship, age, blurb) VALUES (?,?,?,?,?,?)", USERS)
    sid = {}
    for cat, names in SYMPTOMS.items():
        for name in names:
            cur = conn.execute("INSERT INTO symptoms(name, category, is_common) VALUES (?,?,?)", (name, cat, int(name in COMMON)))
            sid[name] = cur.lastrowid
    tid = {}
    for name in TRIGGERS:
        tid[name] = conn.execute("INSERT INTO triggers(name) VALUES (?)", (name,)).lastrowid
    focus = [sid["Hot flashes / hot flushes"], sid["Night sweats"], sid["Brain fog"], sid["Fatigue"]]
    conn.execute("INSERT INTO profiles(user_id, occupation, wearable_source, focus_symptoms, birth_year, stage, goals, onboarded_at) "
                 "VALUES ('u_diane', 'High school teacher', 'Fitbit (simulated)', ?, ?, 'perimenopause', ?, ?)",
                 (json.dumps(focus), t0.year - 49, json.dumps(["understand_patterns", "share_family", "prepare_visit"]), now))
    # Demo sign-in: every persona has an email and the published demo password (auth.DEMO_PASSWORD).
    from . import auth
    for uid, email in auth.DEMO_EMAILS.items():
        conn.execute("INSERT INTO credentials(user_id, email, password_hash) VALUES (?,?,?)", (uid, email, auth.demo_password_hash()))
        auth.record_consents(conn, uid, ["terms", "health_data", "not_medical_advice"] if uid == "u_diane" else ["terms", "recipient_privacy"])

    stress_days = set(range(-56, -51)) | set(range(-28, -23)) | set(range(-7, -1))
    gap = set(range(-12, -8))                              # long weekend away: no journal entries
    wearable_missing = {-30, -11}                          # tracker not synced
    period = {-64: "medium", -63: "heavy", -62: "medium", -61: "light", -60: "spotting",
              -17: "light", -16: "light", -15: "spotting"}

    for offset in range(-DAYS, 0):
        day = (t0 + dt.timedelta(days=offset)).isoformat()
        recent = offset >= -21                             # the last 3 weeks are worse
        stress = offset in stress_days
        caffeine = rng.random() < (0.55 if stress else 0.3)
        alcohol = rng.random() < (0.3 if offset % 7 in (5, 6) else 0.08)
        hf_p = (0.85 if recent else 0.45) + (0.1 if caffeine else 0)
        ns_p = (0.6 if recent else 0.25) + (0.2 if alcohol else 0)
        night_sweats = rng.random() < ns_p

        # wearable: sleep ending this morning
        if offset not in wearable_missing:
            sleep = rng.gauss(432, 22) - (62 if night_sweats else 0) - (15 if stress else 0)
            conn.execute(
                "INSERT INTO wearable_daily VALUES ('u_diane', ?, ?, ?, ?, ?, 'synthetic', ?)",
                (day, int(sleep), rng.randint(3, 5) if night_sweats else rng.randint(0, 2),
                 int(rng.gauss(63, 1.5) + (3 if night_sweats else 0)), int(max(1500, rng.gauss(6800, 1800))),
                 f"{day}T08:{rng.randint(0, 59):02d}"))

        if offset in gap or (offset not in NOTES and offset not in period and rng.random() < 0.1):
            continue                                       # missing journal day stays missing

        logged = {}
        if rng.random() < hf_p:
            sev = 3 if (recent and rng.random() < 0.45) else (2 if rng.random() < 0.55 else 1)
            logged["Hot flashes / hot flushes"] = (sev, rng.randint(2, 4) + 2 * (sev - 1))
        if night_sweats:
            logged["Night sweats"] = (2 if recent and rng.random() < 0.6 else 1, None)
            if rng.random() < 0.6:
                logged["Night wakings"] = (2, None)
        if rng.random() < (0.75 if stress else 0.3) + (0.15 if night_sweats else 0):
            logged["Brain fog"] = (2 if stress else 1, None)
        if rng.random() < (0.7 if night_sweats else 0.25):
            logged["Fatigue"] = (2 if night_sweats else 1, None)
        if rng.random() < (0.6 if stress else 0.12):
            logged["Irritability"] = (2 if stress else 1, None)
        if rng.random() < 0.15:
            logged["Joint pain"] = (1, None)
        if rng.random() < 0.08:
            logged["Anxiety"] = (1, None)
        if rng.random() < 0.06:
            logged["Headaches"] = (1, None)
        if offset == -63:
            logged["Heavy periods / flooding"] = (3, None)
        if offset in (-64, -17):
            logged["Irregular periods"] = (1, None)

        burden = sum(s for s, _ in logged.values())
        mood = "difficult" if burden >= 11 or (stress and burden >= 9) else ("okay" if burden >= 5 else "good")
        sleep_q = "poor" if night_sweats and rng.random() < 0.5 else ("interrupted" if night_sweats else "restful")
        cur = conn.execute(
            "INSERT INTO journal_entries(user_id, entry_date, mood, sleep_quality, period_flow, note, created_at, updated_at) "
            "VALUES ('u_diane', ?, ?, ?, ?, ?, ?, ?)",
            (day, mood, sleep_q, period.get(offset, "none"), NOTES.get(offset), f"{day}T21:30", f"{day}T21:30"))
        eid = cur.lastrowid
        conn.executemany("INSERT INTO entry_symptoms VALUES (?,?,?,?)",
                         [(eid, sid[n], s, e) for n, (s, e) in logged.items()])
        trig = [n for n, on in (("Stress", stress), ("Caffeine", caffeine), ("Alcohol", alcohol),
                                ("Poor sleep", sleep_q == "poor"), ("Exercise", rng.random() < 0.25)) if on]
        conn.executemany("INSERT INTO entry_triggers VALUES (?,?)", [(eid, tid[n]) for n in trig])

    for uid, (mode, cats) in PERMISSIONS.items():
        rid = conn.execute("INSERT INTO share_recipients(owner_id, recipient_user_id, mode, created_at) VALUES ('u_diane', ?, ?, ?)",
                           (uid, mode, now)).lastrowid
        conn.executemany("INSERT INTO share_permissions VALUES (?,?,1)", [(rid, c) for c in cats])
        conn.execute("INSERT INTO audit_log(owner_id, actor_id, action, detail, at) VALUES ('u_diane', ?, 'invite.accepted', ?, ?)",
                     (uid, json.dumps({"recipient_id": rid, "mode": mode, "categories": cats}), now.replace("T", " ")))
