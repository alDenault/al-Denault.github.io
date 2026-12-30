"""Synthetic earlier chats for the demo.

How it works
  * WHAT the chats say lives in demo_chats.json (the scripts, the cited fact per symptom, the "something to try" lines).
    Edit wording there, not here.
  * WHICH chats a persona gets, and the NUMBERS in them, come from that persona's own logs, computed here with the
    app's analytics as the logs looked on the day of each chat. That keeps the history in step with the Log tab
    (the personas' logs are generated from calendar dates, so the numbers must be filled in from the data).
  * WHEN: once, when a demo sandbox is created (db.create, after the persona's logs are loaded: Reset, persona switch,
    a new visitor). The result is SAVED in that sandbox's database: chat_messages (origin='demo') for the chat screen,
    and one chat_summaries row per conversation (no numbers) as the agent's memory. A marker in demo_flags records that
    this ran, even when nothing was added, so a brand-new user's history stays empty after she starts logging.
    Opening the chat only reads the saved rows; nothing is regenerated.

Conversations, each only if her data supports it: a check-in about a day she really logged; a question about her
strongest pattern (sleep, a tagged trigger, a rising symptom) or her most frequent symptom; a note to her partner; a
question about HRT; and, only if her journal logs severe heavy bleeding with a note, the real red-flag reply.
"""
import datetime as dt
import json
import pathlib

from . import analytics as A
from . import safety

UID = "u_diane"
SEV = {1: "mild", 2: "moderate", 3: "severe"}
SCRIPTS = json.loads(pathlib.Path(__file__).with_name("demo_chats.json").read_text())
SYMPTOM_FACT = {k: tuple(v) for k, v in SCRIPTS["symptom_facts"].items()}
TRY = {k: v for k, v in SCRIPTS["try"].items() if not k.startswith("_")}
SLEEPY = {"Night sweats", "Hot flashes", "Night wakings", "Sleep disturbances", "Fatigue"}
FLAG = "demo_history_done"


def _hm(minutes):
    h, m = divmod(int(round(minutes)), 60)
    return f"{h}h {m:02d}m"


def _low(x):
    return x[:1].lower() + x[1:]


