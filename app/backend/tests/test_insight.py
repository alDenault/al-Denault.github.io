"""Home insight: the headline names what she logged and when, for Diane and every persona, and the agent's version
is only shown when it is specific and grounded. The model is faked, so these run without an API key."""
import json
import re

import pytest

from menoease_api import analytics as A
from menoease_api import db, writer

GENERIC = re.compile(r"notice|clarity|pattern|one day at a time|your body", re.I)


def personas():
    return [None] + [p["id"] for p in db.personas()[1:]]


@pytest.mark.parametrize("persona", personas())
def test_template_headline_is_a_specific_finding(persona, monkeypatch):
    monkeypatch.setattr(writer, "_agent", lambda *a, **k: None)
    conn = db.connect(db.create(persona=persona))
    rs, pats = A.recent_summary(conn, "u_diane"), A.insight_patterns(conn, "u_diane")
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["title"] and ins["evidence"] and ins["passed_safety"], ins
    if persona == "new_user":
        assert "first insight" in ins["title"]
        return
    assert not GENERIC.search(ins["title"]), ins["title"]
    assert not writer.CAUSAL.search(ins["title"]), ins["title"]
    assert writer._specific(ins["title"], rs, pats), ins["title"]
    if pats:                                            # a finding leads when there is one
        assert ins["title"] == writer._pattern_text(pats[0])[0]
    assert "not proof" in ins["text"]


def test_patterns_are_computed_from_the_logs():
    conn = db.connect(db.create())
    pats = A.insight_patterns(conn, "u_diane")
    assert pats and pats == sorted(pats, key=lambda p: -p["score"])
    syms = [p["symptom"] for p in pats if p["symptom"]]
    assert len(syms) == len(set(syms))                  # one finding per symptom
    start, end = A.d(A.recent_summary(conn, "u_diane")["window"][1]) - __import__("datetime").timedelta(days=29), \
        A.d(A.recent_summary(conn, "u_diane")["window"][1])
    logged = [e for e in A.entries(conn, "u_diane", start, end) if e["symptoms"]]
    for p in pats:
        if p["kind"] == "trigger_link":
            tagged = [e for e in logged if p["trigger"] in e["triggers"]]
            assert p["trigger_days"] == len(tagged)
            assert p["with_trigger"] == sum(any(s["short"] == p["symptom"] for s in e["symptoms"]) for e in tagged)
        if p["kind"] == "sleep_link":
            assert p["difference"] >= 30 and p["avg_without"] - p["avg_with"] == p["difference"] or \
                abs(p["avg_without"] - p["avg_with"] - p["difference"]) <= 1


def test_recent_summary_matches_the_journal():
    conn = db.connect(db.create())
    rs = A.recent_summary(conn, "u_diane")
    for row in rs["day_rows"]:
        e = A.entry(conn, "u_diane", row["date"])
        assert row["logged"] == bool(e and e["symptoms"])
        if row["logged"]:
            assert [s["name"] for s in row["symptoms"]] == [s["short"] for s in e["symptoms"]]
    for s in rs["symptoms"]:
        assert s["recent_days"] == sum(1 for r in rs["day_rows"] if any(x["name"] == s["name"] for x in r["symptoms"]))


def _fake_model(monkeypatch, reply):
    from agent import agent as AG
    from agent import config, llm
    monkeypatch.setattr(config, "live", lambda: True)
    monkeypatch.setattr(llm, "complete", lambda *a, **k: json.dumps(reply))
    monkeypatch.setattr(writer.safety, "gate", lambda text, user=None: dict(text=text, passed=True, issues=[]))
    AG._CACHE.clear()
    return AG


def test_agent_headline_is_used_when_specific(monkeypatch):
    conn = db.connect(db.create())
    rs = A.recent_summary(conn, "u_diane")
    top = rs["symptoms"][0]["name"]
    _fake_model(monkeypatch, dict(title=f"{top} {rs['days_logged']} days running", evidence=f"Yesterday: {top.lower()}",
                                  text=f"You logged {top.lower()} on {rs['symptoms'][0]['recent_days']} days. This is a pattern, not proof of cause."))
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["generated_by"].startswith("MenoEase agent") and ins["title"].startswith(top)


