"""The agent's tools. Every user-data tool reads through a Scope, the permission filter for this request:

  * Diane chatting with her own assistant -> all categories;
  * a weekly summary for Mark -> only the categories Diane allowed Mark (permissions.allowed_categories);
  * a Care Note -> only the items she ticked.

A tool never returns a category that is not in scope; it returns {"not_shared": [...]} instead, so the model can
say the information isn't available. All numbers come from the app's analytics engine (analytics.py) and are
pre-formatted so the model copies them instead of calculating. Missing days are reported as missing.
"""
import datetime as dt
import json

from menoease_api import analytics as A
from menoease_api import permissions as P
from menoease_api.seed import today

from . import evidence, swan

SEV_WORD = {1: "mild", 2: "moderate", 3: "severe"}


class Scope:
    def __init__(self, conn, owner_id: str, allowed: set, purpose: str, viewer_id: str | None = None):
        self.conn, self.owner, self.allowed, self.purpose = conn, owner_id, set(allowed), purpose
        self.viewer = viewer_id or owner_id
        self.log = []                                     # (tool, categories returned) for audit/tests

    @classmethod
    def owner_chat(cls, conn, owner_id):
        return cls(conn, owner_id, set(P.CATEGORIES), "owner_chat")

    @classmethod
    def for_recipient(cls, conn, owner_id, viewer_id, purpose="weekly_summary"):
        return cls(conn, owner_id, P.allowed_categories(conn, owner_id, viewer_id), purpose, viewer_id)

    def has(self, cat: str) -> bool:
        return cat in self.allowed


def hm(minutes):
    if minutes is None:
        return None
    h, m = divmod(int(round(minutes)), 60)
    return f"{h}h {m:02d}m"


def _clamp_days(days, lo=1, hi=90, default=14):
    try:
        return max(lo, min(hi, int(days)))
    except (TypeError, ValueError):
        return default


def _sev_word(avg):
    return SEV_WORD.get(int(round(avg)), "moderate") if avg is not None else None


# ---------------------------------------------------------------- user-data tools

def query_symptoms(scope: Scope, days=14, symptom: str | None = None):
    days = _clamp_days(days)
    start, end = A.window(days)
    out = dict(period=f"{start} to {end} ({days} days)", data_source="her own journal (synthetic demo data)")
    returned, not_shared = [], []
    if scope.has("symptoms") or scope.has("mood") or scope.has("cycle") or scope.has("notes"):
        lg = A.logging_stats(scope.conn, scope.owner, start, end)
        out["days_logged"] = f"{lg['days_logged']} of {lg['days_total']} days"
        out["days_not_logged"] = lg["days_total"] - lg["days_logged"]
        out["logged_today"] = lg["logged_today"]
    if scope.has("symptoms"):
        freq = A.symptom_frequency(scope.conn, scope.owner, start, end)
        out["symptoms"] = [dict(name=s["short"], days=s["days"], usual_severity=_sev_word(s["avg_severity"]),
                                worst=SEV_WORD.get(s["max_severity"])) for s in freq[:8]]
        wow = A.week_over_week(scope.conn, scope.owner)
        out["this_week_vs_last_week"] = [dict(name=s["short"], this_week_days=s["this_week"], last_week_days=s["last_week"],
                                              direction=s["direction"]) for s in wow["symptoms"]]
        trig = scope.conn.execute(
            "SELECT t.name, COUNT(*) FROM entry_triggers et JOIN triggers t ON t.id=et.trigger_id JOIN journal_entries je "
            "ON je.id=et.entry_id WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? GROUP BY t.id ORDER BY 2 DESC LIMIT 5",
            (scope.owner, str(start), str(end))).fetchall()
        out["possible_triggers_tagged"] = [dict(name=t[0], days=t[1]) for t in trig]
        out["triggers_note"] = "Triggers are what she tagged on the same day, not proven causes."
        if symptom:
            q = symptom.lower()
            match = [s for s in freq if q in s["name"].lower() or q in s["short"].lower()]
            if match:
                s = match[0]
                days_list = [dict(date=e["date"], severity=SEV_WORD[x["severity"]])
                             for e in A.entries(scope.conn, scope.owner, start, end) for x in e["symptoms"] if x["id"] == s["id"]]
                out["detail"] = dict(name=s["short"], days=s["days"], days_logged=days_list[-14:])
            else:
                out["detail"] = dict(name=symptom, days=0, note="not logged in this period")
        returned.append("symptoms")
    else:
        not_shared.append("symptoms")
    if scope.has("mood"):
        rows = scope.conn.execute("SELECT mood, COUNT(*) FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? "
                                  "AND mood IS NOT NULL GROUP BY mood", (scope.owner, str(start), str(end))).fetchall()
        m = {r[0]: r[1] for r in rows}
        out["mood_days"] = dict(good=m.get("good", 0), okay=m.get("okay", 0), difficult=m.get("difficult", 0))
        returned.append("mood")
    else:
        not_shared.append("mood")
    if scope.has("cycle"):
        c = A.cycle(scope.conn, scope.owner)
        out["cycle"] = dict(last_period_start=c["last_period_start"], days_since_last_period=c["days_since_last_period"],
                            recent_cycle_lengths_days=c["cycle_lengths"][-4:], heavy_bleeding_days=c["heavy_days"][-3:])
        returned.append("cycle")
    else:
        not_shared.append("cycle")
    if scope.has("notes"):
        notes = [dict(date=e["date"], note=e["note"]) for e in A.entries(scope.conn, scope.owner, start, end) if e["note"]]
        out["journal_notes"] = notes[-5:]
        returned.append("notes")
    if not_shared and scope.purpose != "owner_chat":
        out["not_shared"] = not_shared
    scope.log.append(("query_symptoms", returned))
    return out


