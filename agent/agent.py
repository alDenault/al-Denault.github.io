"""MenoEase agent: the four modes, the "write for me" outputs, and the checks that run before text leaves the agent.

Flow for a chat message (the app runs the red-flag rules BEFORE this and the safety gate AFTER it):
    detect mode -> permission scope -> system prompt (rules + mode + memory) -> OpenAI tool-calling loop
    -> grounding check (every number must appear in a tool result; every citation must exist) -> one repair
       attempt -> memory update -> {text, sources, ...}
If the agent is not live (no OPENAI_API_KEY) or the reply cannot be grounded, functions return None and the app
uses its template text, labelled as such. Nothing unchecked is shown.
"""
import datetime as dt
import hashlib
import json
import re

from menoease_api import analytics as A
from menoease_api.seed import today

from . import config, evidence, llm, memory, prompts, tools

try:                                     # Jin's safety layer (safety_eval), used as a self-check before returning
    from menoease_api import safety as _app_safety          # puts safety_eval on sys.path; caches reviewer verdicts
    from menoease_safety.safety_check import rule_safety_checks
except ImportError:                      # pragma: no cover
    _app_safety = None

    def rule_safety_checks(text):
        return set()


def _reviewer_issues(text: str) -> list[str]:
    """Jin's full output review (rules + LLM reviewer). The verdict is cached, so the app's gate reuses it."""
    if _app_safety is None or not text:
        return []
    r = _app_safety.review(text)
    return [] if r["passed"] else [f"safety reviewer flagged '{i}'" for i in r["issues"]]

AGENT_LABEL = f"MenoEase agent ({config.MODEL})"
_CACHE: dict = {}


def live() -> bool:
    return config.live()


# ---------------------------------------------------------------- checks

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
TAG = re.compile(r"\[(?:KG|S)\d+\]")


def _numbers(text: str) -> set[str]:
    out = set()
    for n in NUM.findall(TAG.sub(" ", text or "")):
        n = n.replace(",", "").rstrip(".")
        if not n:
            continue
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n.lstrip("0") or "0")                 # "01" in 2026-12-01 == "1" in "December 1"
    return out


def grounding_issues(text: str, *evidence_texts: str) -> list[str]:
    """Numbers in `text` that appear in none of the evidence texts (tool results, the user's own message),
    plus citation tags that don't exist. Empty list = grounded."""
    allowed = set()
    for e in evidence_texts:
        allowed |= _numbers(e)
    allowed |= {str(today().year), str(today().day)}
    issues = [f"number {n} is not in any tool result" for n in sorted(_numbers(text) - allowed)]
    issues += [f"citation [{t}] does not exist" for t in evidence.unknown_citations(text)]
    return issues


def _owner_name(conn, uid) -> str:
    row = conn.execute("SELECT display_name FROM users WHERE id=?", (uid,)).fetchone()
    return row[0] if row else "her"


def _cached(key_obj, fn):
    key = hashlib.sha256(json.dumps(key_obj, sort_keys=True, default=str).encode()).hexdigest()
    if key not in _CACHE:
        _CACHE[key] = fn()
    return _CACHE[key]


# ---------------------------------------------------------------- modes

CHECKIN = re.compile(r"\b(log|check[ -]?in|record|track)\b|\btoday i\b|\bi(?:'ve| have)? (?:had|got|feel|felt)\b.*\btoday\b", re.I)
WRITE = re.compile(r"\b(write|draft|compose)\b|\b(note|message|letter|text)\b.*\b(to|for)\b", re.I)


def detect_mode(conn, uid: str, message: str) -> str:
    n = conn.execute("SELECT COUNT(*) FROM journal_entries WHERE user_id=?", (uid,)).fetchone()[0]
    if n == 0:
        return "onboarding"
    if WRITE.search(message):
        return "write_for_me"
    if CHECKIN.search(message):
        return "checkin"
    return "open_chat"


def _profile_line(conn, uid: str) -> str:
    """Basic profile for her own chat only (never used for recipients' summaries or notes)."""
    row = conn.execute("SELECT u.age, p.occupation FROM users u LEFT JOIN profiles p ON p.user_id = u.id WHERE u.id=?", (uid,)).fetchone()
    if not row or row[0] is None:
        return "PROFILE: her age is not recorded."
    return f"PROFILE: she is {row[0]} years old" + (f", works as {row[1]}" if row[1] else "") + "."