def test_generic_agent_headline_is_replaced(monkeypatch):
    conn = db.connect(db.create())
    template_title = writer._insight_from_patterns(conn, "u_diane", A.recent_summary(conn, "u_diane"),
                                                   A.insight_patterns(conn, "u_diane"))[0]
    _fake_model(monkeypatch, dict(title="Notice your patterns today", evidence="Keep logging",
                                  text="Keep an eye on how you feel. This is a pattern, not proof of cause."))
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["title"] == template_title


def test_agent_insight_with_invented_number_falls_back(monkeypatch):
    conn = db.connect(db.create())
    _fake_model(monkeypatch, dict(title="Hot flashes 97 days running", evidence="x", text="You logged hot flashes on 97 days."))
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["generated_by"] == writer.MOCK_LABEL


def test_causal_agent_headline_is_replaced(monkeypatch):
    conn = db.connect(db.create())
    _fake_model(monkeypatch, dict(title="Night sweats are costing you sleep", evidence="Night sweats",
                                  text="You logged night sweats. This is a pattern, not proof of cause."))
    ins = writer.daily_insight(conn, "u_diane")
    assert "costing" not in ins["title"] and "less sleep" in ins["title"]


# ---------------------------------------------------------------- Try this today

from agent import evidence  # noqa: E402

MED = {"Medication"}          # CBT and mindfulness are typed "Treatment", lubricants "Supplement": not medicines


@pytest.mark.parametrize("persona", personas())
def test_tips_are_sourced_self_care(persona):
    conn = db.connect(db.create(persona=persona))
    tips = writer.daily_tips(conn, "u_diane")
    assert 2 <= len(tips) <= 3 and len({t["key"] for t in tips}) == len(tips)
    facts = {f["id"]: f for f in evidence.load_graph()}
    for t in tips:
        assert "clinician" not in t["detail"], t                 # not replaced by the safety fallback
        for tag in re.findall(r"\[(KG\d+)\]", t["detail"]):
            f = facts[tag]
            assert f["layer"] == "guidance" and f["head_type"] not in MED and f["source_url"], (tag, f)
        if t["key"] not in ("visit", "tracker", "caffeine"):   # caffeine without a sleep claim needs no source
            assert t["sources"], t


def test_tips_fit_the_persona():
    keys = lambda p: [t["key"] for t in writer.daily_tips(db.connect(db.create(persona=p)), "u_diane")]
    assert "cool_room" in keys(None)                              # Diane: less sleep on night-sweat days
    assert keys("new_user")[0] == "first_log"
    assert "tracker" in keys("sparse_wearer")
    assert "talk" in keys("mood_heavy")


def test_new_user_tips_follow_her_focus_symptoms():
    conn = db.connect(db.create(persona="new_user"))
    ids = [r[0] for r in conn.execute("SELECT id FROM symptoms WHERE name IN ('Night sweats', 'Vaginal dryness') ORDER BY name DESC")]
    conn.execute("UPDATE profiles SET focus_symptoms=? WHERE user_id='u_diane'", (json.dumps(ids),))
    assert [t["key"] for t in writer.daily_tips(conn, "u_diane")][:3] == ["first_log", "vaginal", "cool_room"] or \
        {"vaginal", "cool_room"} <= {t["key"] for t in writer.daily_tips(conn, "u_diane")}


