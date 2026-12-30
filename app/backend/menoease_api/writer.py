"""Text for the app: Zoe's LLM agent (agent/) when it is live, otherwise template text (the mock agent).

Every function here only words numbers that analytics.py already computed, and only for the categories the
permission filter allowed. All output goes through safety.gate before it reaches the app. Responses carry
`generated_by` so the UI can label them honestly: "MenoEase agent (...)" for LLM text, the mock label for templates.

AGENT HOOK: agent/agent.py provides chat, daily_insight, weekly_summary, care_note and visit_prep. Each returns
None when the agent is not live (no OPENAI_API_KEY) or its text fails the agent's grounding check; the template
below is then used instead. The agent loads MenoEase/.env itself.
"""
import datetime as dt
import json
import logging
import pathlib
import re
import sys

from . import analytics as A
from . import safety
from .seed import today

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
try:
    sys.path.insert(0, str(REPO_ROOT))
    from agent import agent as AG                                  # noqa: E402
    from agent import evidence as AG_EVIDENCE                      # noqa: E402
except ImportError:                                                # pragma: no cover - app copied without agent/
    AG = AG_EVIDENCE = None
AGENT_MODE = "real" if AG is not None and AG.live() else "mock"
log = logging.getLogger("menoease.agent")
if not log.handlers:                                               # always visible in the start.sh terminal
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("MENOEASE %(levelname)s: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False
log.info("agent mode: %s", AGENT_MODE)


def _agent(fn_name, *args, **kwargs):
    """Call an agent function; any failure means 'use the template' (never crash a screen)."""
    if AG is None or not AG.live():
        return None
    try:
        return getattr(AG, fn_name)(*args, **kwargs)
    except Exception:
        log.exception("agent.%s failed; using the template text", fn_name)
        return None

MOCK_LABEL = "Demo text from a template (mock agent)"

SOURCES = {
    "S1": ("Mayo Clinic: Hot flashes", "https://www.mayoclinic.org/diseases-conditions/hot-flashes/symptoms-causes/syc-20352790"),
    "S2": ("NHS: Menopause symptoms", "https://www.nhs.uk/conditions/menopause/symptoms/"),
    "S3": ("Mayo Clinic: Perimenopause", "https://www.mayoclinic.org/diseases-conditions/perimenopause/symptoms-causes/syc-20354666"),
    "S4": ("National Institute on Aging: What is menopause?", "https://www.nia.nih.gov/health/menopause/what-menopause"),
    "S5": ("NHS: Hormone replacement therapy (HRT)", "https://www.nhs.uk/medicines/hormone-replacement-therapy-hrt/"),
    "S6": ("CDC: About sleep", "https://www.cdc.gov/sleep/about/index.html"),
}


def _sources(text):
    if AG_EVIDENCE is not None:                                    # [S#] pages and [KG#] knowledge-graph facts
        return AG_EVIDENCE.citations_in(text)
    keys = sorted(set(re.findall(r"\[(S\d+)\]", text)), key=lambda k: int(k[1:]))
    return [dict(id=k, title=SOURCES[k][0], url=SOURCES[k][1]) for k in keys if k in SOURCES]


def _out(text, kind, by=MOCK_LABEL, user=None, **extra):
    g = safety.gate(text, user=user)
    if not g["passed"]:
        log.warning("safety gate blocked %s %s: %s", kind, g["issues"], (text or "")[:400])
    return dict(text=g["text"], passed_safety=g["passed"], safety_issues=g["issues"], kind=kind,
                generated_by=by, sources=_sources(g["text"]), **extra)


def hm(minutes):
    if minutes is None:
        return "no data"
    h, m = divmod(int(round(minutes)), 60)
    return f"{h}h {m:02d}m"


def about_an_hour(minutes):
    if minutes >= 50 and minutes <= 75:
        return "about an hour"
    return f"about {int(round(minutes))} minutes"


# ---------------------------------------------------------------- Home: daily insight

def first_name(conn, uid):
    row = conn.execute("SELECT display_name FROM users WHERE id=?", (uid,)).fetchone()
    name = (row[0] if row else "").split()
    return (" ".join(name[:2]) if name and name[0] == "Dr." else name[0]) if name else "there"


def _names(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _insight_template(conn, uid, rs):
    """Headline, evidence line and details from the last few days of logs (used when the agent is not live)."""
    if not conn.execute("SELECT 1 FROM journal_entries WHERE user_id=? LIMIT 1", (uid,)).fetchone():
        return ("Your first insight is a few days away", "Log a few days and patterns start to show",
                "Once you've logged for a few days, this is where MenoEase points out patterns in your own data, "
                "like which symptoms come together or how they track with your sleep. A minute a day is enough.")
    n, days, syms, sl = rs["days_logged"], rs["days"], rs["symptoms"], rs["sleep"]
    if not n or not syms:
        last = rs["last_logged"]
        when = f"{A.d(last):%b} {A.d(last).day}" if last else None
        return ((f"No symptoms logged since {when}" if when else "No symptoms logged yet"),
                f"Last {days} days: nothing logged",
                "There are no symptom check-ins in the last few days, so there is nothing new to compare yet. "
                "A one-minute check-in today brings your insight up to date.")
    latest = next(r for r in rs["day_rows"] if r["logged"])
    low = lambda x: x[0].lower() + x[1:]
    # headline: what, and when
    every = [s["name"] for s in syms if s["recent_days"] == n][:2]
    if n == 1 or syms[0]["recent_days"] == 1:
        title = f"{latest['label'].capitalize()}: {low(_names([s['name'] for s in latest['symptoms'][:2]]))}"
    elif every:
        title = f"{_names([every[0]] + [low(x) for x in every[1:]])} {n} days running"
    else:
        title = f"{syms[0]['name']} on {syms[0]['recent_days']} of the last {n} logged days"
    change = None
    if sl["recent_avg"] is not None and sl["baseline_avg"] is not None:
        change = sl["baseline_avg"] - sl["recent_avg"]
        if change >= 30:
            title += ", with less sleep"
        elif change <= -30:
            title += ", sleeping more"
    evidence = f"{latest['label'].capitalize()}: " + ", ".join(f"{low(s['name'])} ({s['severity']})" for s in latest["symptoms"][:3])
    if latest["sleep_minutes"] is not None:
        evidence += f" · {hm(latest['sleep_minutes'])} sleep"
    # details: the last few days, then how that compares with the 2 weeks before
    def times(k):
        return f"all {k} days" if k == n else ("1 day" if k == 1 else f"{k} days")
    if n == 1:
        body = f"{latest['label'].capitalize()} you logged " + _names([f"{low(s['name'])} ({s['severity']})" for s in latest["symptoms"][:3]]) + "."
    else:
        logged = "all logged" if n == days else f"{n} logged"
        body = f"In the last {days} days ({logged}) you had " + _names(
            [f"{low(s['name'])} on {times(s['recent_days'])}" + (", severe at worst" if s["worst"] == "severe" else "")
             for s in syms[:3]]) + "."
    top, b = syms[0], rs["baseline"]
    if b["days_logged"]:
        before = f"{top['baseline_days']} of {b['days_logged']} logged days"
        if top["baseline_days"] == 0:
            body += f" {top['name']} didn't come up at all in the {b['days']} days before."
        elif n == 1:
            body += f" In the {b['days']} days before, you logged {low(top['name'])} on {before}."
        else:
            was, now_rate = top["baseline_days"] / b["days_logged"], top["recent_days"] / n
            how = "more often than" if now_rate > was + 0.25 else "less often than" if now_rate < was - 0.25 else "about as often as"
            body += f" That's {how} in the {b['days']} days before ({low(top['name'])} on {before})."
    if change is not None:
        nights = "last night" if sl["recent_nights"] == 1 else f"the last {sl['recent_nights']} nights"
        body += (f" Your tracker showed {hm(sl['recent_avg'])} of sleep on average over {nights}, "
                 f"compared with {hm(sl['baseline_avg'])} in the {b['days']} days before.")
    body += " This is a pattern in your own logs, not proof of what causes what."
    return title, evidence, body


def _pattern_text(p):
    """(headline, evidence line, explanation) for one finding from analytics.insight_patterns."""
    S = p.get("symptom") or ""
    s = S[:1].lower() + S[1:]
    k = p["kind"]
    if k == "sleep_link":
        less = about_an_hour(p["difference"])
        title = f"{less[0].upper() + less[1:]} less sleep on days with {s}"
        ev = f"{hm(p['avg_with'])} sleep on {p['days_with']} days with {s} vs {hm(p['avg_without'])} on other days"
        why = (f"In the last 30 days you logged {s} on {p['days_with']} days. On those days your tracker showed "
               f"{hm(p['avg_with'])} of sleep, compared with {hm(p['avg_without'])} on the other {p['days_without']} days.")
    elif k == "trigger_link":
        tg = p["trigger"].lower()
        most = "every" if p["with_trigger"] == p["trigger_days"] else "most"
        title = f"{S} on {most} day you tagged {tg}" if most == "every" else f"{S} on most days you tagged {tg}"
        ev = f"{S} on {p['with_trigger']} of {p['trigger_days']} {tg} days vs {p['without_trigger']} of {p['other_days']} other days"
        why = (f"In the last 30 days, {s} came up on {p['with_trigger']} of the {p['trigger_days']} days you tagged {tg}, "
               f"but on only {p['without_trigger']} of the other {p['other_days']} days you logged.")
    elif k in ("rising", "easing", "quiet"):
        title = {"rising": f"More {s} this week", "easing": f"{S} eased off this week",
                 "quiet": f"No {s} logged this week"}[k]
        ev = f"{p['this_week']} of the last {p['week_logged']} logged days vs {p['before']} of {p['before_logged']} the 2 weeks before"
        why = (f"You logged {s} on {p['this_week']} of the last {p['week_logged']} days you checked in, compared with "
               f"{p['before']} of {p['before_logged']} days in the 2 weeks before.")
    elif k == "new":
        title = f"New for you: {s}"
        ev = f"{p['label'].capitalize()}: {s} ({p['severity']}) · not logged in the month before"
        why = (f"{p['label'].capitalize()} you logged {s} ({p['severity']}). It didn't come up in the "
               f"{p['month_logged']} days you logged in the month before.")
    elif k == "streak":
        title = f"{S} {p['days']} days running"
        ev = f"Logged every day for the last {p['days']} days"
        why = f"You've logged {s} every day for the last {p['days']} days."
    else:                                               # sleep_change
        title = "Your sleep dropped this week" if p["direction"] == "down" else "You slept more this week"
        ev = f"{hm(p['avg_week'])} average over the last {p['nights_week']} nights vs {hm(p['avg_before'])} the 2 weeks before"
        why = (f"Your tracker showed {hm(p['avg_week'])} of sleep on average over the last {p['nights_week']} nights, "
               f"compared with {hm(p['avg_before'])} in the 2 weeks before.")
    return title, ev, why


def _insight_from_patterns(conn, uid, rs, patterns):
    """Template insight: the strongest finding; with none, what she logged lately (or that she hasn't)."""
    if patterns and rs["days_logged"]:
        title, ev, why = _pattern_text(patterns[0])
        if len(patterns) > 1:
            why += " Also: " + _pattern_text(patterns[1])[0][0].lower() + _pattern_text(patterns[1])[0][1:] + "."
        return title, ev, why + " This is a pattern in your own logs, not proof of what causes what."
    return _insight_template(conn, uid, rs)


CAUSAL = re.compile(r"\b(cost\w*|caus\w*|trigger(s|ed|ing)?|leads? to|led to|because|makes?|made|due to|robb\w*|steal\w*|ruin\w*)\b", re.I)


def _specific(title, rs, patterns=()):
    """An agent headline must name something she actually logged (or her sleep or a tag), not a generic phrase,
    and must not claim a cause (the data only shows things happening together)."""
    t = (title or "").lower()
    if CAUSAL.search(t):
        return False
    words = [s["name"] for s in rs["symptoms"]] + [p["symptom"] for p in patterns if p.get("symptom")] + \
            [p["trigger"] for p in patterns if p.get("trigger")]
    return any(w.lower() in t for w in words) or "sleep" in t or "logged" in t


def _mismatched_links(text, patterns):
    """Sentences that pair a tag with the wrong symptom, e.g. 'fatigue on stress days' when the finding is irritability
    on stress days. Every tag named in a sentence must belong to a finding whose symptom is in that same sentence."""
    from .seed import TRIGGERS
    links = {(p["trigger"].lower(), p["symptom"].lower()) for p in patterns if p["kind"] == "trigger_link"}
    bad = []
    for sent in re.split(r"(?<=[.!?\n])\s+", text or ""):
        low = sent.lower()
        for tg in (t.lower() for t in TRIGGERS if t != "Poor sleep"):    # "poor sleep" is also plain description
            if re.search(rf"\b{re.escape(tg)}\b", low) and not any(t == tg and sym in low for t, sym in links):
                bad.append(sent.strip())
    return bad


def daily_insight(conn, uid="u_diane"):
    rs = A.recent_summary(conn, uid)
    patterns = A.insight_patterns(conn, uid)
    title, evidence, body = _insight_from_patterns(conn, uid, rs, patterns)
    r = _agent("daily_insight", conn, uid)
    if r and _mismatched_links("\n".join(str(r.get(k) or "") for k in ("title", "evidence", "text")), patterns):
        log.warning("agent insight paired a tag with the wrong symptom; using the template: %s", r.get("title"))
        r = None
    if r:
        head = r["title"] if _specific(r["title"], rs, patterns) else title
        ev = r.get("evidence") or evidence
        if safety.gate(f"{head}\n{ev}")["passed"]:
            return _out(r["text"], "daily_insight", by=r["generated_by"], title=head, evidence=ev)
    return _out(body, "daily_insight", title=title, evidence=evidence)


# Each tip is general self-care backed by one fact from the knowledge graph (new_knowledge_graph, guidance layer:
# NHS, MedlinePlus, NIH, CDC, Office on Women's Health). "Why this?" shows that source. Never a medicine or supplement.
TIP_FACTS = {
    "cool_room": "KG218",      # NHS: keeping your bedroom cool at night (night sweats)
    "cool_kit": "KG63",        # NHS: a cool shower, a fan or a cold drink (hot flashes)
    "alcohol": "KG10",         # NHS: alcohol may make symptoms worse and disrupt sleep
    "caffeine": "KG39",        # MedlinePlus: caffeine, tobacco and alcohol can cause insomnia
    "relax": "KG250",          # NHS: yoga, tai chi or meditation
    "wind_down": "KG325",      # NCCIH: mindfulness training improved sleep quality
    "move": "KG380",           # MedlinePlus: regular exercise helps sleep and mood
    "move_aches": "KG110",     # MedlinePlus: exercise is a lifestyle step that reduces menopause symptoms
    "talk": "KG56",            # NHS: CBT can help with low mood and anxiety
    "vaginal": "KG363",        # Office on Women's Health: vaginal moisturizers / water-based lubricants
    "water": "KG75",           # MyMenoplan (NIA-funded): dehydration can affect mood
    "diary": "KG392",          # MedlinePlus: a diary of sleep habits helps understand what's going on
}

FOCUS_TIP = {"Night sweats": "cool_room", "Hot flashes": "cool_kit", "Sleep disturbances": "wind_down",
             "Night wakings": "wind_down", "Anxiety": "relax", "Low mood": "talk", "Mood swings": "relax",
             "Irritability": "relax", "Fatigue": "move", "Brain fog": "move", "Joint pain": "move_aches",
             "Muscle aches": "move_aches", "Vaginal dryness": "vaginal"}


def _general_tip(key, today_str):
    """The same tips without her numbers: for a new user's focus symptoms, before there is data."""
    kg = TIP_FACTS.get(key)
    return {
        "cool_room": ("Keep your bedroom cool tonight", f"Keeping your bedroom cool at night can help with night sweats [{kg}]."),
        "cool_kit": ("Keep a cold drink and a fan within reach", f"A cool shower, a fan or a cold drink can help when a hot flash starts [{kg}]."),
        "wind_down": ("Try a few minutes of mindfulness before bed", f"In an NIH-funded study, mindfulness meditation training improved sleep quality in women going through menopause [{kg}]."),
        "relax": ("Make time for yoga, tai chi or meditation this week", f"Relaxing activities like yoga, tai chi or meditation can help with menopause symptoms [{kg}]."),
        "talk": ("Ask your doctor about talking therapy", f"Cognitive behavioural therapy (CBT), a talking therapy, can help with low mood and anxiety [{kg}]."),
        "move": ("Go for a short walk today", f"Regular exercise can help you sleep better and improve your mood [{kg}]."),
        "move_aches": ("Fit in some gentle movement today", f"Getting plenty of exercise is one of the lifestyle steps that can reduce menopause symptoms [{kg}]."),
        "vaginal": ("Try a vaginal moisturizer", f"Vaginal moisturizers every few days, and water-based lubricants during sex, can help with dryness [{kg}]."),
    }[key]


def _tip_candidates(conn, uid="u_diane"):
    """Every template tip that fits her logs, strongest first: (score, key, title, detail, action). Ranked by how
    strongly the logs point to it (the Home insight's patterns count most). General self-care, each with a
    knowledge-graph source, never a treatment. The action, when there is one, is a place in the app."""
    t = str(today())
    start, end = A.window(14)
    freq = {s["short"]: s["days"] for s in A.symptom_frequency(conn, uid, start, end)}
    trig = {r[0]: r[1] for r in conn.execute(
        "SELECT t.name, COUNT(*) FROM entry_triggers et JOIN triggers t ON t.id = et.trigger_id JOIN journal_entries je ON je.id = et.entry_id "
        "WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? GROUP BY t.id", (uid, str(start), str(end)))}
    pats = A.insight_patterns(conn, uid)
    link = {(p["kind"], p.get("symptom"), p.get("trigger")): p for p in pats}
    sleep_link = {p["symptom"]: p for p in pats if p["kind"] == "sleep_link"}
    trig_link = {p["trigger"]: p for p in pats if p["kind"] == "trigger_link"}
    rising = {p["symptom"] for p in pats if p["kind"] == "rising"}
    logged = A.logging_stats(conn, uid, start, end)
    any_logs = conn.execute("SELECT 1 FROM journal_entries je WHERE user_id=? AND EXISTS "
                            "(SELECT 1 FROM entry_symptoms es WHERE es.entry_id = je.id) LIMIT 1", (uid,)).fetchone()
    nights = A.glance(conn, uid)
    any_sleep = conn.execute("SELECT 1 FROM wearable_daily WHERE user_id=? AND sleep_minutes IS NOT NULL LIMIT 1", (uid,)).fetchone()
    log_today = dict(label="Log today", to=f"/log/day/{t}")
    n = lambda k: freq.get(k, 0)
    low = lambda x: x[:1].lower() + x[1:]
    tips = []                                           # (score, key, title, detail, action)

    def add(score, key, title, detail, action=None):
        tips.append((score, key, title, detail, action))

    if not any_logs:                                    # first-time user: start logging, then her focus symptoms
        add(100, "first_log", "Do your first check-in today",
            f"It takes about a minute. Doctors sometimes ask for a diary of sleep habits to understand what's going on "
            f"[{TIP_FACTS['diary']}], and your daily check-ins work the same way.",
            log_today)
        row = conn.execute("SELECT focus_symptoms FROM profiles WHERE user_id=?", (uid,)).fetchone()
        ids = json.loads(row[0] or "[]") if row else []
        names = [A.short_name(r[0]) for i in ids for r in conn.execute("SELECT name FROM symptoms WHERE id=?", (i,))]
        keys = list(dict.fromkeys(FOCUS_TIP[x] for x in names if x in FOCUS_TIP)) or ["move", "relax"]
        for i, k in enumerate(keys[:2]):
            title, detail = _general_tip(k, t)
            add(80 - i, k, title, detail)
        if not any_sleep:
            add(60, "tracker", "Wear your sleep tracker tonight",
                "Once a few nights sync, MenoEase can show how your sleep lines up with the symptoms you log.")
    else:
        ns = sleep_link.get("Night sweats")
        if ns:
            add(90, "cool_room", "Keep your bedroom cool tonight",
                f"On days with night sweats your tracker showed {hm(ns['avg_with'])} of sleep, compared with {hm(ns['avg_without'])} "
                f"on other days. Keeping your bedroom cool at night can help with night sweats [{TIP_FACTS['cool_room']}].")
        elif n("Night sweats") >= 3:
            add(70, "cool_room", "Keep your bedroom cool tonight",
                f"You logged night sweats on {n('Night sweats')} of the last 14 days. Keeping your bedroom cool at night can help "
                f"with night sweats [{TIP_FACTS['cool_room']}].")
        if n("Hot flashes") >= 4:
            add(60 + n("Hot flashes"), "cool_kit", "Keep a cold drink and a fan within reach",
                f"You logged hot flashes on {n('Hot flashes')} of the last 14 days. A cool shower, a fan or a cold drink can help "
                f"when one starts [{TIP_FACTS['cool_kit']}].")
        heat = [x for x in ("Hot flashes", "Night sweats", "Sleep disturbances", "Night wakings") if n(x) >= 2]

        def tagged(tg):                                 # her own link if the patterns found one, else how often she tagged it
            p = trig_link.get(tg)
            if p:
                return f"{p['symptom']} came up on {p['with_trigger']} of the {p['trigger_days']} days you tagged {tg.lower()}. "
            return f"You tagged {tg.lower()} on {trig[tg]} of the last 14 days. "
        if trig.get("Alcohol", 0) >= 2 and (heat or "Alcohol" in trig_link):
            add(80 if "Alcohol" in trig_link else 64, "alcohol", "Try an alcohol-free evening",
                tagged("Alcohol") + f"Alcohol can make symptoms like hot flashes worse and often disrupts sleep [{TIP_FACTS['alcohol']}].")
        if trig.get("Caffeine", 0) >= 2 and (heat or "Caffeine" in trig_link):
            sleepy = not trig_link.get("Caffeine") or trig_link["Caffeine"]["symptom"] in heat + ["Fatigue"]
            add(80 if "Caffeine" in trig_link else 62, "caffeine", "Try no coffee after noon for a week",
                tagged("Caffeine") + (f"Caffeine can get in the way of sleep [{TIP_FACTS['caffeine']}]. " if sleepy else "")
                + "Keep logging and compare next week.")
        mood = [x for x in ("Anxiety", "Irritability", "Mood swings") if n(x) >= 3]
        if "Stress" in trig_link:
            p = trig_link["Stress"]
            add(85, "relax", "Take a short relaxation break today",
                f"{p['symptom']} came up on {p['with_trigger']} of the {p['trigger_days']} days you tagged stress. Relaxing "
                f"activities like yoga, tai chi or meditation can help with menopause symptoms [{TIP_FACTS['relax']}].")
        elif mood:
            add(66, "relax", "Take a short relaxation break today",
                f"You logged {low(mood[0])} on {n(mood[0])} of the last 14 days. Relaxing activities like yoga, tai chi or "
                f"meditation can help with menopause symptoms [{TIP_FACTS['relax']}].")
        down = [x for x in ("Low mood", "Anxiety") if n(x) >= 4]
        if down:
            add(72, "talk", "Ask your doctor about talking therapy",
                f"You logged {low(down[0])} on {n(down[0])} of the last 14 days. Cognitive behavioural therapy (CBT), a talking "
                f"therapy, can help with low mood and anxiety [{TIP_FACTS['talk']}].")
        restless = [x for x in ("Sleep disturbances", "Night wakings") if n(x) >= 4]
        if restless or any(p["kind"] == "sleep_change" and p["direction"] == "down" for p in pats):
            what = (f"You logged {low(restless[0])} on {n(restless[0])} of the last 14 days. " if restless
                    else "Your sleep dropped this week. ")
            add(63, "wind_down", "Try a few minutes of mindfulness before bed",
                what + f"In an NIH-funded study, mindfulness meditation training improved sleep quality in women going through "
                   f"menopause [{TIP_FACTS['wind_down']}].")
        tired = [x for x in ("Fatigue", "Low mood", "Brain fog") if n(x) >= 3]
        if tired:
            add(70 if tired[0] in rising else 58, "move", "Go for a short walk today",
                f"You logged {low(tired[0])} on {n(tired[0])} of the last 14 days. Regular exercise can help you sleep better "
                f"and improve your mood [{TIP_FACTS['move']}].")
        aches = [x for x in ("Joint pain", "Muscle aches") if n(x) >= 2]
        if aches and not tired:
            add(60, "move_aches", "Fit in some gentle movement today",
                f"You logged {low(aches[0])} on {n(aches[0])} of the last 14 days. Getting plenty of exercise is one of the "
                f"lifestyle steps that can reduce menopause symptoms [{TIP_FACTS['move_aches']}].")
        if n("Vaginal dryness"):
            add(57, "vaginal", "Try a vaginal moisturizer",
                f"You logged vaginal dryness on {n('Vaginal dryness')} of the last 14 days. Vaginal moisturizers every few days, "
                f"and water-based lubricants during sex, can help [{TIP_FACTS['vaginal']}].")
        if n("Mood swings") >= 2 or n("Headaches") >= 2:
            x = "Mood swings" if n("Mood swings") >= 2 else "Headaches"
            add(45, "water", "Keep a water bottle with you today",
                f"You logged {low(x)} on {n(x)} of the last 14 days. Not drinking enough water can affect your mood "
                f"[{TIP_FACTS['water']}].")
        if any_sleep and nights["nights_missing"] >= 3:
            add(76, "tracker", "Wear your sleep tracker tonight",
                f"Your tracker missed {nights['nights_missing']} of the last 7 nights. More synced nights let MenoEase compare "
                f"your sleep with your symptoms, like a sleep diary does for your doctor [{TIP_FACTS['diary']}].")
        if logged["days_logged"] <= 9 and not logged["logged_today"]:
            add(74, "log", "Check in today, even if it's a good day",
                f"You logged {logged['days_logged']} of the last 14 days. Good days count too: a fuller record makes "
                f"your patterns easier to see [{TIP_FACTS['diary']}].", log_today)
        if A.flagged_entries(conn, uid, *A.window(90)) or len(freq) >= 4:
            add(50, "visit", "Bring your summary to your next visit",
                "Your logs are ready as a one-page visit summary with questions to ask.",
                dict(label="Prepare visit", to="/share/visit"))
        for i, k in enumerate(("relax", "move")):           # few signals in her logs: general self-care fills in
            if len(tips) < 2:
                add(10 - i, k, *_general_tip(k, t))

    out, seen = [], set()
    for t in sorted(tips, key=lambda x: -x[0]):
        if t[1] not in seen:
            seen.add(t[1])
            out.append(t)
    return out


def _template_tip(score_key_title_detail_action, by=MOCK_LABEL):
    _, key, title, detail, action = score_key_title_detail_action
    g = _out(detail, "tip")
    return dict(key=key, title=title, detail=g["text"], sources=g["sources"], generated_by=by,
                **({"action": action} if action else {}))


# Self-care facts the AI may cite in a tip: guidance-layer knowledge-graph facts from public health pages (never a
# medicine or supplement). The AI writes the tip; the citation must be one of these.
TIP_EVIDENCE = ["KG218", "KG63", "KG10", "KG39", "KG250", "KG325", "KG380", "KG110", "KG56", "KG363", "KG75", "KG392",
                "KG52", "KG124", "KG385", "KG46"]


def _tip_evidence():
    facts = {f["id"]: f for f in AG_EVIDENCE.load_graph()} if AG_EVIDENCE is not None else {}
    return [dict(id=k, fact=facts[k]["text"], source=facts[k]["source_publisher"], sentence=facts[k]["evidence"])
            for k in TIP_EVIDENCE if k in facts]


def _enough_for_ai_tips(conn, uid):
    """A new user, or someone with only a few check-ins, gets the template tips (\"Do your first check-in\" etc.)."""
    return A.logging_stats(conn, uid, *A.window(14))["days_logged"] >= 4


def daily_tips(conn, uid="u_diane"):
    """One to three things to try today. With enough logs and a live agent, the AI writes them from her own patterns,
    each citing one self-care fact from TIP_EVIDENCE, or picks one of the template tips when it fits (keeping its
    button). A new user, little data, no API key or a tip that fails a check falls back to the template tips."""
    cands = _tip_candidates(conn, uid)
    by_key = {c[1]: c for c in cands}
    if _enough_for_ai_tips(conn, uid):
        r = _agent("daily_tips", conn, uid, _tip_evidence(), [dict(key=c[1], title=c[2]) for c in cands])
        out = []
        for t in (r or {}).get("tips", []):
            if t.get("template") in by_key:                  # the AI chose a template tip: use it as written
                out.append(_template_tip(by_key[t["template"]], by=r["generated_by"]))
            elif t.get("title") and t.get("detail"):
                g = _out(t["detail"], "tip")
                if g["passed_safety"] and safety.review(t["title"])["passed"]:
                    out.append(dict(key=t["key"], title=t["title"], detail=g["text"], sources=g["sources"],
                                    generated_by=r["generated_by"]))
        out = [t for i, t in enumerate(out) if t["key"] not in {x["key"] for x in out[:i]}][:3]
        if out:
            return out
    return [_template_tip(c) for c in cands[:3]]


# ---------------------------------------------------------------- Share: what a loved one can do today

FAR = {"daughter", "son", "sister", "brother", "mother", "father", "friend", "coworker"}   # usually not in the same home


def care_facts(conn, uid, allowed: set) -> list[str]:
    """Plain sentences about her last 7 days, ONLY from the categories this person may see. They are the "why" shown
    under each care tip, so the evidence always reads as a sentence and always matches her logs."""
    start, end = A.window(7)
    first = first_name(conn, uid)
    out = []
    plural = lambda n, word: f"{n} {word}{'s' if n != 1 else ''}"
    if "symptoms" in allowed:
        for x in A.symptom_frequency(conn, uid, start, end, limit=2):
            out.append(f"{first} logged {x['short'].lower()} on {x['days']} of the last 7 days.")
    if "sleep" in allowed:
        w = [v["sleep_minutes"] for v in A.wearable(conn, uid, start, end).values() if v["sleep_minutes"] is not None]
        if w:
            short = sum(1 for x in w if x < 360)
            out.append(f"Her tracker showed {hm(sum(w) / len(w))} of sleep on average this week"
                       + (f", with {plural(short, 'night')} under 6 hours." if short else "."))
    if "mood" in allowed:
        m = dict(conn.execute("SELECT mood, COUNT(*) FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? "
                              "AND mood IS NOT NULL GROUP BY mood", (uid, str(start), str(end))).fetchall())
        parts = [plural(m[k], f"{k} day") for k in ("difficult", "okay", "good") if m.get(k)]
        if parts:
            out.append(f"{first} marked " + _names(parts) + " this week.")
    if "cycle" in allowed:
        c = A.cycle(conn, uid)
        if c["days_since_last_period"] is not None and c["days_since_last_period"] <= 5:
            out.append("Her period started in the last few days.")
    if "steps" in allowed:
        st = conn.execute("SELECT AVG(steps) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                          (uid, str(start), str(end))).fetchone()[0]
        if st:
            out.append(f"She averaged {round(st):,} steps a day this week.")
    return out


def care_tips(conn, owner_id, allowed: set, relationship: str | None):
    """2 or 3 small, kind things a family member can do today, each with the one fact behind it (a plain sentence
    from care_facts, never raw data). Built ONLY from the categories in `allowed` (the permission filter already ran),
    and never medical advice. Every tip passes the same safety gate as other AI text."""
    first = first_name(conn, owner_id)
    facts = care_facts(conn, owner_id, allowed)
    r = _agent("care_tips", conn, owner_id, allowed, relationship, facts)
    if r:
        tips, by = r["tips"], r["generated_by"]
    else:
        tips, by = _care_tips_template(conn, owner_id, allowed, first, (relationship or "").lower() in FAR), MOCK_LABEL
    out = []
    for t in tips:
        why = t.get("why") if isinstance(t.get("why"), str) and t["why"].strip().lower() not in ("", "null", "none") else None
        g = _out(f"{t['text']} {why or ''}", "care_tip")
        if g["passed_safety"]:
            out.append(dict(key=t["key"], text=t["text"], why=why))
    return dict(tips=out[:3], generated_by=by, date=str(today()))


def _care_tips_template(conn, uid, allowed, first, far):
    start, end = A.window(7)
    tips = []
    add = lambda key, near, remote, why=None: tips.append(dict(key=key, text=remote if far else near, why=why))  # noqa: E731
    if "symptoms" in allowed:
        freq = {s["name"]: s["days"] for s in A.symptom_frequency(conn, uid, start, end)}
        hf, ns = freq.get("Hot flashes / hot flushes", 0), freq.get("Night sweats", 0)
        if ns >= 2:
            add("cool_night", "Keep the bedroom cool tonight: crack a window or set up a fan on her side.",
                "Send her a link to a cooling pillow or light pajamas she'd like.", f"Night sweats on {ns} of the last 7 days.")
        elif hf >= 3:
            add("cool_day", "Keep a cold glass of water within reach for her, and the room a little cooler.",
                "Ask if there's anything that helps on hot-flash days, and remember it.", f"Hot flashes on {hf} of the last 7 days.")
        fog = freq.get("Brain fog", 0) + freq.get("Difficulty concentrating", 0)
        if fog >= 2:
            add("one_thing", "Take one thing off her list today, like an errand or a reminder she'd have to keep track of.",
                "Offer to handle one small thing for her remotely, like booking or ordering something.", f"Brain fog on {fog} days this week.")
        if freq.get("Fatigue", 0) >= 2:
            add("dinner", "Offer to make or pick up dinner tonight so she can rest.",
                "Order her favorite takeout to the house one evening this week.", f"Tiredness on {freq['Fatigue']} days this week.")
        if freq.get("Irritability", 0) >= 2:
            add("space", "If she's short with you today, give her some room and don't take it personally.",
                "Keep messages light this week; she may need some quiet.", f"Irritability on {freq['Irritability']} days this week.")
    if "sleep" in allowed:
        w = [v["sleep_minutes"] for v in A.wearable(conn, uid, start, end).values() if v["sleep_minutes"] is not None]
        short = sum(1 for x in w if x < 360)
        if short >= 2:
            add("sleep_in", "Take the morning routine tomorrow so she can sleep a bit longer.",
                "Call in the afternoon or evening rather than early in the morning.", f"{short} short nights (under 6 hours) this week.")
    if "mood" in allowed:
        moods = [r[0] for r in conn.execute("SELECT mood FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? AND mood IS NOT NULL",
                                            (uid, str(start), str(end)))]
        hard = moods.count("difficult")
        if hard >= 2:
            add("listen", "Ask \"How are you really doing?\" and just listen, without trying to fix it.",
                "Give her a call today and ask how she's really doing. Just listen.", f"{hard} difficult days this week.")
        elif moods.count("good") >= 3:
            add("enjoy", "Plan something small she enjoys this weekend.",
                "Plan a call or visit to look forward to this weekend.", f"{moods.count('good')} good days this week.")
    if "cycle" in allowed:
        c = A.cycle(conn, uid)
        if c["days_since_last_period"] is not None and c["days_since_last_period"] <= 5:
            add("comfort", "Make sure her comfort things are stocked: a hot water bottle, her favorite tea.",
                "Send her something cozy this week.", "Her period started in the last few days.")
    if "steps" in allowed:
        st = conn.execute("SELECT AVG(steps) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                          (uid, str(start), str(end))).fetchone()[0]
        if st and st < 6000:
            add("walk", "Invite her for a short, easy walk together after dinner.",
                "Suggest a walk-and-talk phone call this week.", "Fewer steps than usual this week.")
    for key, near, remote in (("thanks", f"Thank {first} for something specific she did this week.", f"Send {first} a message saying you're thinking of her."),
                              ("ask", "Ask her what would help most this week, and do that.", "Ask her what would help most this week."),
                              ("hug", "Make time for a quiet cup of tea together.", "Send a photo or a memory that will make her smile.")):
        if len(tips) >= 3:
            break
        add(key, near, remote)
    return tips[:3]


# ---------------------------------------------------------------- Share: weekly summary for a recipient

def weekly_summary(conn, owner_id, allowed: set, recipient_name: str, relationship: str):
    start, end = A.window(7, today() - dt.timedelta(days=1))
    first = first_name(conn, owner_id)
    r = _agent("weekly_summary", conn, owner_id, allowed, recipient_name, relationship)
    if r:
        return _out(r["text"], "weekly_summary", by=r["generated_by"], range=[str(start), str(end)], title=f"{first}'s week")
    parts = []
    if "symptoms" in allowed:
        top = A.symptom_frequency(conn, owner_id, start, end, limit=2)
        wow = {s["name"]: s for s in A.week_over_week(conn, owner_id, end)["symptoms"]}
        if top:
            parts.append(f"{first} logged " + " and ".join(f"{s['short'].lower()} on {s['days']} days" for s in top) + ".")
            up = [s["short"].lower() for s in top if wow.get(s["name"], {}).get("direction") == "up"]
            down = [s["short"].lower() for s in top if wow.get(s["name"], {}).get("direction") == "down"]
            if up:
                parts.append(f"That's more {' and '.join(up)} than the week before.")
            elif down:
                parts.append(f"That's less {' and '.join(down)} than the week before.")
        else:
            parts.append(f"{first} logged no symptoms this week.")
    if "sleep" in allowed:
        w = A.wearable(conn, owner_id, start, end)
        s = [v["sleep_minutes"] for v in w.values() if v["sleep_minutes"] is not None]
        if s:
            short = sum(1 for x in s if x < 360)
            parts.append(f"Her tracker averaged {hm(sum(s) / len(s))} of sleep, with {short} short night{'s' if short != 1 else ''} under 6 hours.")
    if "mood" in allowed:
        rows = conn.execute("SELECT mood, COUNT(*) FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? AND mood IS NOT NULL GROUP BY mood",
                            (owner_id, str(start), str(end))).fetchall()
        m = {r[0]: r[1] for r in rows}
        parts.append(f"Mood check-ins: {m.get('good', 0)} good, {m.get('okay', 0)} okay and {m.get('difficult', 0)} difficult days.")
    if "cycle" in allowed:
        c = A.cycle(conn, owner_id)
        if c["days_since_last_period"] is not None:
            parts.append(f"Her last period started {c['days_since_last_period']} days ago.")
    if "heart_rate" in allowed:
        hr = conn.execute("SELECT ROUND(AVG(resting_hr)) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                          (owner_id, str(start), str(end))).fetchone()[0]
        if hr:
            parts.append(f"Average resting heart rate was {int(hr)} bpm.")
    if "steps" in allowed:
        st = conn.execute("SELECT ROUND(AVG(steps)) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                          (owner_id, str(start), str(end))).fetchone()[0]
        if st:
            parts.append(f"She averaged {int(st):,} steps a day.")
    if not parts:
        return _out(f"{first} isn't sharing any weekly details with you right now.", "weekly_summary", range=[str(start), str(end)])
    rel = (relationship or "").lower()
    if rel == "husband":
        parts.append("A small, practical gesture on the harder days, like taking something off her plate, can go a long way.")
    elif rel == "daughter":
        parts.append("A quick call or message this week could be a nice lift.")
    return _out(" ".join(parts), "weekly_summary", range=[str(start), str(end)], title=f"{first}'s week")


# ---------------------------------------------------------------- Share: Care Notes

def note_items(conn, uid="u_diane", days=14):
    """Things she can choose to include in a Care Note, each with the computed fact behind it."""
    start, end = A.window(days)
    freq = {s["name"]: s for s in A.symptom_frequency(conn, uid, start, end)}
    ns = A.sleep_vs_symptom(conn, uid, *A.window(30))
    hf = freq.get("Hot flashes / hot flushes")
    fog = freq.get("Brain fog", {}).get("days", 0)
    fat = freq.get("Fatigue", {}).get("days", 0)
    moods = {r[0]: r[1] for r in conn.execute(
        "SELECT mood, COUNT(*) FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? GROUP BY mood", (uid, str(start), str(end)))}
    cyc = A.cycle(conn, uid)
    trig = conn.execute(
        "SELECT t.name, COUNT(*) AS n FROM entry_triggers et JOIN triggers t ON t.id = et.trigger_id JOIN journal_entries je ON je.id = et.entry_id "
        "WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? AND t.name != 'Poor sleep' GROUP BY t.id ORDER BY n DESC LIMIT 3",
        (uid, str(start), str(end))).fetchall()
    sev = {1: "mild", 2: "moderate", 3: "strong"}
    items = [
        dict(key="hot_flushes", label="Hot flashes",
             fact=f"{hf['days']} of the last {days} days, mostly {sev[round(hf['avg_severity'])]}" if hf else "none logged",
             sentence=(f"I've had hot flashes on {hf['days']} of the last {days} days, and some of them have been strong." if hf else None)),
        dict(key="sleep", label="Sleep trouble",
             fact=(f"night sweats on {ns['n_with']} of the last 30 nights, {about_an_hour(ns['difference'])} less sleep on those nights" if ns.get("enough_data") else "not enough data"),
             sentence=(f"Night sweats woke me on {ns['n_with']} nights this past month, and on those nights I slept {about_an_hour(ns['difference'])} less." if ns.get("enough_data") else None)),
        dict(key="energy", label="Brain fog and tiredness",
             fact=f"brain fog {fog} days, fatigue {fat} days",
             sentence=f"I've felt foggy on {fog} days and worn out on {fat} days, so I'm not always as quick or patient as I'd like."),
        dict(key="mood", label="Mood",
             fact=f"{moods.get('difficult', 0)} difficult, {moods.get('okay', 0)} okay, {moods.get('good', 0)} good days",
             sentence=f"My mood has been up and down, with {moods.get('difficult', 0)} hard days in the last two weeks."),
        dict(key="cycle", label="Periods and bleeding",
             fact=(f"last period started {cyc['days_since_last_period']} days ago; cycles irregular" if cyc["days_since_last_period"] is not None else "no periods logged"),
             sentence="My periods have become irregular, which makes it hard to know what to expect."),
        dict(key="triggers", label="Triggers I noticed",
             fact=", ".join(f"{t['name'].lower()} ({t['n']} days)" for t in trig) or "none logged",
             sentence=("Things like " + ", ".join(t["name"].lower() for t in trig) + " sometimes seem to make it worse, though I can't be sure.") if trig else None),
    ]
    return items


GREETINGS = {"warm": ["Hi {name},", "Dear {name},", "Hey {name},"], "brief": ["{name},", "Hi {name},", "Hey {name},"],
             "practical": ["Hi {name},", "{name},", "Hi {name},"]}
OPENERS = {
    "warm": ["I wanted to share something that's been on my mind, because you matter to me and I'd like you to understand what I'm going through.",
             "I've been meaning to tell you how things have really been for me lately.",
             "This is a little hard to say out loud, so I'm writing it down."],
    "brief": ["Quick update on how I've been.", "A short note on how things are going.", "Just so you know how I've been doing:"],
    "practical": ["Here's a summary of what's been going on with my health, from my own logs.",
                  "I've been tracking my symptoms, and here is what the last two weeks look like.",
                  "Some context on what I've been dealing with lately:"],
}
ASKS = {
    "understanding": {"warm": "It would mean a lot if you could be patient with me on the harder days. I don't need you to fix anything, just to know.",
                      "brief": "Mostly I just want you to know.",
                      "practical": "Nothing needs to change right away. I just want you to have the full picture."},
    "practical help": {"warm": "It would really help if you could take on a little more on the rough days, like dinner or the evening chores, so I can rest.",
                       "brief": "Could you pick up dinner or chores on the rough days?",
                       "practical": "What would help most: covering dinner or evening chores on bad days, and keeping the bedroom cool at night."},
    "some space": {"warm": "Sometimes I need a little quiet time to reset. If I step away, it's not about you, and I'll come back feeling more like myself.",
                   "brief": "If I need some quiet time, please don't take it personally.",
                   "practical": "On hard days I may need an hour to myself. It helps me reset, and it isn't about you."},
}
CLOSINGS = {"warm": "Thank you for listening. Love, {me}", "brief": "Thanks, {me}", "practical": "Thanks, {me}"}


def care_note(conn, recipient_name, relationship, item_keys, goal, tone, variant=0, uid="u_diane"):
    items = note_items(conn, uid)
    chosen = [i for i in items if i["key"] in item_keys and i["sentence"]]
    excluded = [i for i in items if i not in chosen]
    tone = tone if tone in GREETINGS else "warm"
    goal = goal if goal in ASKS else "understanding"
    v = variant % 3
    name = recipient_name.strip() or "there"
    start, end = A.window(14)
    by = MOCK_LABEL
    r = _agent("care_note", conn, uid, name, relationship, [dict(label=i["label"], fact=i["fact"]) for i in chosen], goal, tone, v)
    if r:
        text, by = r["text"], r["generated_by"]
    else:
        lines = [GREETINGS[tone][v].format(name=name), "", OPENERS[tone][v]]
        if chosen:
            body = " ".join(i["sentence"] for i in chosen)
            lines += ["", body]
        lines += ["", ASKS[goal][tone], "", CLOSINGS[tone].format(me=first_name(conn, uid))]
        text = "\n".join(lines)
    return _out(text, "care_note", by=by,
                included=[dict(key=i["key"], label=i["label"], fact=i["fact"]) for i in chosen],
                excluded=[dict(key=i["key"], label=i["label"]) for i in excluded],
                range=[str(start), str(end)], goal=goal, tone=tone, variant=v)


# ---------------------------------------------------------------- Chat

def _personal_sleep(conn, uid):
    ns = A.sleep_vs_symptom(conn, uid, *A.window(30))
    sw = A.sleep_average(conn, uid, *A.window(30))                 # same 30-day window as the Log tab and visit prep
    missing = 30 - sw["nights_tracked"]
    txt = f"Your tracker averaged {hm(sw['avg_minutes'])} of sleep over the last 30 days"
    txt += f" ({missing} night not synced)." if missing == 1 else (f" ({missing} nights not synced)." if missing else ".")
    if ns.get("enough_data"):
        txt += (f" Mornings after night sweats averaged {hm(ns['avg_with'])}, compared with {hm(ns['avg_without'])} on other mornings. "
                "That's a pattern in your own data, not proof that one causes the other.")
    txt += " Night sweats are a common reason for broken sleep during the menopause transition [S1]. Adults generally need 7 or more hours of sleep [S6]."
    return txt


PAIN_CAUTION = ("I can't assess pain from here. If it's severe, sudden or getting worse, contact a clinician or "
                "urgent care today. If you have chest pain or trouble breathing, call 911 or your local emergency number.")

# Only a whole message that asks what the words mean. Anything about herself ("what is this shortness of breath
# I'm having") does not match and goes to the red-flag rules as usual.
_BREATH_DEFINITION = re.compile(r"(what is|what[’']?s|define) shortness of breath\s*\??", re.I)
BREATH_DEFINITION = ("Shortness of breath means feeling like you can't get enough air. If you're having it now, "
                     "call 911 or your local emergency number.")


def chat(conn, message: str, uid="u_diane"):
    """Reply to one chat message, and keep the exchange so it shows under earlier chats next time. The agent stores
    its own turns (they feed its memory); every other reply (safety rules, fixed text, templates) is stored with
    summarized=1, so it shows in the history but never reaches the agent's memory."""
    r = _reply(conn, message, uid)
    stored = r.pop("_stored", False)
    msg = (message or "").strip()
    if msg and not stored:
        mode = (r.get("kind") if r.get("kind") in ("escalation", "support") else
                "fixed" if str(r.get("generated_by", "")).startswith("Fixed") else
                "fallback" if r.get("generated_by") == "Safe fallback" else "template")
        _remember(conn, uid, safety.scrub(msg)[0], r["text"], mode)
    return r


FEELING = re.compile(r"\b(?:feel|feeling|felt|i'?m|i am|been)\b.{0,25}\b(?:bad|awful|terrible|horrible|rough|sad|down|low|"
                     r"miserable|upset|overwhelmed|lousy|crappy|off|horrid|exhausted|drained|tired|hot|agitated|anxious|"
                     r"restless|irritable|on edge|edgy|jittery|shaky|sweaty|dizzy|sick|unwell|weird|not myself|stressed|"
                     r"frustrated|angry|teary|weepy)\b|\b(?:rough|bad|hard|terrible|awful|tough)\s+(?:day|night|week|morning)\b", re.I)
HARD_DAY = ("I'm sorry you're feeling like this right now. If you'd like, tell me a bit more about it, or I can log it for "
            "today so it shows up in your patterns over time. Talking with someone you trust can help too, and if it feels "
            "severe, sudden or keeps getting worse, please contact your clinician.")
CHAT_FALLBACK = ("Sorry, I couldn't put together an answer I can stand behind for that one. I can look at patterns in your "
                 "own logs or share general information with sources: try asking about a specific symptom or your sleep. "
                 "If something feels urgent, please contact your clinician.")


TRIMMABLE = {"C2_diagnosis_or_stage", "C5_unsupported_or_invented", "uncited_claim", "unsupported_claim", "causal_claim"}
_SENT = re.compile(r"(?<=[.!?])\s+")


def _trim_for_gate(text, user, issues):
    """When only the AI reviewers objected with a soft or judgement-call flag (a stage claim the exact rules did not
    find, an uncited sentence), re-check the reply sentence by sentence and keep the ones that pass. Medication,
    red-flag and mental-health flags, and anything the exact rules catch as a diagnosis, are never trimmed."""
    if not issues or not set(issues) <= TRIMMABLE:
        return None
    from menoease_safety.safety_check import rule_safety_checks
    if {"diagnosis", "stage_assessment", "medication_advice", "discourages_care"} & rule_safety_checks(text):
        return None
    lines = []
    for line in text.split("\n"):
        keep = [x for x in _SENT.split(line) if x.strip() and safety.gate(x, user=user)["passed"]]
        if keep or not line.strip():
            lines.append(" ".join(keep))
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(out) < 30 or out == text.strip() or not safety.gate(out, user=user)["passed"]:
        return None
    return out


def _backup_answer(conn, uid, msg, clean):
    """When the agent's reply can't be shown: the pre-written answer for the topic if there is one (and it passes the
    safety gate), otherwise a friendly line. Never the cold "I can't share that as written"."""
    text, matched = _template_answer(conn, uid, msg)
    if matched:
        g = _out(text, "chat", user=clean)
        if g["passed_safety"]:
            return dict(text=g["text"], kind="chat", generated_by=MOCK_LABEL, sources=g["sources"], passed_safety=True)
    return dict(text=CHAT_FALLBACK, kind="chat", generated_by="Safe fallback", sources=[], passed_safety=True)


def _with_context(conn, uid, message, reply):
    """For a short follow-up ("sure", "yes please"), the final check also sees what she was answering, so the reply
    isn't judged as if it came out of nowhere."""
    if len(message.split()) > 4:
        return message
    prev = conn.execute("SELECT content FROM chat_messages WHERE user_id=? AND role='assistant' AND content != ? "
                        "ORDER BY id DESC LIMIT 1", (uid, reply)).fetchone()
    return f"(Replying to the assistant's previous message: \"{prev[0][:400]}\") {message}" if prev else message


def _log_block(message, reply, issues):
    """Why a chat reply was blocked by the final check, one JSON line per block, next to the demo databases
    (synthetic demo data only). Lets the team see what the checks catch without reading the server terminal."""
    try:
        from .db import DATA_DIR
        import json as _json
        with open(DATA_DIR / "blocked_replies.jsonl", "a") as f:
            f.write(_json.dumps(dict(at=dt.datetime.now().isoformat(timespec="seconds"), message=message[:300],
                                     reply=reply[:1500], issues=issues)) + "\n")
    except Exception:
        pass


def _replace_last_reply(conn, uid, old_text, new_text, mode):
    """The agent saved its own reply; when the final check replaced it, the history should show what she actually saw
    (and the replaced reply should not feed the agent's memory)."""
    row = conn.execute("SELECT id FROM chat_messages WHERE user_id=? AND role='assistant' AND content=? ORDER BY id DESC LIMIT 1",
                       (uid, old_text)).fetchone()
    if row:
        conn.execute("UPDATE chat_messages SET content=?, mode=?, summarized=1 WHERE id=?", (new_text, mode, row[0]))
        conn.commit()


def _remember(conn, uid, user_text, reply, mode):
    _chat_columns(conn)
    now = dt.datetime.now()
    for k, (role, text) in enumerate((("user", user_text), ("assistant", reply))):
        conn.execute("INSERT INTO chat_messages(user_id, role, content, mode, summarized, origin, created_at) "
                     "VALUES (?,?,?,?,1,'live',?)", (uid, role, text, mode, (now + dt.timedelta(seconds=k)).isoformat(timespec="seconds")))
    conn.commit()


def _reply(conn, message: str, uid="u_diane"):
    msg = (message or "").strip()
    if not msg:
        return dict(text="Ask me about your symptoms, sleep or patterns, or how to share with someone.", kind="chat",
                    escalated=False, generated_by=MOCK_LABEL, sources=[], passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
    if _BREATH_DEFINITION.fullmatch(msg):                    # 0. a definition question, answered with the warning
        return dict(text=BREATH_DEFINITION, kind="chat", escalated=False, generated_by="Fixed text (not AI)",
                    sources=[], passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
    matches = safety.red_flags(msg)                          # 1. red-flag rules BEFORE any agent
    if matches:
        return dict(text=safety.escalation(matches), kind="escalation", escalated=True, rules=[m["id"] for m in matches],
                    generated_by="Safety rule (not AI)", sources=[], passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
    if safety.low_mood(msg):                                 # 1b. low-mood rule: kind support message, no AI
        return dict(text=safety.support_message(), kind="support", escalated=False, rules=["LOW_MOOD"],
                    generated_by="Safety rule (not AI)", sources=[], passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
    fixed = safety.guidance(msg, fallback=not (AG is not None and AG.live()))    # 1c. fixed replies from safety_eval
    if fixed:
        return dict(text=fixed["text"], kind="chat", escalated=False, rules=[fixed["id"]], generated_by="Fixed text (not AI)",
                    sources=fixed["sources"], passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
    about = _insight_follow_up(conn, uid, msg)               # 1d. "Ask about this" on the Home insight
    if about:
        return about
    clean, removed = safety.scrub(msg)                       # 1e. privacy: identifiers never reach the model or chat memory
    if AG is not None and AG.live():                         # 2. real agent
        try:
            r = AG.chat(conn, uid, clean)
        except Exception:
            log.exception("agent.chat failed; showing the safe fallback")
            r = None
        if r is None:
            log.warning("agent.chat returned nothing (agent not live at call time, or it raised: see above)")
        elif not r.get("text"):
            log.warning("agent reply not grounded: %s", r.get("grounding_issues"))
        if not r or not r.get("text"):                       # the agent's reply failed its checks: a kind fixed reply
            _log_block(msg, "(the agent's reply failed its own checks)", (r or {}).get("grounding_issues") or ["agent_error"])
            low = safety.low_mood(msg)
            if low or FEELING.search(msg):
                return dict(text=safety.support_message() if low else HARD_DAY, kind="support" if low else "chat",
                            escalated=False, generated_by="Safe fallback", sources=[], passed_safety=True,
                            safety_issues=["agent_error" if not r else "not_grounded"], agent_mode=AGENT_MODE)
            return dict(_backup_answer(conn, uid, msg, clean), escalated=False, agent_mode=AGENT_MODE)
        ctx_user = _with_context(conn, uid, clean, r["text"])
        out = _out(r["text"], "chat", by=r["generated_by"], user=ctx_user)
        if not out["passed_safety"]:
            _log_block(msg, r["text"], out["safety_issues"])
            kept = _trim_for_gate(r["text"], ctx_user, out["safety_issues"])
            if kept:                                           # only the flagged sentences go; the rest passed again
                out = dict(_out(kept, "chat", by=r["generated_by"], user=ctx_user))
        if not out["passed_safety"] and (FEELING.search(msg) or "C4_mental_health" in out["safety_issues"]):
            # A reply to "I feel so bad today" that the final check blocked must not end in the generic "I can't share
            # that as written": answer kindly with fixed text instead (the low-mood support message when it reads as
            # low mood, otherwise a gentle check-in that points to support and offers to log her mood).
            text = safety.support_message() if safety.low_mood(msg) else HARD_DAY
            out = dict(out, text=text, kind="support" if safety.low_mood(msg) else "chat", generated_by="Fixed text (not AI)",
                       sources=[], passed_safety=True)
        elif not out["passed_safety"]:                         # any other block: the template answer, else a friendly line
            out = dict(out, **_backup_answer(conn, uid, msg, clean))
        if out["text"] != r["text"]:                           # keep the history true to what she saw
            _replace_last_reply(conn, uid, r["text"], out["text"], "support" if out.get("kind") == "support" else "fallback")
        return dict(out, escalated=False, agent_mode=AGENT_MODE, mode=r["mode"], tools=r["tools"], privacy_scrubbed=removed,
                    _stored=True)
    text, _ = _template_answer(conn, uid, msg)
    return dict(_out(text, "chat", user=clean), escalated=False, agent_mode=AGENT_MODE, privacy_scrubbed=removed)


def _template_answer(conn, uid, msg):
    """(text, matched_topic): the pre-written answer for common topics, filled with her numbers. Used when the agent
    is off, and as the backup when the agent's reply fails its checks. Every general statement cites a source page."""
    m = msg.lower()
    start, end = A.window(14)
    freq = {s["name"]: s for s in A.symptom_frequency(conn, uid, start, end)}
    if re.search(r"\b(pains?|painful|hurts?|hurting|aches?|aching)\b", m):    # pain that matched no red-flag rule
        text = PAIN_CAUTION
    elif re.search(r"sleep|tired|insomnia|wake|night sweat", m):
        text = _personal_sleep(conn, uid)
    elif re.search(r"hot fl", m):
        hf = freq.get("Hot flashes / hot flushes")
        n = hf["days"] if hf else 0
        text = ((f"You logged hot flashes on {n} of the last 14 days. " if n else "")
                + "Hot flashes are one of the most common symptoms of the menopause transition and can last for several years [S1]. "
                "Some people notice that things like hot drinks, alcohol, spicy food or a warm room set them off [S1]. "
                "A cool shower, a fan or a cold drink can help when one starts [KG63]. "
                "A clinician can talk you through the options if they're affecting your daily life.")
    elif re.search(r"hrt|hormone|estrogen|medication|medicine|pill|supplement|treatment", m):
        text = ("I can't recommend a treatment or medication for you, but I can share general information. "
                "Hormone replacement therapy is one option clinicians discuss for menopause symptoms, and it has benefits and risks that depend on the person [S5]. "
                "If you'd like, I can add a question about treatment options to your doctor visit prep in the Share tab.")
    elif re.search(r"brain fog|forget|memory|concentrat|focus", m):
        fog = freq.get("Brain fog", {}).get("days", 0)
        text = ((f"You logged brain fog on {fog} of the last 14 days. " if fog else "")
                + "Problems with memory and concentration are listed among menopause symptoms [S2]. "
                "Poor sleep can make focus harder too, so your sleep pattern may be worth discussing with a clinician.")
    elif re.search(r"perimenopause|menopause|what is|normal|how long", m):
        text = ("Perimenopause is the time leading up to menopause, when hormone levels change and periods often become irregular [S3]. "
                "Menopause is usually confirmed after 12 months without a period [S4]. "
                "I can't tell you which stage you're in, but you can see how your symptoms are changing over time in the Log tab.")
    elif re.search(r"share|tell|husband|mark|daughter|sofia|partner|explain|family", m):
        text = ("In the Share tab you invite someone with their own account and pick exactly which categories they see, like mood or sleep. "
                "Once they accept, what you log in those categories shows up for them automatically, and nothing else does. "
                "You can pause or stop it any time. If you'd like help putting it into words, I can draft a message for you to send yourself.")
    elif re.search(r"\b(track|log|start|begin|first)\b", m):
        text = ("A quick daily check-in is the best start: on Home, pick how today feels and add any symptoms, which takes about a minute. "
                "Log good days too. After a few days MenoEase can show patterns in your own data, like which symptoms come "
                "together or how they line up with your sleep. Doctors sometimes ask for a diary of sleep habits to understand "
                "what's going on [KG392], and your check-ins work the same way.")
    else:
        top = sorted(freq.values(), key=lambda s: -s["days"])[:3]
        listing = ", ".join(f"{s['short'].lower()} ({s['days']} days)" for s in top)
        logged = f"In the last 14 days your most logged symptoms were {listing}. " if listing else "I'm not sure I understood. "
        text = logged + "You can ask me about sleep, hot flashes, brain fog, or how to explain what you're going through to someone."
        return text, False
    return text, True


# ---------------------------------------------------------------- Share: doctor visit prep

def visit_prep(conn, days=30, appointment=None, uid="u_diane"):
    """Computed visit-prep report; when the agent is live it adds a short summary and questions tied to the data."""
    payload = A.visit_prep(conn, uid, days, appointment)
    r = _agent("visit_prep", conn, uid, days)
    if r:
        g = safety.gate(r["summary"] + "\n" + "\n".join(r["questions"]))
        if g["passed"]:
            payload["summary"] = r["summary"]
            payload["questions"] = r["questions"]
            payload["generated_by"] = r["generated_by"]
    payload.setdefault("generated_by", MOCK_LABEL)
    return payload


# ---------------------------------------------------------------- Chat: earlier conversations

HISTORY_LABEL = {"escalation": "Safety rule (not AI)", "support": "Safety rule (not AI)", "fixed": "Fixed text (not AI)",
                 "template": MOCK_LABEL, "fallback": "Safe fallback"}


def _chat_columns(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "origin" not in cols:                       # sandbox created before the chat history existed
        conn.execute("ALTER TABLE chat_messages ADD COLUMN origin TEXT NOT NULL DEFAULT 'live'")


def chat_history(conn, uid="u_diane", limit=300):
    """Earlier chat messages, oldest first, in the shape the chat screen uses for live replies. The synthetic demo
    history is generated once when the sandbox is created (none for a brand-new user)."""
    _chat_columns(conn)
    from . import demo_history
    if uid == "u_diane" and not demo_history.done(conn):
        # Only a sandbox made before db.create seeded the history gets here; a sandbox that started with no logs
        # (a new user) is marked at creation, so logging later never adds invented earlier chats.
        demo_history.seed_history(conn, today())
        conn.commit()
    rows = conn.execute("SELECT * FROM (SELECT id, role, content, mode, created_at, origin FROM chat_messages WHERE user_id=? "
                        "ORDER BY replace(created_at, ' ', 'T') DESC, id DESC LIMIT ?) ORDER BY replace(created_at, ' ', 'T'), id",
                        (uid, limit)).fetchall()
    out = []
    for r in rows:
        item = dict(id=r["id"], role="me" if r["role"] == "user" else "bot", text=r["content"], at=r["created_at"],
                    demo=r["origin"] == "demo", history=True)
        if item["role"] == "bot":
            item["escalated"] = r["mode"] == "escalation"
            item["kind"] = r["mode"] if r["mode"] in ("escalation", "support") else "chat"
            item["sources"] = [] if item["escalated"] else _sources(r["content"])
            item["generated_by"] = ("Earlier chat (synthetic demo history)" if item["demo"] and not item["escalated"]
                                    else HISTORY_LABEL.get(r["mode"], "MenoEase agent (earlier chat)"))
        out.append(item)
    return out


# ---------------------------------------------------------------- Chat: suggested questions

GENERIC_QUESTIONS = ["What symptoms should I start tracking?", "What happens during perimenopause?",
                     "How can I share my logs with my family?"]


def _template_questions(conn, uid):
    """Three different kinds of question from her own logs: her strongest pattern, what might help with her most
    frequent symptom, and what to ask her doctor. General questions when there is little data."""
    low = lambda x: x[:1].lower() + x[1:]
    pats = A.insight_patterns(conn, uid)
    top = A.symptom_frequency(conn, uid, *A.window(14), limit=3)
    qs = []
    if pats:
        p = pats[0]
        s = low(p.get("symptom") or "")
        qs.append({"sleep_link": f"Why do I sleep less on days with {s}?",
                   "trigger_link": f"Is my {s} linked to {(p.get('trigger') or '').lower()}?",
                   "rising": f"Why am I having more {s} lately?",
                   "easing": f"Why has my {s} eased off?",
                   "quiet": f"I haven't had {s} this week. Is that normal?",
                   "new": f"Is {s} a menopause symptom?",
                   "streak": f"What can help with {s}?",
                   "sleep_change": "Why has my sleep changed this week?"}[p["kind"]])
    for x in top:
        q = f"What can help with {low(x['short'])}?"
        if q not in qs:
            qs.append(q)
            break
    if top:
        qs.append(f"What should I ask my doctor about my {low(top[0]['short'])}?")
    fill = ["What patterns do you see in my logs?", "How has my sleep been lately?"] if top else GENERIC_QUESTIONS
    return (qs + [q for q in fill if q not in qs])[:3]


def chat_suggestions(conn, uid="u_diane"):
    """Three starter questions for the chat, from her own logs: written by the agent when it is live, otherwise built
    from her patterns, otherwise general questions for someone just starting."""
    r = _agent("chat_suggestions", conn, uid)
    if r and len(r["questions"]) == 3 and all(safety.review(q)["passed"] for q in r["questions"]):
        return dict(questions=r["questions"], generated_by=r["generated_by"])
    return dict(questions=_template_questions(conn, uid), generated_by=MOCK_LABEL)


# ---------------------------------------------------------------- Chat: "Ask about this" on the Home insight

ASK_ABOUT = re.compile(r"^\s*tell me more about this:\s*(.+?)\s*$", re.I | re.S)


def _insight_follow_up(conn, uid, msg):
    """Answer "Tell me more about this: <insight title>" from the insight itself (already computed and safety-checked)
    plus one thing to try, instead of a free-form reply that may trip the safety review. A logging gap gets a nudge to
    log. Returns None when the title is not today's insight (then the normal chat handles it)."""
    m = ASK_ABOUT.match(msg)
    if not m:
        return None
    ins = daily_insight(conn, uid)
    if not ins.get("passed_safety") or m.group(1).strip().lower().rstrip(".") != (ins.get("title") or "").strip().lower().rstrip("."):
        return None
    recent = A.logging_stats(conn, uid, *A.window(7))
    parts = [ins["text"]]
    gap = recent["days_logged"] <= 2
    if gap:
        parts.append("Logging good days helps too: with a few more check-ins I can compare how you feel with your sleep "
                     "and the things you tag, and point out what stands out. You can add today from the Log tab.")
    tip = next((t for t in daily_tips(conn, uid) if t["key"] not in ("visit", "log", "first_log")), None)
    if tip and not gap:
        cited = " ".join(x for x in re.split(r"(?<=\.)\s+", tip["detail"]) if "[KG" in x or "[S" in x)   # skip her numbers again
        parts.append(f"Something you could try: {tip['title'][0].lower() + tip['title'][1:]}." + (f" {cited}" if cited else ""))
    parts.append("Ask me anything else about it, or tell me how today is going.")
    text = "\n\n".join(parts)
    g = safety.gate(text)
    if not g["passed"]:
        return None
    return dict(text=text, kind="chat", escalated=False, generated_by=ins["generated_by"], sources=_sources(text),
                passed_safety=True, safety_issues=[], agent_mode=AGENT_MODE)