def _names(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _first(conn, uid, default):
    row = conn.execute("SELECT display_name FROM users WHERE id=?", (uid,)).fetchone()
    return row[0].split()[0] if row and row[0] else default


def _nearest_logged_day(conn, day: dt.date, back=6):
    for k in range(back + 1):
        e = A.entry(conn, UID, day - dt.timedelta(days=k))
        if e and e["symptoms"]:
            return day - dt.timedelta(days=k), e
    return None, None


def _note_prefix(conn, day: dt.date) -> str:
    """That day's own journal note, so the chat visibly matches her log."""
    e = A.entry(conn, UID, day)
    return f"{e['note']} " if e and e.get("note") else ""


def _fact(symptom):
    kg, text = SYMPTOM_FACT.get(symptom, (None, None))
    return f" {text} [{kg}]." if kg else ""


def _conv(name, day, values, summary=True):
    """One conversation from a script in demo_chats.json, with its {placeholders} filled from her data."""
    s = SCRIPTS[name]
    return dict(day=day, time=s["time"], mode=s["mode"],
                summary=s["summary"].format(**values) if summary else None,
                turns=[(role, text.format(**values)) for role, text in s["turns"]])


def _pattern_chat(conn, t0):
    """A question about the strongest pattern in her logs on some day 8-16 days ago, answered with her numbers."""
    best = None
    for k in range(8, 17):
        d = t0 - dt.timedelta(days=k)
        pats = [p for p in A.insight_patterns(conn, UID, as_of=d) if p["kind"] in ("sleep_link", "trigger_link", "rising")]
        if pats and (not best or pats[0]["score"] > best[1]["score"]):
            best = (d, pats[0])
    if best:
        d, p = best
        s = p["symptom"]
        v = dict(p, symptom=_low(s), fact=_fact(s))
        if p["kind"] == "sleep_link":
            sc = SCRIPTS["pattern_sleep_link"]
            v.update(avg_with=_hm(p["avg_with"]), avg_without=_hm(p["avg_without"]), tip=TRY.get(s, SCRIPTS["try"]["_default"]))
            v["question"] = (sc["question_sleepy"] if s in SLEEPY else sc["question_other"]).format(**v)
            return _conv("pattern_sleep_link", d, v)
        if p["kind"] == "trigger_link":
            tg = p["trigger"]
            if tg in ("Caffeine", "Alcohol") and s not in SLEEPY:   # no sleep claim for a symptom that isn't about sleep
                tip = SCRIPTS["try"]["_less_of_tag"].format(trigger=tg.lower())
            else:
                tip = TRY.get(tg) or TRY.get(s, TRY["Stress"])
            v.update(trigger=tg.lower(), tip=tip)
            return _conv("pattern_trigger_link", d, v)
        v.update(tip=TRY.get(s, SCRIPTS["try"]["_default"]))
        return _conv("pattern_rising", d, v)
    # no clear pattern: her most frequent symptom over two weeks, if there is a cited fact for it
    d = t0 - dt.timedelta(days=SCRIPTS["symptom_question"]["days_ago"])
    top = [x for x in A.symptom_frequency(conn, UID, *A.window(14, d)) if x["short"] in SYMPTOM_FACT]
    if not top:
        return None
    s = top[0]["short"]
    return _conv("symptom_question", d, dict(symptom=_low(s), days=top[0]["days"], fact=_fact(s)))


def _conversations(conn, t0: dt.date):
    convs = []
    if not conn.execute("SELECT 1 FROM journal_entries je WHERE user_id=? AND EXISTS "
                        "(SELECT 1 FROM entry_symptoms es WHERE es.entry_id = je.id)", (UID,)).fetchone():
        return convs                                        # a brand-new user has no earlier chats

    # 1. Safety escalation, ONLY on a day her journal logs severe heavy bleeding, in the words of that day's note.
    #    The reply is the real red-flag rule's wording, not a script.
    bleed = [e for e in A.entries(conn, UID, t0 - dt.timedelta(days=90), t0)
             if any(s["name"] == "Heavy periods / flooding" and s["severity"] == 3 for s in e["symptoms"]) and e["note"]]
    matches = safety.red_flags(bleed[0]["note"]) if bleed else []
    if matches:
        convs.append(dict(day=A.d(bleed[0]["date"]), time="14:20", mode="escalation", summary=None, turns=[
            ("user", bleed[0]["note"]), ("assistant", safety.escalation(matches))]))

    # 2. Daily check-in: logs exactly what her journal shows for that day.
    d, e = _nearest_logged_day(conn, t0 - dt.timedelta(days=SCRIPTS["checkin"]["days_ago"]))
    if e:
        said = _names([f"{s['short'].lower()} ({SEV[s['severity']]})" for s in e["symptoms"][:3]])
        convs.append(_conv("checkin", d, dict(said=said, said_cap=said[0].upper() + said[1:], mood=e["mood"] or "okay",
                                              note=f" Note: {e['note']}" if e["note"] else "",
                                              note_saved=", and your note" if e["note"] else "")))

    # 3. A question about the strongest pattern in her logs at the time (or her most frequent symptom).
    c = _pattern_chat(conn, t0)
    if c:
        convs.append(c)

    # 4. "Write for me": a note to her partner from her two weeks of logs.
    d = t0 - dt.timedelta(days=SCRIPTS["note_to_partner"]["days_ago"])
    top = A.symptom_frequency(conn, UID, *A.window(14, d), limit=2)
    if top:
        sl = A.sleep_average(conn, UID, *A.window(14, d))
        convs.append(_conv("note_to_partner", d, dict(
            me=_first(conn, UID, "Diane"), partner=_first(conn, "u_mark", "Mark"), note_prefix=_note_prefix(conn, d),
            had=_names([f"{_low(x['short'])} on {x['days']} day{'s' if x['days'] != 1 else ''}" for x in top]),
            sleep=f", and my tracker shows I'm averaging about {_hm(sl['avg_minutes'])} of sleep" if sl["nights_tracked"] >= 5 else "")))

    # 5. Medication question: no personal advice, general information with a source, points to her doctor.
    d = t0 - dt.timedelta(days=SCRIPTS["hrt"]["days_ago"])
    convs.append(_conv("hrt", d, dict(note_prefix=_note_prefix(conn, d))))
    return convs


def done(conn) -> bool:
    conn.execute("CREATE TABLE IF NOT EXISTS demo_flags (name TEXT PRIMARY KEY)")
    return bool(conn.execute("SELECT 1 FROM demo_flags WHERE name=?", (FLAG,)).fetchone())


def seed_history(conn, t0: dt.date):
    """Build the demo conversations from her logs and SAVE them (chat_messages + chat_summaries). Runs once per
    sandbox and records that it ran, even when it added nothing."""
    if done(conn):
        return
    conn.execute("INSERT INTO demo_flags(name) VALUES (?)", (FLAG,))
    for c in sorted(_conversations(conn, t0), key=lambda c: c["day"]):
        hh, mm = map(int, c["time"].split(":"))
        start = dt.datetime.combine(c["day"], dt.time(hh, mm))
        ids = []
        for k, (role, text) in enumerate(c["turns"]):
            at = (start + dt.timedelta(minutes=k)).isoformat(timespec="minutes")
            ids.append(conn.execute("INSERT INTO chat_messages(user_id, role, content, mode, summarized, origin, created_at) "
                                    "VALUES (?,?,?,?,1,'demo',?)", (UID, role, text, c["mode"], at)).lastrowid)
        if c["summary"]:                     # red-flag conversations are never kept in the agent's memory
            conn.execute("INSERT INTO chat_summaries(user_id, summary, from_id, to_id, created_at) VALUES (?,?,?,?,?)",
                         (UID, c["summary"], ids[0], ids[-1], start.isoformat(timespec="minutes")))