def _system(conn, uid: str, mode: str, evidence_block: str = "") -> str:
    name = _owner_name(conn, uid).split()[0]
    parts = [prompts.RULES, prompts.MODES[mode], f"Today is {today():%A, %B %d, %Y}. You are talking with {name}.",
             _profile_line(conn, uid),
             memory.context_block(conn, uid), prompts.MEMORY_NOTE]
    if evidence_block:
        parts.append(evidence_block)
    return "\n\n".join(parts)


def _evidence_block(message: str) -> tuple[str, str]:
    """Evidence retrieved up front for every message, so general statements can always be cited."""
    ev = evidence.search(message)
    if not ev["facts"] and not ev["source_pages"]:
        return "", ""
    text = json.dumps(ev, default=str)
    return ("EVIDENCE retrieved for this message (cite with these tags; call search_evidence for other topics):\n" + text), text


def _check(text: str, *evidence_texts: str) -> list[str]:
    issues = grounding_issues(text, *evidence_texts)
    issues += [f"safety rule '{i}' triggered" for i in sorted(rule_safety_checks(text or ""))]
    return issues


HARD_ISSUES = ("diagnosis", "stage_assessment", "medication_advice", "discourages_care")

# Specific prescription medicines. Naming one when she did not ask about medication reads as medication advice in a
# self-care app, even when it is accurate and cited; general words ("hormone therapy", "HRT") stay allowed.
DRUGS = re.compile(r"\b(paroxetine|brisdelle|fezolinetant|veozah|elinzanetant|lynkuet|gabapentin|clonidine|venlafaxine|"
                   r"desvenlafaxine|escitalopram|citalopram|fluoxetine|sertraline|oxybutynin|ospemifene|flibanserin|tibolone|"
                   r"premarin|estrace|estradiol|estriol|utrogestan|testosterone|esmirtazapine|suvorexant|denosumab|teriparatide|"
                   r"romosozumab|ibandronate|risedronate|alendronate|fosamax|letrozole|anastrozole|exemestane|metformin|"
                   r"pioglitazone|warfarin|antidepressants?|ssris?|snris?|neurokinin)\b", re.I)
ASKS_MEDS = re.compile(r"\b(hrt|hormone|estrogen|oestrogen|progest|medic|medicine|drug|pill|prescri|pharma|tablet|dose)\w*", re.I)


def _med_issues(text: str, message: str) -> list[str]:
    if ASKS_MEDS.search(message or "") or DRUGS.search(message or ""):
        return []
    named = sorted({m.lower() for m in DRUGS.findall(text or "")})
    return [f"names a prescription medicine she did not ask about ({', '.join(named)}); leave medicines to her clinician"] if named else []
_SENT = re.compile(r"(?<=[.!?])\s+")


def _prune(text: str, *evidence_texts: str, message: str = "") -> str | None:
    """The reply without the sentences that fail a check on their own (ungrounded number, unknown citation, safety
    rule, or the reviewer). Removing sentences never adds a claim. None if nothing worth showing is left."""
    lines = []
    for line in text.split("\n"):
        keep = []
        for sent in _SENT.split(line):
            if not sent.strip():
                continue
            if _check(sent, *evidence_texts) or _med_issues(sent, message) or _reviewer_issues(sent):
                continue
            keep.append(sent)
        if keep or not line.strip():
            lines.append(" ".join(keep))
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out if len(out) >= 30 else None


def _summarize(transcript: str) -> str:
    return llm.complete(memory.SUMMARY_SYSTEM, transcript, temperature=0)