def query_wearables(scope: Scope, days=7):
    days = _clamp_days(days, default=7)
    start, end = A.window(days)
    w = A.wearable(scope.conn, scope.owner, start, end)
    out = dict(period=f"{start} to {end} ({days} days)", data_source="wearable sync, SIMULATED data in this prototype")
    returned, not_shared = [], []
    if scope.has("sleep"):
        s = [v["sleep_minutes"] for v in w.values() if v["sleep_minutes"] is not None]
        out["sleep"] = dict(nights_tracked=len(s), nights_missing=days - len(s),
                            average=hm(sum(s) / len(s)) if s else None, shortest=hm(min(s)) if s else None,
                            longest=hm(max(s)) if s else None, nights_under_6h=sum(1 for x in s if x < 360))
        if scope.has("symptoms") or scope.purpose == "care_note":     # night sweats vs sleep belongs to 'sleep' in a note
            ns = A.sleep_vs_symptom(scope.conn, scope.owner, *A.window(30))
            if ns.get("enough_data"):
                out["sleep_vs_night_sweats_last_30_days"] = dict(
                    mornings_with_night_sweats=ns["n_with"], mornings_without=ns["n_without"],
                    average_sleep_with=hm(ns["avg_with"]), average_sleep_without=hm(ns["avg_without"]),
                    difference=hm(ns["difference"]),
                    note="An association in her own data, not proof of cause.")
            else:
                out["sleep_vs_night_sweats_last_30_days"] = "not enough days with both a log and a sync to compare"
        returned.append("sleep")
    else:
        not_shared.append("sleep")
    if scope.has("heart_rate"):
        hr = [v["resting_hr"] for v in w.values() if v["resting_hr"] is not None]
        out["resting_heart_rate"] = dict(days_tracked=len(hr), average_bpm=round(sum(hr) / len(hr)) if hr else None,
                                         lowest_bpm=min(hr) if hr else None, highest_bpm=max(hr) if hr else None)
        returned.append("heart_rate")
    else:
        not_shared.append("heart_rate")
    if scope.has("steps"):
        st = [v["steps"] for v in w.values() if v["steps"] is not None]
        out["steps"] = dict(days_tracked=len(st), average_per_day=f"{round(sum(st) / len(st)):,}" if st else None)
        returned.append("steps")
    else:
        not_shared.append("steps")
    synced = [v["synced_at"] for v in w.values()]
    out["last_synced"] = max(synced) if synced else None
    if not w:
        out["note"] = "No wearable data in this period."
    if not_shared and scope.purpose != "owner_chat":
        out["not_shared"] = not_shared
    scope.log.append(("query_wearables", returned))
    return out


def draft_visit_prep(scope: Scope, days=30):
    if not scope.has("symptoms"):
        return dict(not_shared=["symptoms"])
    days = _clamp_days(days, lo=7, default=30)
    v = A.visit_prep(scope.conn, scope.owner, days)
    scope.log.append(("draft_visit_prep", ["symptoms", "sleep", "heart_rate", "cycle"]))
    return dict(period=f"{v['range'][0]} to {v['range'][1]}", days_logged=f"{v['logging']['days_logged']} of {v['logging']['days_total']} days",
                symptoms=[dict(name=s["short"], days=s["days"], usual_severity=_sev_word(s["avg_severity"])) for s in v["symptoms"]],
                what_changed=v["changes"],
                sleep=dict(average=hm(v["sleep"]["avg_minutes"]), nights_under_6h=v["sleep"]["nights_under_6h"],
                           nights_tracked=v["sleep"]["nights_tracked"], nights_missing=v["sleep"]["nights_missing"]),
                resting_hr_average_bpm=v["resting_hr_avg"],
                flagged_for_clinician=[dict(date=f["date"], reason=f["reason"]) for f in v["flagged"]],
                note="Visit prep summarizes her logs for her clinician. It does not interpret them medically.")


