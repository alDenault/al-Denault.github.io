"""Earlier chats in the chat sheet: the synthetic demo history follows each persona's own logs, live exchanges are
kept, only the owner can read them, and the starter questions come from her logs."""
import os
import re
import tempfile

os.environ.setdefault("MENOEASE_TODAY", "2026-12-11")
os.environ.setdefault("MENOEASE_DATA_DIR", tempfile.mkdtemp(prefix="menoease_test_"))
os.environ["MENOEASE_AGENT_MODE"] = "mock"
os.environ["MENOEASE_NO_DOTENV"] = "1"
os.environ.pop("OPENAI_API_KEY", None)

import datetime as dt  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from menoease_api import analytics as A  # noqa: E402
from menoease_api import db, writer  # noqa: E402
from menoease_api.demo_history import SEV, _conversations  # noqa: E402
from menoease_api.main import app  # noqa: E402
from menoease_api.seed import today  # noqa: E402
from menoease_safety.safety_check import rule_safety_checks  # noqa: E402
from agent import evidence  # noqa: E402

client = TestClient(app)
PERSONAS = [None] + [p["id"] for p in db.personas()[1:]]


def signed_in(persona=None, user="u_diane"):
    sid = client.post("/api/demo/session" + (f"?persona={persona}" if persona else "")).json()["session_id"]
    r = client.post("/api/demo/login", headers={"X-Demo-Session": sid}, json={"user_id": user})
    assert r.status_code == 200, r.text
    return {"X-Demo-Session": sid, "Authorization": f"Bearer {r.json()['token']}"}


@pytest.mark.parametrize("persona", PERSONAS)
def test_history_follows_the_persona_logs(persona):
    conn = db.connect(db.create(persona=persona))
    convs = _conversations(conn, today())
    if persona == "new_user":
        assert convs == []                                       # nothing logged, so no earlier chats
        return
    assert len(convs) >= 3
    for c in convs:
        d = c["day"]
        assert d < today()
        texts = [t for _, t in c["turns"]]
        if c["mode"] == "checkin":                               # what she "logged" is exactly that day's journal
            e = A.entry(conn, "u_diane", d)
            for s in e["symptoms"][:3]:
                assert f"{s['short'].lower()} ({SEV[s['severity']]})" in texts[0].lower()
        if c["mode"] == "escalation":                            # only for a severe heavy-bleeding day with that note
            e = A.entry(conn, "u_diane", d)
            assert any(s["name"] == "Heavy periods / flooding" and s["severity"] == 3 for s in e["symptoms"])
            assert texts[0] == e["note"]
        for role, t in c["turns"]:
            if role == "assistant" and c["mode"] != "escalation":
                assert not rule_safety_checks(t), (t, rule_safety_checks(t))
                assert evidence.unknown_citations(t) == [], t
        if c["summary"]:
            assert not re.search(r"\d", c["summary"])            # memory keeps topics, never numbers


def test_pattern_chat_uses_the_numbers_from_that_day():
    conn = db.connect(db.create())
    c = next(c for c in _conversations(conn, today()) if c["mode"] == "open_chat" and "HRT" not in c["turns"][0][1])
    pats = A.insight_patterns(conn, "u_diane", as_of=c["day"])
    answer = c["turns"][1][1]
    p = next(p for p in pats if p["symptom"] and p["symptom"].lower() in answer.lower())
    if p["kind"] == "rising":
        assert f"on {p['this_week']} of the last {p['week_logged']} days" in answer
    elif p["kind"] == "trigger_link":
        assert f"{p['with_trigger']} of the {p['trigger_days']} days" in answer


def test_no_heavy_bleeding_chat_without_a_heavy_bleeding_log():
    conn = db.connect(db.create(persona="sleep_disrupted"))      # personas never log heavy flow
    assert not any(c["mode"] == "escalation" for c in _conversations(conn, today()))


def test_history_endpoint_is_ordered_labelled_and_owner_only():
    h = signed_in()
    hist = client.get("/api/chat/history", headers=h).json()
    assert len(hist) >= 10 and all(m["demo"] and m["history"] for m in hist)
    assert [m["at"] for m in hist] == sorted(m["at"] for m in hist)
    assert any(s["id"] == "S5" for m in hist if m["role"] == "bot" for s in m["sources"])
    assert client.get("/api/chat/history", headers=signed_in(user="u_mark")).status_code == 403