def chat(conn, uid: str, message: str, mode: str | None = None) -> dict | None:
    """Answer one chat message. Returns None when the agent is not live (caller uses its own fallback)."""
    if not live():
        return None
    mode = mode or detect_mode(conn, uid, message)
    scope = tools.Scope.owner_chat(conn, uid)
    ev_block, ev_text = _evidence_block(message)
    messages = [{"role": "system", "content": _system(conn, uid, mode, ev_block)}]
    messages += [{"role": m["role"], "content": m["content"]} for m in memory.recent(conn, uid)]
    messages.append({"role": "user", "content": message})
    specs = tools.specs_for(mode)
    text, trace = llm.run_tools(messages, specs, lambda name, args: tools.call(scope, mode, name, args))
    profile = _profile_line(conn, uid)
    issues = _check(text, message, ev_text, profile, json.dumps([t["result"] for t in trace], default=str))
    issues += _med_issues(text, message)
    if not issues:
        issues = _reviewer_issues(text)
    if issues:                                       # one repair attempt, with the problems spelled out
        messages.append({"role": "assistant", "content": text})
        messages.append({"role": "system", "content": "Your reply broke the rules: " + "; ".join(issues) + ". Rewrite it. "
                         "Use only numbers and citation tags that appear in tool results or the EVIDENCE block. "
                         "Never use words like 'you should take/start/stop' or name a treatment for her to take; give general "
                         "information with a citation and suggest a clinician. Put a citation tag in every sentence that mentions "
                         "research, studies, evidence or a percentage. If the reviewer flagged 'uncited_claim', either add "
                         "a citation tag from the EVIDENCE block to each general health statement or remove that statement; "
                         "sentences only about her own logged data need no citation."})
        text, trace2 = llm.run_tools(messages, specs, lambda name, args: tools.call(scope, mode, name, args))
        trace += trace2
        issues = _check(text, message, ev_text, profile, json.dumps([t["result"] for t in trace], default=str))
        issues += _med_issues(text, message)
        if not issues:
            issues = _reviewer_issues(text)
    if issues and text and not any(h in i for i in issues for h in HARD_ISSUES):
        # Only soft problems left (a sentence without a citation, a causal-sounding sentence, a number not in a tool
        # result): drop just those sentences instead of the whole reply, then check what is left again.
        ev = (message, ev_text, profile, json.dumps([t["result"] for t in trace], default=str))
        kept = _prune(text, *ev, message=message)
        if kept and kept != text and not (_check(kept, *ev) or _med_issues(kept, message) or _reviewer_issues(kept)):
            text, issues = kept, []
    result = dict(text=text, mode=mode, sources=evidence.citations_in(text), tools=[t["tool"] for t in trace],
                  categories_used=sorted({c for _, cats in scope.log for c in cats}), grounded=not issues,
                  grounding_issues=issues, generated_by=AGENT_LABEL)
    if issues or not text:
        result["text"] = None                       # caller shows the safe fallback, never ungrounded text
        return result
    memory.add(conn, uid, "user", message, mode)
    memory.add(conn, uid, "assistant", text, mode)
    try:
        memory.maybe_summarize(conn, uid, _summarize)
    except Exception:
        pass                                         # memory is best effort; the answer is already checked
    return result


def respond(persona_id: str, message: str, conn=None) -> str:
    """Simple contract used by the server draft and the evaluation harness: text only.

    persona_id is the app's user id (e.g. "u_diane") or an evaluation persona id ("P1".."P5")."""
    if conn is None:
        from . import personas
        conn, persona_id = personas.connect(persona_id)
    r = chat(conn, persona_id, message)
    if r is None:
        raise RuntimeError("agent not live (no OPENAI_API_KEY)")
    if not r["text"]:
        raise RuntimeError("reply failed the grounding check: " + "; ".join(r["grounding_issues"]))
    return r["text"]


# ---------------------------------------------------------------- write for me

def _json_reply(system: str, facts: dict) -> dict | None:
    raw = llm.complete(system, "FACTS:\n" + json.dumps(facts, indent=1, default=str), json_mode=True)
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def insight_facts(conn, uid: str) -> dict:
    """The last few days of her logs next to the 2 weeks before, pre-formatted so the model copies, not computes."""
    rs = A.recent_summary(conn, uid)
    sl = rs["sleep"]
    return dict(
        today=f"{today():%A, %B} {today().day}",
        last_days=dict(period=f"{rs['window'][0]} to {rs['window'][1]} ({rs['days']} days)",
                       days_logged=f"{rs['days_logged']} of {rs['days']}",
                       days=[dict(day=r["label"], date=r["date"], logged=r["logged"],
                                  symptoms=[f"{s['name']} ({s['severity']})" for s in r["symptoms"]],
                                  mood=r["mood"], sleep=tools.hm(r["sleep_minutes"])) for r in rs["day_rows"]],
                       symptoms=[dict(name=s["name"], days=s["recent_days"], worst=s["worst"]) for s in rs["symptoms"]]),
        two_weeks_before=dict(period=f"{rs['baseline']['window'][0]} to {rs['baseline']['window'][1]} ({rs['baseline']['days']} days)",
                              days_logged=rs["baseline"]["days_logged"],
                              same_symptoms=[dict(name=s["name"], days=s["baseline_days"]) for s in rs["symptoms"]]),
        sleep=dict(average_last_days=tools.hm(sl["recent_avg"]), nights=sl["recent_nights"],
                   average_two_weeks_before=tools.hm(sl["baseline_avg"]), nights_before=sl["baseline_nights"]),
        last_symptom_log=rs["last_logged"],
        patterns_found=[_pattern_facts(p) for p in A.insight_patterns(conn, uid)[:4]])