def weekly_facts(scope: Scope) -> dict:
    """The computed facts behind a recipient's weekly summary, limited to the recipient's categories."""
    end = today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=6)
    facts = dict(week=f"{start} to {end}")
    if scope.has("symptoms"):
        top = A.symptom_frequency(scope.conn, scope.owner, start, end, limit=3)
        wow = {s["name"]: s for s in A.week_over_week(scope.conn, scope.owner, end)["symptoms"]}
        facts["top_symptoms"] = [dict(name=s["short"], days=s["days"],
                                      vs_week_before=wow.get(s["name"], {}).get("direction", "same")) for s in top]
    if scope.has("sleep"):
        w = A.wearable(scope.conn, scope.owner, start, end)
        s = [v["sleep_minutes"] for v in w.values() if v["sleep_minutes"] is not None]
        facts["sleep"] = dict(average=hm(sum(s) / len(s)) if s else None, nights_under_6h=sum(1 for x in s if x < 360),
                              nights_tracked=len(s), nights_missing=7 - len(s))
    if scope.has("mood"):
        rows = scope.conn.execute("SELECT mood, COUNT(*) FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? "
                                  "AND mood IS NOT NULL GROUP BY mood", (scope.owner, str(start), str(end))).fetchall()
        m = {r[0]: r[1] for r in rows}
        facts["mood_days"] = dict(good=m.get("good", 0), okay=m.get("okay", 0), difficult=m.get("difficult", 0))
    if scope.has("cycle"):
        c = A.cycle(scope.conn, scope.owner)
        facts["days_since_last_period"] = c["days_since_last_period"]
    if scope.has("heart_rate"):
        hr = scope.conn.execute("SELECT AVG(resting_hr) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                                (scope.owner, str(start), str(end))).fetchone()[0]
        facts["resting_hr_average_bpm"] = round(hr) if hr else None
    if scope.has("steps"):
        st = scope.conn.execute("SELECT AVG(steps) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                                (scope.owner, str(start), str(end))).fetchone()[0]
        facts["steps_average_per_day"] = f"{round(st):,}" if st else None
    scope.log.append(("weekly_facts", sorted(scope.allowed)))
    return facts


def draft_weekly_summary(scope: Scope, recipient_name: str = ""):
    """In chat: preview what a person she shares with would see this week (their permissions, not hers)."""
    row = scope.conn.execute("SELECT u.id, u.display_name, u.relationship FROM share_recipients sr JOIN users u ON u.id = sr.recipient_user_id "
                             "WHERE sr.owner_id=? AND (LOWER(u.display_name) LIKE ? OR LOWER(u.relationship) = ?)",
                             (scope.owner, f"%{recipient_name.lower().strip()}%", recipient_name.lower().strip())).fetchone()
    if row is None:
        return dict(error=f"She doesn't share with anyone called '{recipient_name}'.")
    sub = Scope.for_recipient(scope.conn, scope.owner, row["id"])
    facts = weekly_facts(sub)
    return dict(recipient=row["display_name"], relationship=row["relationship"],
                categories_they_can_see=sorted(sub.allowed) or "nothing (sharing paused, stopped or reports only)",
                facts_they_would_see=facts if sub.allowed else {})


def draft_note(scope: Scope, recipient_name: str, topics: list | None = None, goal: str = "understanding", tone: str = "warm"):
    """In chat: computed facts for a short note to someone. Only the topics she named are included."""
    wanted = {t.lower() for t in (topics or [])}
    cats = set()
    for t in wanted:
        if any(k in t for k in ("symptom", "hot", "sweat", "fog", "tired", "fatigue", "pain")):
            cats.add("symptoms")
        if "sleep" in t:
            cats.add("sleep")
        if "mood" in t:
            cats.add("mood")
        if any(k in t for k in ("period", "cycle", "bleed")):
            cats.add("cycle")
    sub = Scope(scope.conn, scope.owner, cats & scope.allowed, "care_note")
    facts = dict(symptoms=query_symptoms(sub, 14) if cats & {"symptoms", "mood", "cycle"} else None,
                 sleep=query_wearables(sub, 14) if "sleep" in cats else None)
    scope.log.extend(sub.log)
    return dict(recipient=recipient_name, goal=goal, tone=tone, included_topics=sorted(cats),
                facts={k: v for k, v in facts.items() if v},
                instructions="Write the note in her voice (first person), using only these facts. She reviews and sends it herself. "
                             "Mention that in the Share tab she can also choose which categories someone sees automatically.")


def log_today(scope: Scope, symptoms: list | None = None, mood: str | None = None, note: str | None = None):
    """Daily check-in: save what she described into today's journal entry (merged with anything already logged)."""
    if scope.purpose != "owner_chat":
        return dict(error="Only she can log her own journal.")
    t = str(today())
    catalog = scope.conn.execute("SELECT id, name FROM symptoms").fetchall()
    saved, unknown = [], []
    scope.conn.execute("INSERT INTO journal_entries(user_id, entry_date) VALUES (?,?) ON CONFLICT(user_id, entry_date) DO NOTHING",
                       (scope.owner, t))
    eid = scope.conn.execute("SELECT id FROM journal_entries WHERE user_id=? AND entry_date=?", (scope.owner, t)).fetchone()[0]
    for s in symptoms or []:
        name = str(s.get("name", "")).lower().strip()
        sev = {"mild": 1, "moderate": 2, "severe": 3}.get(str(s.get("severity", "")).lower(), s.get("severity"))
        try:
            sev = max(1, min(3, int(sev)))
        except (TypeError, ValueError):
            sev = 2
        match = next((r for r in catalog if name and (name == r[1].lower() or name in r[1].lower())), None)
        if not match:
            unknown.append(s.get("name"))
            continue
        scope.conn.execute("INSERT INTO entry_symptoms(entry_id, symptom_id, severity) VALUES (?,?,?) "
                           "ON CONFLICT(entry_id, symptom_id) DO UPDATE SET severity=excluded.severity", (eid, match[0], sev))
        saved.append(dict(name=A.short_name(match[1]), severity=SEV_WORD[sev]))
    if mood in ("good", "okay", "difficult"):
        scope.conn.execute("UPDATE journal_entries SET mood=? WHERE id=?", (mood, eid))
    if note:
        scope.conn.execute("UPDATE journal_entries SET note=TRIM(COALESCE(note,'') || ' ' || ?) WHERE id=?", (note[:500], eid))
    scope.conn.execute("UPDATE journal_entries SET updated_at=datetime('now') WHERE id=?", (eid,))
    scope.conn.commit()
    scope.log.append(("log_today", ["symptoms", "mood", "notes"]))
    return dict(date=t, saved_symptoms=saved, mood=mood if mood in ("good", "okay", "difficult") else None,
                note_saved=bool(note), not_recognized=unknown,
                tell_her="Saved to today's journal. She can review or edit it in the Journal tab.")


def set_focus_symptoms(scope: Scope, symptoms: list):
    """Onboarding: remember which symptoms she most wants to follow."""
    if scope.purpose != "owner_chat":
        return dict(error="not allowed")
    catalog = scope.conn.execute("SELECT id, name FROM symptoms").fetchall()
    ids, names = [], []
    for s in symptoms or []:
        m = next((r for r in catalog if str(s).lower() in r[1].lower()), None)
        if m and m[0] not in ids:
            ids.append(m[0])
            names.append(A.short_name(m[1]))
    scope.conn.execute("INSERT INTO profiles(user_id, focus_symptoms) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET focus_symptoms=excluded.focus_symptoms",
                       (scope.owner, json.dumps(ids)))
    scope.conn.commit()
    return dict(focus_symptoms=names)


# ---------------------------------------------------------------- knowledge tools (no personal data)

def search_evidence(scope: Scope, query: str):
    return evidence.search(query)


def swan_lookup(scope: Scope, keywords: str):
    out = swan.lookup(keywords)
    if scope.purpose == "owner_chat":                 # age is not a shareable category: only her own chat sees it
        row = scope.conn.execute("SELECT age FROM users WHERE id=?", (scope.owner,)).fetchone()
        if row and row[0]:
            out["her_age"] = row[0]
            out["age_note"] = ("Use her age only to choose the SWAN age filter for 'women my age'; "
                               "do not present it as a finding about her.")
    return out

def query_swan(scope: Scope, sql: str):
    return swan.run_sql(sql)


# ---------------------------------------------------------------- OpenAI tool specs

def _fn(name, desc, props, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": list(required)}}}


SPECS = {
    "query_symptoms": _fn("query_symptoms", "Her logged symptoms, severity, week-over-week change, tagged triggers, mood days, cycle and recent notes for the last N days. Use for any question about her own symptoms or patterns.",
                          {"days": {"type": "integer", "description": "1-90, default 14"},
                           "symptom": {"type": "string", "description": "optional: one symptom to detail, e.g. 'night sweats'"}}),
    "query_wearables": _fn("query_wearables", "Her wearable data for the last N days: sleep (with missing nights), resting heart rate, steps, and sleep on night-sweat vs other mornings.",
                           {"days": {"type": "integer", "description": "1-90, default 7"}}),
    "search_evidence": _fn("search_evidence", "Search the evidence knowledge graph and source pages for general health information. Use before any general health statement; cite results as [KG#] or [S#].",
                           {"query": {"type": "string"}}, ["query"]),
    "swan_lookup": _fn("swan_lookup", "Find variables in the SWAN population study dictionary (for population questions like 'how common are hot flashes in women my age').",
                       {"keywords": {"type": "string"}}, ["keywords"]),
    "query_swan": _fn("query_swan", "Run ONE read-only DuckDB SELECT over SWAN clean_* views. Always include COUNT(*) AS n per group. Returns cohort-level numbers with small-subgroup flags.",
                      {"sql": {"type": "string"}}, ["sql"]),
    "draft_note": _fn("draft_note", "Get the computed facts to draft a short note from her to someone (partner, friend, family) about the topics she names.",
                      {"recipient_name": {"type": "string"}, "topics": {"type": "array", "items": {"type": "string"}},
                       "goal": {"type": "string", "enum": ["understanding", "practical help", "some space"]},
                       "tone": {"type": "string", "enum": ["warm", "brief", "practical"]}}, ["recipient_name"]),
    "draft_visit_prep": _fn("draft_visit_prep", "Computed summary of her symptoms, changes, sleep and flagged entries to prepare for a doctor visit.",
                            {"days": {"type": "integer", "description": "7-90, default 30"}}),
    "draft_weekly_summary": _fn("draft_weekly_summary", "Preview what a person she shares with (e.g. Mark, Sofia) sees in their weekly summary, using THEIR sharing permissions.",
                                {"recipient_name": {"type": "string"}}, ["recipient_name"]),
    "log_today": _fn("log_today", "Save today's check-in to her journal. Only call after she has described today's symptoms (and severity if she gave it) and wants them logged.",
                     {"symptoms": {"type": "array", "items": {"type": "object", "properties": {
                         "name": {"type": "string"}, "severity": {"type": "string", "enum": ["mild", "moderate", "severe"]}}, "required": ["name"]}},
                      "mood": {"type": "string", "enum": ["good", "okay", "difficult"]},
                      "note": {"type": "string"}}),
    "set_focus_symptoms": _fn("set_focus_symptoms", "Onboarding: save the symptoms she most wants to follow.",
                              {"symptoms": {"type": "array", "items": {"type": "string"}}}, ["symptoms"]),
}
IMPL = dict(query_symptoms=query_symptoms, query_wearables=query_wearables, search_evidence=search_evidence,
            swan_lookup=swan_lookup, query_swan=query_swan, draft_note=draft_note, draft_visit_prep=draft_visit_prep,
            draft_weekly_summary=draft_weekly_summary, log_today=log_today, set_focus_symptoms=set_focus_symptoms)

MODE_TOOLS = {
    "onboarding": ["set_focus_symptoms", "log_today", "search_evidence", "query_symptoms", "swan_lookup", "query_swan"],
    "checkin": ["log_today", "query_symptoms", "query_wearables", "search_evidence"],
    "open_chat": ["query_symptoms", "query_wearables", "search_evidence", "swan_lookup", "query_swan",
                  "draft_visit_prep", "draft_weekly_summary", "draft_note", "log_today"],
    "write_for_me": ["draft_note", "draft_visit_prep", "draft_weekly_summary", "query_symptoms", "query_wearables", "search_evidence"],
}


def specs_for(mode: str) -> list:
    return [SPECS[n] for n in MODE_TOOLS.get(mode, MODE_TOOLS["open_chat"])]


def call(scope: Scope, mode: str, name: str, args: dict):
    if name not in MODE_TOOLS.get(mode, []):
        return dict(error=f"tool {name} is not available in {mode} mode")
    return IMPL[name](scope, **{k: v for k, v in (args or {}).items() if v is not None})