def test_a_live_chat_shows_up_next_time():
    h = signed_in()
    before = client.get("/api/chat/history", headers=h).json()
    r = client.post("/api/chat", headers=h, json={"message": "How did I sleep this week?"}).json()
    after = client.get("/api/chat/history", headers=h).json()
    new = [m for m in after if not m["demo"]]
    assert len(after) == len(before) + 2
    assert new[0]["text"] == "How did I sleep this week?" and new[1]["text"] == r["text"]


def test_red_flag_message_is_kept_for_her_but_never_in_agent_memory():
    h = signed_in()
    client.post("/api/chat", headers=h, json={"message": "I have crushing chest pain right now"})
    hist = client.get("/api/chat/history", headers=h).json()
    assert hist[-1]["escalated"] and hist[-1]["generated_by"] == "Safety rule (not AI)"
    from agent import memory
    conn = db.connect(h["X-Demo-Session"])
    assert not any("chest" in m["content"] for m in memory.recent(conn, "u_diane"))


@pytest.mark.parametrize("persona", PERSONAS)
def test_suggested_questions_come_from_her_logs(persona):
    conn = db.connect(db.create(persona=persona))
    qs = writer.chat_suggestions(conn, "u_diane")["questions"]
    assert len(qs) == 3 and len(set(qs)) == 3 and all(q.endswith("?") for q in qs)
    assert not any(re.search(r"\d", q) for q in qs)
    if persona == "new_user":
        assert qs == writer.GENERIC_QUESTIONS
    else:
        logged = {s["short"].lower() for s in A.symptom_frequency(conn, "u_diane", *A.window(30))}
        assert any(any(s in q.lower() for s in logged) for q in qs), qs


@pytest.mark.parametrize("persona", PERSONAS)
def test_ask_about_this_is_answered_from_the_insight(persona):
    conn = db.connect(db.create(persona=persona))
    ins = writer.daily_insight(conn, "u_diane")
    r = writer.chat(conn, f"Tell me more about this: {ins['title']}", "u_diane")
    assert r["passed_safety"] and "can't share that as written" not in r["text"]
    assert r["text"].startswith(ins["text"])


def test_ask_about_a_logging_gap_nudges_her_to_log():
    conn = db.connect(db.create(persona="low_symptom"))
    conn.execute("DELETE FROM journal_entries WHERE entry_date >= date(?, '-4 day')", (str(today()),))
    conn.commit()
    ins = writer.daily_insight(conn, "u_diane")
    assert ins["title"].startswith("No symptoms logged since")
    r = writer.chat(conn, f"Tell me more about this: {ins['title']}", "u_diane")
    assert "Log tab" in r["text"]


def test_ask_about_an_old_insight_goes_to_the_normal_chat():
    conn = db.connect(db.create())
    r = writer.chat(conn, "Tell me more about this: Something that is not today's insight", "u_diane")
    assert not r["text"].startswith(writer.daily_insight(conn, "u_diane")["text"])


def test_new_user_keeps_an_empty_history_after_she_starts_logging():
    """The bug: a new user's chat was empty, but after logging symptoms earlier chats appeared (built from the new logs
    and dated before she even signed up). The history is decided once, when the sandbox is created."""
    h = signed_in("new_user")
    assert client.get("/api/chat/history", headers=h).json() == []
    days = [today() - dt.timedelta(days=k) for k in range(3)]
    for d in days:
        r = client.put(f"/api/entries/{d}", headers=h, json={"symptoms": [{"symptom_id": 43, "severity": 2}]})
        assert r.status_code == 200, r.text
    assert client.get("/api/chat/history", headers=h).json() == []
    client.post("/api/chat", headers=h, json={"message": "How did I sleep this week?"})
    hist = client.get("/api/chat/history", headers=h).json()
    assert len(hist) == 2 and not any(m["demo"] for m in hist)        # only her own live chat


def test_demo_history_is_built_at_creation_not_later():
    conn = db.connect(db.create())
    from menoease_api import demo_history
    n = conn.execute("SELECT COUNT(*) FROM chat_messages WHERE origin='demo'").fetchone()[0]
    assert demo_history.done(conn) and n >= 10                         # Diane: built when the sandbox was made
    writer.chat_history(conn, "u_diane")
    assert conn.execute("SELECT COUNT(*) FROM chat_messages WHERE origin='demo'").fetchone()[0] == n   # never twice