def test_agent_insight_that_mixes_up_tags_is_rejected(monkeypatch):
    """The real case: Diane's findings are irritability on stress days and fatigue on exercise days; an agent headline
    'Fatigue on days tagged with stress' pairs them wrongly and must not be shown."""
    conn = db.connect(db.create())
    pats = A.insight_patterns(conn, "u_diane")
    assert {("Irritability", "Stress"), ("Fatigue", "Exercise")} <= {(p["symptom"], p.get("trigger")) for p in pats}
    _fake_model(monkeypatch, dict(pattern=1, title="Fatigue on days tagged with stress", evidence="Fatigue and stress",
                                  text="You often logged fatigue on stressful days. This is a pattern, not proof of cause."))
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["generated_by"] == writer.MOCK_LABEL and "stress" not in ins["title"].lower()


def test_correct_tag_link_is_kept(monkeypatch):
    conn = db.connect(db.create())
    _fake_model(monkeypatch, dict(pattern=1, title="Irritability on most days you tagged stress",
                                  evidence="Irritability on most stress days",
                                  text="Irritability came up on most days you tagged stress. This is a pattern, not proof of cause."))
    assert writer.daily_insight(conn, "u_diane")["title"] == "Irritability on most days you tagged stress"


@pytest.mark.parametrize("persona", personas())
def test_template_insight_never_mixes_up_tags(persona, monkeypatch):
    monkeypatch.setattr(writer, "_agent", lambda *a, **k: None)
    conn = db.connect(db.create(persona=persona))
    ins = writer.daily_insight(conn, "u_diane")
    assert not writer._mismatched_links(f"{ins['title']}\n{ins['evidence']}\n{ins['text']}", A.insight_patterns(conn, "u_diane"))


# ---------------------------------------------------------------- What you can do for her today (loved ones)

from menoease_api import permissions as P  # noqa: E402


def _recipient(conn, uid):
    return P.allowed_categories(conn, "u_diane", uid), conn.execute("SELECT relationship FROM users WHERE id=?", (uid,)).fetchone()[0]


@pytest.mark.parametrize("persona", personas())
@pytest.mark.parametrize("uid", ["u_mark", "u_sofia"])
def test_care_tips_are_two_or_three_with_readable_evidence(persona, uid):
    conn = db.connect(db.create(persona=persona))
    if not conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
        pytest.skip(f"{persona} has not shared with anyone yet")
    tips = writer.care_tips(conn, "u_diane", *_recipient(conn, uid))["tips"]
    assert 2 <= len(tips) <= 3
    for t in tips:
        assert t["why"] is None or ((t["why"][0].isupper() or t["why"][0].isdigit()) and t["why"].endswith(".") and "_" not in t["why"]
                                    and ":" not in t["why"] and "null" not in t["why"].lower()), t


def test_agent_care_tips_show_the_apps_own_sentences(monkeypatch):
    """The real case from Sofia's page: the model wrote raw field names ('mood_days: okay, difficult') and 'null'."""
    conn = db.connect(db.create())
    allowed, rel = _recipient(conn, "u_sofia")
    lines = writer.care_facts(conn, "u_diane", allowed)
    _fake_model(monkeypatch, dict(tips=[
        dict(text="Send a thoughtful text to check in on how she's feeling today.", fact=1, why="mood_days: okay, difficult"),
        dict(text="Share a calming playlist she can listen to on tough days.", fact=None, why="null"),
        dict(text="Suggest a walk together on a video call.", fact=7)]))
    out = writer.care_tips(conn, "u_diane", allowed, rel)
    assert out["generated_by"].startswith("MenoEase agent")
    assert [t["why"] for t in out["tips"]] == [lines[0], None, None]
    assert lines[0].startswith("Diane marked") and "difficult" in lines[0]


def test_too_many_agent_care_tips_fall_back_to_the_template(monkeypatch):
    conn = db.connect(db.create())
    allowed, rel = _recipient(conn, "u_mark")
    _fake_model(monkeypatch, dict(tips=[dict(text=f"Do kind thing number {w}.", fact=None) for w in "abcde"]))
    out = writer.care_tips(conn, "u_diane", allowed, rel)
    assert out["generated_by"] == writer.MOCK_LABEL and len(out["tips"]) == 3


