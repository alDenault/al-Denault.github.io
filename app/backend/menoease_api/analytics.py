"""Deterministic analytics engine. Every user-specific number in the app is computed here with SQL over
journal_entries / entry_symptoms / wearable_daily. The (mock or real) agent only words these numbers.
Missing days are reported as missing, never filled in."""
import datetime as dt
import calendar as cal

from . import safety
from .seed import today

SEVERITY = {1: "mild", 2: "moderate", 3: "severe"}


def d(s) -> dt.date:
    return s if isinstance(s, dt.date) else dt.date.fromisoformat(s)


def window(days: int, end: dt.date | None = None):
    """Inclusive [start, end] covering `days` days ending at `end` (default: today)."""
    end = end or today()
    return end - dt.timedelta(days=days - 1), end


def short_name(name: str) -> str:
    """'Hot flashes / hot flushes' -> 'Hot flashes' for compact UI text."""
    return {"Hot flashes / hot flushes": "Hot flashes", "Insomnia / sleep disturbances": "Sleep disturbances",
            "Depression / low mood": "Low mood", "Heavy periods / flooding": "Heavy bleeding",
            "Dry / itchy skin": "Dry, itchy skin"}.get(name, name.split(" / ")[0].split(" (")[0])


# ---------------------------------------------------------------- entries

def entries(conn, uid, start, end):
    rows = conn.execute(
        "SELECT * FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ? ORDER BY entry_date",
        (uid, str(start), str(end))).fetchall()
    out = []
    for r in rows:
        syms = conn.execute(
            "SELECT s.id, s.name, s.category, es.severity, es.episodes FROM entry_symptoms es "
            "JOIN symptoms s ON s.id = es.symptom_id WHERE es.entry_id=? ORDER BY es.severity DESC, s.name", (r["id"],)).fetchall()
        trig = conn.execute(
            "SELECT t.name FROM entry_triggers et JOIN triggers t ON t.id = et.trigger_id WHERE et.entry_id=? ORDER BY t.name",
            (r["id"],)).fetchall()
        out.append(dict(
            date=r["entry_date"], mood=r["mood"], sleep_quality=r["sleep_quality"], period_flow=r["period_flow"],
            note=r["note"], updated_at=r["updated_at"],
            symptoms=[dict(id=s["id"], name=s["name"], short=short_name(s["name"]), category=s["category"],
                           severity=s["severity"], episodes=s["episodes"]) for s in syms],
            triggers=[t["name"] for t in trig]))
    return out


def entry(conn, uid, date):
    e = entries(conn, uid, date, date)
    return e[0] if e else None


def wearable(conn, uid, start, end):
    rows = conn.execute("SELECT * FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ? ORDER BY summary_date",
                        (uid, str(start), str(end))).fetchall()
    return {r["summary_date"]: dict(sleep_minutes=r["sleep_minutes"], awakenings=r["awakenings"], resting_hr=r["resting_hr"],
                                    steps=r["steps"], synced_at=r["synced_at"], source=r["source"]) for r in rows}


# ---------------------------------------------------------------- calendar and frequencies

def calendar_month(conn, uid, year: int, month: int):
    first = dt.date(year, month, 1)
    last = dt.date(year, month, cal.monthrange(year, month)[1])
    rows = conn.execute(
        "SELECT je.entry_date, je.mood, je.period_flow, MAX(es.severity) AS intensity, COUNT(es.symptom_id) AS n "
        "FROM journal_entries je LEFT JOIN entry_symptoms es ON es.entry_id = je.id "
        "WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? GROUP BY je.id", (uid, str(first), str(last))).fetchall()
    by_day = {r["entry_date"]: r for r in rows}
    wear = wearable(conn, uid, first, last)
    days = []
    for i in range(last.day):
        day = first + dt.timedelta(days=i)
        k = str(day)
        r = by_day.get(k)
        w = wear.get(k)
        days.append(dict(date=k, logged=r is not None, future=day > today(),
                         intensity=(r["intensity"] or 0) if r else None, symptom_count=r["n"] if r else 0,
                         mood=r["mood"] if r else None, period_flow=r["period_flow"] if r else None,
                         sleep_minutes=w["sleep_minutes"] if w else None, resting_hr=w["resting_hr"] if w else None,
                         steps=w["steps"] if w else None))
    elapsed = [x for x in days if not x["future"]]
    return dict(year=year, month=month, first_weekday=first.weekday(), days=days,
                days_logged=sum(x["logged"] for x in elapsed), days_elapsed=len(elapsed))