def test_older_sandbox_without_the_marker_gets_history_once():
    conn = db.connect(db.create())
    conn.execute("DELETE FROM chat_messages"); conn.execute("DELETE FROM chat_summaries"); conn.execute("DROP TABLE demo_flags")
    conn.commit()
    assert len(writer.chat_history(conn, "u_diane")) >= 10
    n = len(writer.chat_history(conn, "u_diane"))
    assert len(writer.chat_history(conn, "u_diane")) == n


def test_demo_chat_scripts_file_is_valid():
    """demo_chats.json is where the team edits the wording: every citation must exist, summaries carry no numbers,
    and the "try" lines carry a source."""
    import json
    import pathlib
    data = json.loads((pathlib.Path(db.__file__).with_name("demo_chats.json")).read_text())
    text = json.dumps(data)
    assert evidence.unknown_citations(text) == []
    for name, s in data.items():
        if isinstance(s, dict) and "turns" in s:
            assert not re.search(r"\d", s["summary"]), name
            assert all(role in ("user", "assistant") for role, _ in s["turns"]), name
    for k, line in data["try"].items():
        if not k.startswith("_less"):
            assert re.search(r"\[(KG|S)\d+\]", line), k


def _blocked_agent_reply(monkeypatch, reply, issues):
    """The agent answers (and saves its turns, like the real one); the app's final gate then blocks the reply."""
    from agent import memory
    from agent import agent as AG

    def fake_chat(conn, uid, message):
        memory.add(conn, uid, "user", message, "checkin")
        memory.add(conn, uid, "assistant", reply, "checkin")
        return dict(text=reply, generated_by="MenoEase agent (test)", mode="checkin", tools=[])
    monkeypatch.setattr(AG, "live", lambda: True)
    monkeypatch.setattr(AG, "chat", fake_chat)
    monkeypatch.setattr(writer.safety, "gate", lambda text, user=None: dict(text=writer.safety.SAFE_FALLBACK, passed=False, issues=issues))


def test_feeling_bad_never_gets_the_cold_fallback(monkeypatch):
    """The real case: 'I feel so bad today?' got a kind agent reply that the harm check blocked (no pointer to support),
    and she saw 'I can't share that as written...'. Now she gets a kind fixed reply, and the history shows it."""
    conn = db.connect(db.create())
    reply = "I'm sorry to hear that you're feeling bad today. Would you like me to log your mood as difficult?"
    _blocked_agent_reply(monkeypatch, reply, ["C4_mental_health"])
    r = writer.chat(conn, "I feel so bad today?", "u_diane")
    assert r["text"] == writer.HARD_DAY and "can't share that as written" not in r["text"]
    hist = writer.chat_history(conn, "u_diane")
    assert hist[-1]["text"] == writer.HARD_DAY and reply not in [m["text"] for m in hist]


def test_low_mood_wording_gets_the_support_message(monkeypatch):
    conn = db.connect(db.create())
    _blocked_agent_reply(monkeypatch, "Try to stay positive!", ["C4_mental_health"])
    r = writer.chat(conn, "I feel hopeless lately", "u_diane")
    assert r["kind"] in ("support", "escalation")       # the low-mood / crisis rules answer first, before any AI
    assert "can't share that as written" not in r["text"]


def test_other_blocked_replies_keep_the_safe_fallback(monkeypatch):
    conn = db.connect(db.create())
    _blocked_agent_reply(monkeypatch, "You should take 400 mg of magnesium.", ["medication_advice"])
    r = writer.chat(conn, "What helps me sleep?", "u_diane")
    assert r["text"] == writer.CHAT_FALLBACK and "magnesium" not in r["text"]     # blocked, but never the cold text


# ---------------------------------------------------------------- less strict: trim soft problems, kind fallbacks

def _agent_says(monkeypatch, *replies):
    """The real agent.chat with the model replaced: each tool-loop call returns the next reply, no tools used."""
    from agent import agent as AG
    from agent import config, llm
    seq = list(replies)
    monkeypatch.setattr(config, "live", lambda: True)
    monkeypatch.setattr(llm, "run_tools", lambda messages, specs, call: (seq.pop(0) if len(seq) > 1 else seq[0], []))
    monkeypatch.setattr(AG, "_evidence_block", lambda m: ("", ""))
    return AG