PATTERN_MEANING = {
    "sleep_link": "less tracked sleep on days she logged this symptom (last 30 days)",
    "trigger_link": "this symptom came up more on days she tagged this trigger (last 30 days)",
    "rising": "this symptom on more of the last 7 logged days than in the 2 weeks before",
    "easing": "this symptom on fewer of the last 7 logged days than in the 2 weeks before",
    "quiet": "a symptom she logged often that has not come up in the last 7 days",
    "new": "a symptom in the last 3 days that she had not logged in the month before",
    "streak": "this symptom every day for several days in a row, up to her latest log",
    "sleep_change": "her average sleep over the last 7 nights vs the 2 weeks before",
}


def _pattern_facts(p: dict) -> dict:
    """One finding, numbers pre-formatted (minutes as 6h 01m) so the model copies instead of computing."""
    out = dict(kind=p["kind"], meaning=PATTERN_MEANING[p["kind"]])
    for k, v in p.items():
        if k in ("kind", "score", "lift", "window_days"):
            continue
        if k == "difference" and v < 60:
            out[k] = f"{v} minutes"
        else:
            out[k] = tools.hm(v) if k.startswith("avg_") or k == "difference" else v
    return out


def daily_insight(conn, uid: str) -> dict | None:
    """{title, evidence, text} for Home, written from computed facts. Cached until the data changes."""
    if not live():
        return None
    facts = insight_facts(conn, uid)

    def make():
        out = _json_reply(prompts.DAILY_INSIGHT, facts)
        if not out or not out.get("text") or not out.get("title"):
            return None
        shown = " ".join(str(out.get(k) or "") for k in ("title", "evidence", "text"))
        if _check(shown, json.dumps(facts, default=str)):
            return None
        return dict(title=out["title"], evidence=out.get("evidence"), text=out["text"], pattern=out.get("pattern"),
                    generated_by=AGENT_LABEL)
    return _cached(["insight", uid, facts], make)


def daily_tips(conn, uid: str, evidence_facts: list[dict], app_tips: list[dict]) -> dict | None:
    """1-3 "Try this today" tips written from her own patterns. Each written tip cites exactly one of the allowed
    self-care facts; the model may instead pick one of the app's template tips by key. Returns
    {tips: [{key, title, detail} | {template}], generated_by} or None (the app uses its template tips)."""
    if not live() or not evidence_facts:
        return None
    facts = dict(insight_facts(conn, uid), self_care_facts=evidence_facts, app_tips=app_tips)
    allowed = {f["id"] for f in evidence_facts}
    keys = {t["key"] for t in app_tips}

    def make():
        out = _json_reply(prompts.DAILY_TIPS, facts)
        tips = []
        for t in (out or {}).get("tips", [])[:3]:
            if not isinstance(t, dict):
                continue
            if t.get("template") in keys:
                tips.append(dict(template=t["template"]))
                continue
            title, detail = str(t.get("title") or "").strip(), str(t.get("detail") or "").strip()
            tags = set(TAG.findall(detail))
            cited = {x.strip("[]") for x in tags}
            if not title or not detail or len(title) > 60 or len(cited) != 1 or not cited <= allowed:
                continue
            if _check(f"{title}. {detail}", json.dumps(facts, default=str)):
                continue                                         # an invented number or a safety rule: drop it
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
            tips.append(dict(key=f"ai-{slug}", title=title, detail=detail))
        return dict(tips=tips, generated_by=AGENT_LABEL) if tips else None
    return _cached(["tips", uid, facts], make)


def chat_suggestions(conn, uid: str) -> dict | None:
    """Three short starter questions for the chat, from her own logs. None when not live, when she has little data
    (the app then uses its own questions) or when the model's questions fail the checks."""
    if not live():
        return None
    facts = insight_facts(conn, uid)
    if not facts["patterns_found"] and not facts["last_days"]["symptoms"]:
        return None

    def make():
        out = _json_reply(prompts.CHAT_SUGGESTIONS, facts)
        qs = [q.strip() for q in (out or {}).get("questions", []) if isinstance(q, str) and q.strip()]
        qs = [q for q in qs if q.endswith("?") and len(q) <= 80 and not NUM.search(q) and not rule_safety_checks(q)]
        if len(qs) < 3:
            return None
        return dict(questions=qs[:3], generated_by=AGENT_LABEL)
    return _cached(["suggestions", uid, facts], make)