def symptom_frequency(conn, uid, start, end, limit=None):
    q = ("SELECT s.id, s.name, s.category, COUNT(*) AS days, ROUND(AVG(es.severity), 2) AS avg_severity, "
         "MAX(es.severity) AS max_severity, SUM(COALESCE(es.episodes, 0)) AS episodes "
         "FROM entry_symptoms es JOIN journal_entries je ON je.id = es.entry_id JOIN symptoms s ON s.id = es.symptom_id "
         "WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? GROUP BY s.id ORDER BY days DESC, avg_severity DESC, s.name")
    rows = conn.execute(q + (f" LIMIT {int(limit)}" if limit else ""), (uid, str(start), str(end))).fetchall()
    return [dict(id=r["id"], name=r["name"], short=short_name(r["name"]), category=r["category"], days=r["days"],
                 avg_severity=r["avg_severity"], max_severity=r["max_severity"], episodes=r["episodes"]) for r in rows]


def logging_stats(conn, uid, start, end):
    dates = {r[0] for r in conn.execute(
        "SELECT entry_date FROM journal_entries WHERE user_id=? AND entry_date BETWEEN ? AND ?", (uid, str(start), str(end)))}
    streak, day = 0, today()
    if str(day) not in dates:
        day -= dt.timedelta(days=1)                       # today not logged yet: streak counts up to yesterday
    while str(day) in dates:
        streak += 1
        day -= dt.timedelta(days=1)
    total = (d(end) - d(start)).days + 1
    return dict(days_logged=len(dates), days_total=total, streak=streak, logged_today=str(today()) in dates)


def week_over_week(conn, uid, end=None, top=4):
    end = end or today()
    this_start, this_end = window(7, end)
    last_start, last_end = window(7, this_start - dt.timedelta(days=1))
    now = {s["name"]: s for s in symptom_frequency(conn, uid, this_start, this_end)}
    before = {s["name"]: s for s in symptom_frequency(conn, uid, last_start, last_end)}
    names = sorted(set(now) | set(before), key=lambda n: -(now.get(n, {}).get("days", 0) + before.get(n, {}).get("days", 0)))[:top]
    out = []
    for n in names:
        a, b = now.get(n, {}).get("days", 0), before.get(n, {}).get("days", 0)
        out.append(dict(name=n, short=short_name(n), this_week=a, last_week=b, change=a - b,
                        direction="up" if a > b else ("down" if a < b else "same")))
    return dict(this_week=[str(this_start), str(this_end)], last_week=[str(last_start), str(last_end)], symptoms=out)


def sleep_vs_symptom(conn, uid, start, end, symptom="Night sweats"):
    """Average tracked sleep on mornings with vs. without a logged symptom (only days with BOTH a log and a sync)."""
    rows = conn.execute(
        "SELECT w.sleep_minutes, EXISTS (SELECT 1 FROM entry_symptoms es JOIN symptoms s ON s.id = es.symptom_id "
        "  WHERE es.entry_id = je.id AND s.name = ?) AS has "
        "FROM journal_entries je JOIN wearable_daily w ON w.user_id = je.user_id AND w.summary_date = je.entry_date "
        "WHERE je.user_id=? AND je.entry_date BETWEEN ? AND ? AND w.sleep_minutes IS NOT NULL",
        (symptom, uid, str(start), str(end))).fetchall()
    w = [r[0] for r in rows if r[1]]
    wo = [r[0] for r in rows if not r[1]]
    if len(w) < 3 or len(wo) < 3:
        return dict(symptom=symptom, enough_data=False, n_with=len(w), n_without=len(wo))
    a, b = sum(w) / len(w), sum(wo) / len(wo)
    return dict(symptom=symptom, short=short_name(symptom), enough_data=True, n_with=len(w), n_without=len(wo),
                avg_with=round(a), avg_without=round(b), difference=round(b - a))