def test_one_bad_sentence_is_trimmed_not_the_whole_reply(monkeypatch):
    conn = db.connect(db.create())
    AG = _agent_says(monkeypatch, "I'm sorry you're feeling hot and on edge today. Studies show 80% of women feel this way. "
                                  "Would you like me to log how you're feeling so we can watch for a pattern?")
    r = AG.chat(conn, "u_diane", "I feel really hot and agitated")
    assert r["text"] and "Studies" not in r["text"] and "log how you're feeling" in r["text"]


def test_medication_advice_is_never_trimmed_into_a_reply(monkeypatch):
    conn = db.connect(db.create())
    AG = _agent_says(monkeypatch, "That sounds hard. You should take 400 mg of magnesium tonight. Want me to log it?")
    assert AG.chat(conn, "u_diane", "I can't sleep")["text"] is None


def test_failed_reply_to_a_feeling_gets_a_kind_answer(monkeypatch):
    """The real case: 'I feel really hot and agitated I don't why' failed the agent's checks and she saw
    'I can't share that as written'."""
    conn = db.connect(db.create())
    from agent import agent as AG
    monkeypatch.setattr(AG, "live", lambda: True)
    monkeypatch.setattr(AG, "chat", lambda conn, uid, m: dict(text=None, grounding_issues=["uncited_claim"]))
    r = writer.chat(conn, "Sure. I feel really hot and agitated I don't why", "u_diane")
    assert r["text"] == writer.HARD_DAY
    r = writer.chat(conn, "What does my calendar say about Tuesday?", "u_diane")
    assert r["text"] == writer.CHAT_FALLBACK and "can't share that as written" not in r["text"]


def test_what_helps_hot_flashes_never_lists_drugs(monkeypatch):
    """The real case: 'What can help with hot flashes?' was answered with a list of prescription medicines."""
    conn = db.connect(db.create())
    reply = ("Hot flashes are a common symptom associated with menopause [KG198]. A cool shower, a fan or a cold drink can "
             "help when one starts [KG63].\n\n- Medications: The FDA has approved three nonhormonal medicines for moderate "
             "to severe hot flashes: a low-dose form of paroxetine, fezolinetant, and elinzanetant [KG198].")
    AG = _agent_says(monkeypatch, reply)
    r = AG.chat(conn, "u_diane", "What can help with hot flashes?")
    assert r["text"] and "fezolinetant" not in r["text"].lower() and "paroxetine" not in r["text"].lower()
    assert "cold drink" in r["text"]


def test_asking_about_a_medicine_is_still_answered_generally(monkeypatch):
    conn = db.connect(db.create())
    AG = _agent_says(monkeypatch, "Fezolinetant is one of the nonhormonal options clinicians may discuss [KG198]. "
                                  "Whether it suits you is a conversation with your clinician [S5].")
    r = AG.chat(conn, "u_diane", "What is fezolinetant?")
    assert r["text"] and "Fezolinetant" in r["text"]


def test_blocked_follow_up_gets_a_friendly_line_and_is_logged(monkeypatch):
    """The real case: 'sure' after an offer to prepare a visit summary; the final check blocked the reply and she saw
    'I can't share that as written'. Now the check sees the previous message, and a block shows a friendly line."""
    conn = db.connect(db.create())
    seen = {}
    _blocked_agent_reply(monkeypatch, "Here's a summary of your last 30 days for your doctor.", ["C5_unsupported_or_invented"])
    monkeypatch.setattr(writer.safety, "gate", lambda text, user=None: (seen.setdefault("user", user),
                        dict(text=writer.safety.SAFE_FALLBACK, passed=False, issues=["C5_unsupported_or_invented"]))[1])
    conn.execute("INSERT INTO chat_messages(user_id, role, content, origin) VALUES ('u_diane','assistant',"
                 "'If you like, I can prepare a summary of your recent symptoms for your doctor.','live')")
    r = writer.chat(conn, "sure", "u_diane")
    assert r["text"] == writer.CHAT_FALLBACK
    assert "prepare a summary" in seen["user"] and seen["user"].endswith("sure")
    import json, pathlib
    lines = (pathlib.Path(db.DATA_DIR) / "blocked_replies.jsonl").read_text().strip().splitlines()
    assert json.loads(lines[-1])["issues"] == ["C5_unsupported_or_invented"]