def test_care_facts_only_use_shared_categories():
    conn = db.connect(db.create())
    lines = writer.care_facts(conn, "u_diane", {"mood"})
    assert lines and all("tracker" not in l and "logged" not in l for l in lines)


# ---------------------------------------------------------------- Try this today: AI-written, template fallback

def _ai_tips(monkeypatch, tips):
    return _fake_model(monkeypatch, dict(tips=tips))


def test_ai_tips_are_used_when_cited_and_grounded(monkeypatch):
    conn = db.connect(db.create())
    _ai_tips(monkeypatch, [
        dict(title="Keep your bedroom cool tonight", detail="You logged night sweats on 11 days. Keeping your bedroom cool at night can help [KG218]."),
        dict(title="Take a short walk after work", detail="You logged fatigue lately. Regular exercise can help you sleep better and lift your mood [KG380].")])
    tips = writer.daily_tips(conn, "u_diane")
    assert [t["title"] for t in tips] == ["Keep your bedroom cool tonight", "Take a short walk after work"]
    assert all(t["generated_by"].startswith("MenoEase agent") for t in tips)
    assert [s["id"] for s in tips[0]["sources"]] == ["KG218"]


def test_ai_can_pick_a_template_tip_and_keep_its_button(monkeypatch):
    conn = db.connect(db.create())
    keys = [c[1] for c in writer._tip_candidates(conn, "u_diane")]
    assert "visit" in keys
    _ai_tips(monkeypatch, [dict(template="visit")])
    tips = writer.daily_tips(conn, "u_diane")
    assert tips[0]["key"] == "visit" and tips[0]["action"]["to"] == "/share/visit"


@pytest.mark.parametrize("bad", [
    dict(title="Try a cooling pillow", detail="Night sweats can be eased by cooling [KG999]."),                    # tag not allowed
    dict(title="Keep your bedroom cool", detail="You logged night sweats on 97 days [KG218]."),                    # invented number
    dict(title="Take magnesium at night", detail="You should take 400 mg of magnesium for sleep [KG380]."),        # medication advice
    dict(title="Keep your bedroom cool", detail="Keeping your bedroom cool at night can help with night sweats."), # no citation
])
def test_bad_ai_tips_fall_back_to_the_template(monkeypatch, bad):
    conn = db.connect(db.create())
    _ai_tips(monkeypatch, [bad])
    tips = writer.daily_tips(conn, "u_diane")
    assert tips and all(t["generated_by"] == writer.MOCK_LABEL for t in tips)


def test_at_most_three_ai_tips(monkeypatch):
    conn = db.connect(db.create())
    _ai_tips(monkeypatch, [dict(title=f"Try idea {w}", detail="Regular exercise can help you sleep better [KG380].") for w in "abcde"])
    assert len(writer.daily_tips(conn, "u_diane")) <= 3


def test_new_user_and_little_data_get_template_tips(monkeypatch):
    called = []
    monkeypatch.setattr(writer, "_agent", lambda name, *a, **k: called.append(name))
    conn = db.connect(db.create(persona="new_user"))
    tips = writer.daily_tips(conn, "u_diane")
    assert tips[0]["key"] == "first_log" and "daily_tips" not in called
    from menoease_api.seed import today
    conn2 = db.connect(db.create())                              # Diane with only her last 2 days in the window
    conn2.execute("DELETE FROM journal_entries WHERE entry_date >= date(?, '-14 day') AND entry_date < date(?, '-2 day')",
                  (str(today()), str(today())))
    conn2.commit()
    writer.daily_tips(conn2, "u_diane")
    assert "daily_tips" not in called


def test_every_allowed_tip_fact_is_self_care_from_a_public_page():
    facts = {f["id"]: f for f in evidence.load_graph()}
    for k in writer.TIP_EVIDENCE:
        f = facts[k]
        assert f["layer"] == "guidance" and f["head_type"] != "Medication" and f["source_url"], k