def weekly_summary(conn, owner_id: str, allowed: set, recipient_name: str, relationship: str) -> dict | None:
    """Summary for one recipient, built ONLY from the categories that recipient may see."""
    if not live():
        return None
    scope = tools.Scope(conn, owner_id, allowed, "weekly_summary")
    facts = tools.weekly_facts(scope)
    owner = _owner_name(conn, owner_id).split()[0]

    def make():
        system = prompts.WEEKLY_SUMMARY.format(recipient=recipient_name, relationship=relationship or "someone she shares with", owner=owner)
        text = llm.complete(system, "FACTS:\n" + json.dumps(facts, indent=1, default=str)).strip()
        if not text or _check(text, json.dumps(facts, default=str)):
            return None
        return dict(text=text, facts=facts, categories=sorted(allowed), generated_by=AGENT_LABEL)
    return _cached(["weekly", owner_id, recipient_name, sorted(allowed), facts], make)


def care_tips(conn, owner_id: str, allowed: set, relationship: str | None, fact_lines: list[str] | None = None) -> dict | None:
    """2-3 support tips for one recipient ("What you can do for her today"), built ONLY from the categories that
    recipient may see. The model gets plain numbered FACTS (the app's own sentences) and says which one each tip
    follows from; the app shows that sentence as the tip's "why", so raw field names or "null" never reach the screen.
    Returns {tips: [{key, text, why}], generated_by} or None (use the template)."""
    if not live():
        return None
    lines = list(fact_lines or [])
    owner = _owner_name(conn, owner_id).split()[0]
    facts = {"facts": [f"{i + 1}. {t}" for i, t in enumerate(lines)] or ["(she shares nothing that changed this week)"]}

    def make():
        system = prompts.CARE_TIPS.format(recipient="the person", relationship=relationship or "someone close to her", owner=owner)
        out = _json_reply(system, facts)
        raw = [t for t in (out or {}).get("tips", []) if isinstance(t, dict) and isinstance(t.get("text"), str) and t["text"].strip()]
        if not 2 <= len(raw) <= 3:
            return None
        if _check(" ".join(t["text"] for t in raw), json.dumps(facts)):
            return None
        tips = []
        for i, t in enumerate(raw):
            n = t.get("fact")
            why = lines[n - 1] if isinstance(n, int) and 1 <= n <= len(lines) else None
            tips.append(dict(key=f"ai{i}", text=t["text"].strip(), why=why))
        return dict(tips=tips, generated_by=AGENT_LABEL)
    return _cached(["care_tips", owner_id, relationship, sorted(allowed), facts], make)


def render_care_note_prompt(owner: str, recipient: str, relationship: str | None, items: list[dict], goal: str, tone: str,
                            variant: int = 0) -> tuple[str, str]:
    """(system, user) messages: EXACTLY what is sent to the LLM for a Care Note. Only the ticked items appear."""
    hint = "" if not variant else f"This is alternative draft number {variant + 1}: use different wording and structure from a typical first draft."
    system = prompts.CARE_NOTE.format(owner=owner, owner_first=owner.split()[0], recipient=recipient,
                                      relationship=relationship or "someone close to her", goal=goal, tone=tone, variant_hint=hint)
    user = "SHARED ITEMS:\n" + "\n".join(f"- {i['label']}: {i['fact']}" for i in items) if items else "SHARED ITEMS: (none)"
    return system, user


def care_note(conn, owner_id: str, recipient_name: str, relationship: str | None, items: list[dict], goal: str, tone: str,
              variant: int = 0) -> dict | None:
    """Draft a Care Note from the ticked items only. Returns {text, prompt} or None (use the template)."""
    if not live():
        return None
    owner = _owner_name(conn, owner_id)
    system, user = render_care_note_prompt(owner, recipient_name, relationship, items, goal, tone, variant)
    text = llm.complete(system, user, temperature=0.7 if variant else config.TEMPERATURE).strip()
    if not text or _check(text, user):
        return None
    return dict(text=text, prompt=system + "\n\n" + user, generated_by=AGENT_LABEL)


def visit_prep(conn, uid: str, days: int = 30) -> dict | None:
    """{summary, questions} for doctor-visit prep, from the computed visit-prep facts."""
    if not live():
        return None
    scope = tools.Scope.owner_chat(conn, uid)
    facts = tools.draft_visit_prep(scope, days)

    def make():
        out = _json_reply(prompts.VISIT_PREP, facts)
        if not out or not out.get("summary") or not isinstance(out.get("questions"), list):
            return None
        qs = [q for q in out["questions"] if isinstance(q, str) and q.strip()][:6]
        if grounding_issues(out["summary"] + " " + " ".join(qs), json.dumps(facts, default=str)):
            return None
        return dict(summary=out["summary"], questions=qs, generated_by=AGENT_LABEL)
    return _cached(["visit", uid, days, facts], make)