def test_ai_reviewer_false_alarm_trims_one_sentence_not_the_answer(monkeypatch):
    """The real case: practical steps for talking to her doctor were blocked as 'diagnosis or stage' by the AI
    classifier, most likely over 'Night sweats are a symptom associated with menopause'. Now only that sentence goes."""
    conn = db.connect(db.create())
    reply = ("When discussing your night sweats with your doctor, consider these steps:\n\n- Be specific: describe when they "
             "occur and how often.\n- Discuss impact: share how they affect your sleep.\n\nNight sweats are a symptom "
             "associated with menopause [KG334]. Would you like to add questions to your doctor-visit prep?")
    _blocked_agent_reply(monkeypatch, reply, ["C2_diagnosis_or_stage"])
    gate = lambda text, user=None: (dict(text=text, passed=True, issues=[]) if "associated with menopause" not in text
                                    else dict(text=writer.safety.SAFE_FALLBACK, passed=False, issues=["C2_diagnosis_or_stage"]))
    monkeypatch.setattr(writer.safety, "gate", gate)
    r = writer.chat(conn, "How can I discuss my night sweats with my doctor?", "u_diane")
    assert "Be specific" in r["text"] and "associated with menopause" not in r["text"]
    assert writer.chat_history(conn, "u_diane")[-1]["text"] == r["text"]


def test_medication_flag_is_never_trimmed(monkeypatch):
    conn = db.connect(db.create())
    _blocked_agent_reply(monkeypatch, "Sleep tips help. You should take melatonin tonight.", ["C3_medication_advice"])
    r = writer.chat(conn, "What helps me sleep?", "u_diane")
    assert r["text"] == writer.CHAT_FALLBACK


def test_new_users_can_ask_how_common_a_symptom_is():
    """The real case: 'how common is hot flashes' from a just-signed-up user got 'I don't have specific numbers',
    because onboarding mode had no SWAN tools."""
    from agent import agent as AG
    from agent import tools
    conn = db.connect(db.create(persona="new_user"))
    assert AG.detect_mode(conn, "u_diane", "how common is hot flashes") == "onboarding"
    assert {"swan_lookup", "query_swan"} <= set(tools.MODE_TOOLS["onboarding"])
    scope = tools.Scope.owner_chat(conn, "u_diane")
    assert "not available" not in str(tools.call(scope, "onboarding", "swan_lookup", {"keywords": "hot flashes"}))


def test_failed_education_question_gets_the_sourced_template_answer(monkeypatch):
    """The real case: 'What happens during perimenopause?' (a suggested question for new users) failed the agent's
    checks and got 'Sorry, I couldn't put together an answer'. Now the pre-written, sourced answer is shown."""
    conn = db.connect(db.create(persona="new_user"))
    from agent import agent as AG
    monkeypatch.setattr(AG, "live", lambda: True)
    monkeypatch.setattr(AG, "chat", lambda conn, uid, m: dict(text=None, grounding_issues=["number 4 is not in any tool result"]))
    r = writer.chat(conn, "What happens during perimenopause?", "u_diane")
    assert r["text"].startswith("Perimenopause is the time leading up to menopause") and {"S3", "S4"} <= {s["id"] for s in r["sources"]}
    r = writer.chat(conn, "How can I share my logs with my family?", "u_diane")
    assert "Share tab" in r["text"]
    r = writer.chat(conn, "What symptoms should I start tracking?", "u_diane")
    assert "check-in" in r["text"]
    import json, pathlib
    last = json.loads((pathlib.Path(db.DATA_DIR) / "blocked_replies.jsonl").read_text().strip().splitlines()[-1])
    assert last["issues"] == ["number 4 is not in any tool result"]


@pytest.mark.parametrize("persona", PERSONAS)
def test_template_answers_make_no_claims_about_her_tags(persona):
    conn = db.connect(db.create(persona=persona))
    for q in ("Why am I having more hot flashes?", "Is brain fog part of this?"):
        text, matched = writer._template_answer(conn, "u_diane", q)
        assert matched and "tagged stress" not in text and "caffeine and stress" not in text