def cycle(conn, uid):
    rows = conn.execute("SELECT entry_date, period_flow FROM journal_entries WHERE user_id=? ORDER BY entry_date", (uid,)).fetchall()
    bleeding = [d(r[0]) for r in rows if r[1] not in ("none", "spotting")]
    starts, prev = [], None
    for day in bleeding:                                  # a new period = bleeding after 10+ bleeding-free days
        if prev is None or (day - prev).days > 10:
            starts.append(day)
        prev = day
    lengths = [(b - a).days for a, b in zip(starts, starts[1:])]
    heavy = [r[0] for r in rows if r[1] == "heavy"]
    last = starts[-1] if starts else None
    return dict(period_starts=[str(s) for s in starts], cycle_lengths=lengths,
                last_period_start=str(last) if last else None,
                days_since_last_period=(today() - last).days if last else None, heavy_days=heavy)


def fmt_minutes(m):
    if m is None:
        return None
    return f"{int(m) // 60}h {int(m) % 60:02d}m"


def health_source_name(stored):
    """'Apple Health (simulated)' -> 'Apple Health'. None when nothing is connected. The connection is simulated:
    the sleep, heart rate and steps rows are synthetic whichever source is shown."""
    return stored.replace("(simulated)", "").strip() if stored else None


def glance(conn, uid):
    start, end = window(7, today())
    wear = wearable(conn, uid, start, end)
    nights = []
    for i in range(7):
        day = str(start + dt.timedelta(days=i))
        w = wear.get(day)
        nights.append(dict(date=day, sleep_minutes=w["sleep_minutes"] if w else None))
    vals = [n["sleep_minutes"] for n in nights if n["sleep_minutes"] is not None]
    latest = conn.execute("SELECT * FROM wearable_daily WHERE user_id=? ORDER BY summary_date DESC LIMIT 1", (uid,)).fetchone()
    hr7 = conn.execute("SELECT AVG(resting_hr) FROM wearable_daily WHERE user_id=? AND summary_date BETWEEN ? AND ?",
                       (uid, str(start), str(end))).fetchone()[0]
    prof = conn.execute("SELECT wearable_source FROM profiles WHERE user_id=?", (uid,)).fetchone()
    connected = health_source_name(prof[0] if prof else None)
    return dict(source=f"{connected or 'Fitbit'} (simulated data)", connected=connected, nights=nights,
                avg_sleep_minutes=round(sum(vals) / len(vals)) if vals else None, nights_missing=7 - len(vals),
                latest_date=latest["summary_date"] if latest else None,
                resting_hr=latest["resting_hr"] if latest else None, resting_hr_7d=round(hr7) if hr7 else None,
                steps=latest["steps"] if latest else None, last_synced=latest["synced_at"] if latest else None)


def flagged_entries(conn, uid, start, end):
    """Entries that the red-flag rules (safety_eval) match, plus very heavy bleeding days."""
    out = []
    for e in entries(conn, uid, start, end):
        matches = safety.entry_red_flags(e)
        if e["period_flow"] == "heavy" or matches:
            out.append(dict(date=e["date"], reason=", ".join(m["name"] for m in matches) or "Very heavy bleeding logged",
                            note=e["note"]))
    return out


# ---------------------------------------------------------------- composite views

def insights(conn, uid, days=30):
    start, end = window(days)
    return dict(
        range=[str(start), str(end)],
        top_symptoms=symptom_frequency(conn, uid, start, end, limit=6),
        logging=logging_stats(conn, uid, start, end),
        week_over_week=week_over_week(conn, uid),
        sleep_vs_night_sweats=sleep_vs_symptom(conn, uid, start, end),
        cycle=cycle(conn, uid),
        sleep=glance(conn, uid),
        sleep_window=sleep_average(conn, uid, start, end),
    )


def sleep_average(conn, uid, start, end):
    """Average tracked sleep over the same window as the other numbers (missing nights are left out, never filled in)."""
    w = wearable(conn, uid, start, end)
    s = [v["sleep_minutes"] for v in w.values() if v["sleep_minutes"] is not None]
    return dict(avg_minutes=round(sum(s) / len(s)) if s else None, nights_tracked=len(s),
                nights_under_6h=sum(1 for x in s if x < 360))


def visit_prep(conn, uid, days=30, appointment=None):
    start, end = window(days)
    w = wearable(conn, uid, start, end)
    sleeps = [v["sleep_minutes"] for v in w.values() if v["sleep_minutes"] is not None]
    hrs = [v["resting_hr"] for v in w.values() if v["resting_hr"] is not None]
    first_half = symptom_frequency(conn, uid, start, start + dt.timedelta(days=days // 2 - 1))
    second_half = symptom_frequency(conn, uid, start + dt.timedelta(days=days // 2), end)
    fh = {s["name"]: s["days"] for s in first_half}
    changes = []
    for s in second_half[:5]:
        before = fh.get(s["name"], 0)
        if s["days"] - before >= 2:
            changes.append(f"{s['short']} more often in the last {days - days // 2} days ({s['days']} days vs {before} before)")
        elif before - s["days"] >= 2:
            changes.append(f"{s['short']} less often in the last {days - days // 2} days ({s['days']} days vs {before} before)")
    return dict(
        range=[str(start), str(end)], days=days, appointment_date=appointment,
        logging=logging_stats(conn, uid, start, end),
        symptoms=symptom_frequency(conn, uid, start, end, limit=8),
        sleep=dict(avg_minutes=round(sum(sleeps) / len(sleeps)) if sleeps else None,
                   nights_under_6h=sum(1 for s in sleeps if s < 360), nights_tracked=len(sleeps), nights_missing=days - len(sleeps)),
        resting_hr_avg=round(sum(hrs) / len(hrs)) if hrs else None,
        sleep_vs_night_sweats=sleep_vs_symptom(conn, uid, start, end),
        cycle=cycle(conn, uid),
        changes=changes,
        flagged=flagged_entries(conn, uid, *window(90)),
        questions=[
            "My hot flashes and night sweats have become more frequent. What could be contributing, and what options can we discuss?",
            "Night sweats seem to cut my sleep short. What can help me sleep through the night?",
            "I had one very heavy bleeding day. Is that something we should look into?",
            "Brain fog is affecting my work. Is it related, and what can I try?",
        ],
    )


# ---------------------------------------------------------------- Home insight: the last few days

def _day_label(day: dt.date) -> str:
    diff = (today() - day).days
    return "today" if diff == 0 else "yesterday" if diff == 1 else f"{day:%A}"


def recent_summary(conn, uid, days=3, baseline_days=14):
    """What she logged over the last few days, compared with the two weeks before. Feeds the Home insight.

    The window ends today if today has symptoms logged, otherwise yesterday (today's check-in is often still to come).
    Sleep is the wearable night that ends on that morning. Missing days and nights stay missing."""
    t = today()
    end = t if (entry(conn, uid, t) or {}).get("symptoms") else t - dt.timedelta(days=1)
    start = end - dt.timedelta(days=days - 1)
    b_end = start - dt.timedelta(days=1)
    b_start = b_end - dt.timedelta(days=baseline_days - 1)
    logs = {e["date"]: e for e in entries(conn, uid, start, end)}
    wear = wearable(conn, uid, start, end)
    day_rows = []
    for i in range(days):
        day = end - dt.timedelta(days=i)                    # newest first
        e, w = logs.get(str(day)), wear.get(str(day)) or {}
        day_rows.append(dict(date=str(day), label=_day_label(day), logged=bool(e and e["symptoms"]),
                             symptoms=[dict(name=s["short"], severity=SEVERITY[s["severity"]]) for s in (e or {}).get("symptoms", [])],
                             mood=(e or {}).get("mood"), sleep_minutes=w.get("sleep_minutes"), awakenings=w.get("awakenings")))
    logged = [r for r in day_rows if r["logged"]]
    base = {s["short"]: s for s in symptom_frequency(conn, uid, b_start, b_end)}
    b_logged = logging_stats(conn, uid, b_start, b_end)["days_logged"]
    counts = {}
    for r in logged:
        for s in r["symptoms"]:
            c = counts.setdefault(s["name"], dict(name=s["name"], recent_days=0, worst=0, latest_severity=None))
            c["recent_days"] += 1
            c["worst"] = max(c["worst"], {"mild": 1, "moderate": 2, "severe": 3}[s["severity"]])
            c["latest_severity"] = c["latest_severity"] or s["severity"]
    symptoms = sorted(counts.values(), key=lambda c: (-c["recent_days"], -c["worst"], c["name"]))
    for c in symptoms:
        c["worst"] = SEVERITY[c["worst"]]
        c["baseline_days"] = base.get(c["name"], {}).get("days", 0)
    recent_sleep = [r["sleep_minutes"] for r in day_rows if r["sleep_minutes"] is not None]
    b_sleep = sleep_average(conn, uid, b_start, b_end)
    last = conn.execute("SELECT MAX(entry_date) FROM journal_entries je WHERE user_id=? AND EXISTS "
                        "(SELECT 1 FROM entry_symptoms es WHERE es.entry_id = je.id)", (uid,)).fetchone()[0]
    return dict(
        window=[str(start), str(end)], days=days, days_logged=len(logged), day_rows=day_rows, symptoms=symptoms,
        baseline=dict(window=[str(b_start), str(b_end)], days=baseline_days, days_logged=b_logged),
        sleep=dict(recent_avg=round(sum(recent_sleep) / len(recent_sleep)) if recent_sleep else None,
                   recent_nights=len(recent_sleep), baseline_avg=b_sleep["avg_minutes"], baseline_nights=b_sleep["nights_tracked"]),
        last_logged=last)


# ---------------------------------------------------------------- Home insight: patterns worth pointing out

def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def insight_patterns(conn, uid, as_of: dt.date | None = None):
    """Candidate findings for the Home insight, strongest first. Each is computed from her own logs only:

      sleep_link   less tracked sleep on days with a symptom (last 30 days)
      trigger_link a symptom more common on days she tagged a trigger (last 30 days)
      rising/easing a symptom on more/fewer of the last 7 days than in the 14 days before
      new          a symptom in the last 3 days that she hadn't logged in the month before
      quiet        a symptom she logged often that hasn't come up in the last 7 days
      streak       a symptom on 3+ days in a row up to the latest log
      sleep_change average sleep over the last 7 nights vs the 14 before

    `as_of` computes them as they looked on an earlier day (used by the demo chat history).

    Thresholds keep out tiny differences; they are associations in her own data, not causes."""
    t = today()
    if as_of:                                           # the same findings as they looked on an earlier day
        end = as_of
    else:
        end = t if (entry(conn, uid, t) or {}).get("symptoms") else t - dt.timedelta(days=1)
    day = lambda k: end - dt.timedelta(days=k)
    logs = {e["date"]: e for e in entries(conn, uid, day(32), end) if e["symptoms"]}
    wear = wearable(conn, uid, day(32), end)
    sleep = {k: v["sleep_minutes"] for k, v in wear.items() if v["sleep_minutes"] is not None}

    def dates(a, b):                                    # logged dates between day(a) and day(b), b < a
        return [str(day(k)) for k in range(b, a + 1) if str(day(k)) in logs]

    has = lambda d, s: any(x["short"] == s for x in logs[d]["symptoms"])
    out = []
    last30, week, prev14 = dates(29, 0), dates(6, 0), dates(20, 7)
    names = sorted({x["short"] for d in last30 for x in logs[d]["symptoms"]})

    for s in names:
        with_s = [sleep[d] for d in last30 if d in sleep and has(d, s)]
        without = [sleep[d] for d in last30 if d in sleep and not has(d, s)]
        if len(with_s) >= 4 and len(without) >= 3:
            diff = _mean(without) - _mean(with_s)
            if diff >= 30:
                out.append(dict(kind="sleep_link", symptom=s, score=60 + min(diff, 90) / 3, window_days=30,
                                days_with=len(with_s), days_without=len(without), avg_with=round(_mean(with_s)),
                                avg_without=round(_mean(without)), difference=round(diff)))

    trig_days = {}
    for d in last30:
        for tg in logs[d]["triggers"]:
            if tg == "Poor sleep":                      # an outcome she tags, not a trigger to compare against
                continue
            trig_days.setdefault(tg, []).append(d)
    for tg, tdays in trig_days.items():
        other = [d for d in last30 if d not in tdays]
        if len(tdays) < 3 or len(other) < 3:
            continue
        best = None
        for s in names:
            a, b = sum(has(d, s) for d in tdays), sum(has(d, s) for d in other)
            lift = a / len(tdays) - b / len(other)
            if a >= 3 and lift >= 0.35 and (not best or lift > best["lift"]):
                best = dict(kind="trigger_link", symptom=s, trigger=tg, score=55 + 40 * lift, window_days=30, lift=lift,
                            with_trigger=a, trigger_days=len(tdays), without_trigger=b, other_days=len(other))
        if best:
            out.append(best)

    if len(week) >= 4 and len(prev14) >= 7:
        for s in names:
            a, b = sum(has(d, s) for d in week), sum(has(d, s) for d in prev14)
            diff = a / len(week) - b / len(prev14)
            base = dict(symptom=s, this_week=a, week_logged=len(week), before=b, before_logged=len(prev14))
            if a >= 3 and diff >= 0.3:
                out.append(dict(kind="rising", score=55 + 30 * diff, **base))
            elif a == 0 and b >= 5:
                out.append(dict(kind="quiet", score=50 + b, **base))
            elif b >= 4 and diff <= -0.3:
                out.append(dict(kind="easing", score=48 + 20 * -diff, **base))

    recent3, month_before = dates(2, 0), dates(32, 3)
    if len(month_before) >= 10:
        seen = {x["short"] for d in month_before for x in logs[d]["symptoms"]}
        for d in recent3:
            for x in logs[d]["symptoms"]:
                if x["short"] not in seen and not any(p["kind"] == "new" and p["symptom"] == x["short"] for p in out):
                    out.append(dict(kind="new", symptom=x["short"], score=72, date=d, label=_day_label(dt.date.fromisoformat(d)),
                                    severity=SEVERITY[x["severity"]], month_logged=len(month_before)))

    if str(end) in logs:
        for x in logs[str(end)]["symptoms"]:
            n = 0
            while str(day(n)) in logs and has(str(day(n)), x["short"]):
                n += 1
            if n >= 3:
                out.append(dict(kind="streak", symptom=x["short"], score=40 + n, days=n))

    w7 = [sleep[str(day(k))] for k in range(7) if str(day(k)) in sleep]
    w14 = [sleep[str(day(k))] for k in range(7, 21) if str(day(k)) in sleep]
    if len(w7) >= 4 and len(w14) >= 7 and abs(_mean(w14) - _mean(w7)) >= 30:
        drop = _mean(w14) - _mean(w7)
        out.append(dict(kind="sleep_change", symptom=None, score=(50 if drop > 0 else 42) + abs(drop) / 3,
                        direction="down" if drop > 0 else "up", avg_week=round(_mean(w7)), nights_week=len(w7),
                        avg_before=round(_mean(w14)), nights_before=len(w14)))

    out.sort(key=lambda p: -p["score"])
    seen_sym, ranked = set(), []
    for p in out:                                       # one finding per symptom
        if p["symptom"] and p["symptom"] in seen_sym:
            continue
        seen_sym.add(p["symptom"])
        ranked.append(p)
    return ranked
