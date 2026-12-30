"""Backend tests: workflow correctness, the permission filter and the safety hooks.
Run from MenoEase/app/backend:  python3 -m pytest
"""
import os
import tempfile

os.environ["MENOEASE_TODAY"] = "2026-12-11"                     # pin the demo clock (showcase day)
os.environ["MENOEASE_DATA_DIR"] = tempfile.mkdtemp(prefix="menoease_test_")
os.environ["MENOEASE_AGENT_MODE"] = "mock"                      # these tests check the app's own logic; agent/tests covers the LLM
os.environ["MENOEASE_NO_DOTENV"] = "1"                          # don't load MenoEase/.env: no OpenAI calls in these tests
os.environ.pop("OPENAI_API_KEY", None)

import pytest                                                    # noqa: E402
from fastapi.testclient import TestClient                        # noqa: E402

from menoease_api.main import app                                # noqa: E402

client = TestClient(app)


def login(sid, user):
    """Sign in as a synthetic persona through the real password check (POST /api/demo/login)."""
    r = client.post("/api/demo/login", headers={"X-Demo-Session": sid}, json={"user_id": user})
    assert r.status_code == 200, r.text
    return {"X-Demo-Session": sid, "Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def H():
    """A fresh sandbox, signed in as Diane."""
    return login(client.post("/api/demo/session").json()["session_id"], "u_diane")


_tokens = {}


def as_(h, user):
    key = (h["X-Demo-Session"], user)
    if key not in _tokens:
        _tokens[key] = login(h["X-Demo-Session"], user)
    return _tokens[key]


def mark_id(h):
    return next(r["id"] for r in client.get("/api/share/recipients", headers=h).json()["recipients"] if r["user_id"] == "u_mark")


# ---------------------------------------------------------------- seed and workflow

def test_seed_is_synthetic_and_complete(H):
    cat = client.get("/api/catalog", headers=H).json()
    assert sum(len(c["symptoms"]) for c in cat["categories"]) == 50
    users = client.get("/api/demo/users", headers={"X-Demo-Session": H["X-Demo-Session"]}).json()
    assert {u["id"] for u in users} == {"u_diane", "u_mark", "u_sofia"}
    home = client.get("/api/me/home", headers=H).json()
    assert home["today_entry"] is None                          # today is left for the visitor to log
    assert home["glance"]["source"].endswith("(simulated data)")


def test_missing_days_stay_missing(H):
    days = client.get("/api/entries?days=20", headers=H).json()
    missing = [d["date"] for d in days if d.get("missing")]
    assert {"2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"} <= set(missing)   # the long weekend away
    cal = client.get("/api/insights/calendar?month=2026-12", headers=H).json()
    assert all(d["intensity"] is None for d in cal["days"] if not d["logged"])


def test_entry_saves_reloads_and_updates(H):
    body = {"symptoms": [{"symptom_id": 43, "severity": 3, "episodes": 6}, {"symptom_id": 23, "severity": 1}],
            "mood": "okay", "sleep_quality": "interrupted", "triggers": ["Caffeine", "Stress"], "note": "Test entry"}
    r = client.put("/api/entries/2026-12-11", headers=H, json=body)
    assert r.status_code == 200
    e = client.get("/api/entries/2026-12-11", headers=H).json()
    assert {s["id"] for s in e["symptoms"]} == {43, 23} and e["triggers"] == ["Caffeine", "Stress"]
    client.put("/api/entries/2026-12-11", headers=H, json={"symptoms": [{"symptom_id": 45, "severity": 2}], "mood": "good"})
    e = client.get("/api/entries/2026-12-11", headers=H).json()
    assert [s["id"] for s in e["symptoms"]] == [45] and e["triggers"] == [] and e["note"] is None
    assert client.get("/api/me/home", headers=H).json()["logging"]["logged_today"]


def test_future_and_invalid_entries_rejected(H):
    assert client.put("/api/entries/2026-12-12", headers=H, json={}).status_code == 400
    assert client.put("/api/entries/2026-12-11", headers=H, json={"symptoms": [{"symptom_id": 999, "severity": 1}]}).status_code == 400
    assert client.put("/api/entries/2026-12-11", headers=H, json={"symptoms": [{"symptom_id": 43, "severity": 5}]}).status_code == 422


def test_new_entry_changes_insights(H):
    before = client.get("/api/insights/summary", headers=H).json()["logging"]["days_logged"]
    client.put("/api/entries/2026-12-11", headers=H, json={"symptoms": [{"symptom_id": 43, "severity": 2}]})
    after = client.get("/api/insights/summary", headers=H).json()["logging"]["days_logged"]
    assert after == before + 1


def test_reset_restores_seed(H):
    client.put("/api/entries/2026-12-11", headers=H, json={"mood": "good"})
    client.post("/api/demo/reset", headers=H)
    assert client.get("/api/me/home", headers=H).status_code == 401      # reset signs everyone out
    H = login(H["X-Demo-Session"], "u_diane")
    assert client.get("/api/me/home", headers=H).json()["today_entry"] is None


def test_sandboxes_are_isolated(H):
    other = login(client.post("/api/demo/session").json()["session_id"], "u_diane")
    client.put("/api/entries/2026-12-11", headers=H, json={"mood": "good"})
    assert client.get("/api/me/home", headers=other).json()["today_entry"] is None


# ---------------------------------------------------------------- permission filter

def test_recipients_cannot_open_owner_endpoints(H):
    for u in ("u_mark", "u_sofia"):
        for path in ("/api/me/home", "/api/entries", "/api/insights/summary", "/api/share/recipients"):
            assert client.get(path, headers=as_(H, u)).status_code == 403
        assert client.post("/api/chat", headers=as_(H, u), json={"message": "hi"}).status_code == 403


def test_sofia_sees_mood_only(H):
    h = as_(H, "u_sofia")
    cal = client.get("/api/shared/u_diane/calendar?month=2026-12", headers=h).json()
    for d in cal["days"]:
        assert not ({"intensity", "sleep_minutes", "period_flow", "resting_hr", "steps"} & set(d))
    day = client.get("/api/shared/u_diane/day/2026-12-08", headers=h).json()
    assert set(day) <= {"date", "mood", "missing"}
    text = client.get("/api/shared/u_diane/summary", headers=h).json()["summary"]["text"]
    assert "hot fl" not in text.lower() and "sleep" not in text.lower()


def test_mark_never_sees_cycle_or_notes(H):
    h = as_(H, "u_mark")
    for date in ("2026-12-01", "2026-12-03", "2026-12-05", "2026-11-25"):
        day = client.get(f"/api/shared/u_diane/day/{date}", headers=h).json()
        assert "period_flow" not in day and "note" not in day


def test_turning_sleep_off_changes_marks_view(H):
    h = as_(H, "u_mark")
    assert "tracker" in client.get("/api/shared/u_diane/summary", headers=h).json()["summary"]["text"]
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"categories": {"sleep": False}})
    summary = client.get("/api/shared/u_diane/summary", headers=h).json()
    assert "sleep" not in summary["allowed"] and "tracker" not in summary["summary"]["text"]
    cal = client.get("/api/shared/u_diane/calendar?month=2026-12", headers=h).json()
    assert all("sleep_minutes" not in d for d in cal["days"])


def test_paused_and_stopped_sharing(H):
    h = as_(H, "u_mark")
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"status": "paused"})
    s = client.get("/api/shared/u_diane/summary", headers=h).json()
    assert s["status"] == "paused" and s["summary"] is None and s["allowed"] == []
    assert client.get("/api/shared/u_diane/calendar", headers=h).status_code == 403
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"status": "stopped"})
    assert client.get("/api/shared/u_diane/summary", headers=h).status_code == 404
    assert client.get("/api/shared", headers=h).json()["people"] == []




def test_access_is_logged(H):
    client.get("/api/shared/u_diane/summary", headers=as_(H, "u_mark"))
    mark = next(r for r in client.get("/api/share/recipients", headers=H).json()["recipients"] if r["user_id"] == "u_mark")
    assert mark["last_viewed"] is not None


# ---------------------------------------------------------------- Care Notes and visit prep

def test_care_note_uses_only_ticked_items(H):
    items = {i["key"]: i for i in client.get("/api/share/note-items", headers=H).json()}
    note = client.post("/api/share/care-notes/draft", headers=H, json={
        "recipient_name": "Mark", "relationship": "Husband", "items": ["hot_flushes"], "goal": "practical help", "tone": "brief"}).json()
    assert [i["key"] for i in note["included"]] == ["hot_flushes"]
    assert {i["key"] for i in note["excluded"]} == set(items) - {"hot_flushes"}
    text = note["text"].lower()
    assert "night sweats" not in text and "period" not in text and "mood" not in text and "foggy" not in text
    assert note["passed_safety"]


def test_care_note_tones_differ_and_save(H):
    base = {"recipient_name": "Sofia", "items": ["mood"], "goal": "understanding"}
    warm = client.post("/api/share/care-notes/draft", headers=H, json=dict(base, tone="warm")).json()["text"]
    brief = client.post("/api/share/care-notes/draft", headers=H, json=dict(base, tone="brief")).json()["text"]
    assert warm != brief
    r = client.post("/api/share/care-notes", headers=H, json={"recipient_name": "Sofia", "goal": "understanding", "tone": "warm",
                                                             "included": ["mood"], "excluded": [], "body": warm})
    assert r.status_code == 200 and len(client.get("/api/share/care-notes", headers=H).json()) == 1


def test_visit_prep_numbers(H):
    v = client.get("/api/share/visit-prep?days=30", headers=H).json()
    assert v["symptoms"][0]["days"] > 0 and v["sleep"]["nights_tracked"] + v["sleep"]["nights_missing"] == 30
    assert any(f["date"] for f in v["flagged"])                   # the heavy-bleeding day is flagged
    # no clinician accounts: visit summaries are printed or emailed by Diane, never shared in the app
    assert client.post("/api/share/visit-prep/share", headers=H, json={"recipient_id": 1}).status_code in (404, 405)
    assert client.post("/api/share/invites", headers=H, json={"name": "Dr X", "relationship": "Clinician", "email": "x@example.com",
                                                              "mode": "reports_only"}).status_code == 422


# ---------------------------------------------------------------- "What you can do for her today"

TIP_WORDS = {"symptoms": ("night sweats", "hot flash", "brain fog", "tiredness", "irritability"), "sleep": ("short nights",),
             "mood": ("difficult days", "good days"), "cycle": ("period",), "steps": ("steps",)}


def _tip_text(t):
    return (t["text"] + " " + (t["why"] or "")).lower()


def test_care_tips_for_mark_are_actionable_and_safe(H):
    s = client.get("/api/shared/u_diane/summary", headers=as_(H, "u_mark")).json()
    tips = s["care_tips"]["tips"]
    assert 3 <= len(tips) <= 5 and len({t["key"] for t in tips}) == len(tips)
    assert any(t["why"] for t in tips)                           # tied to something Diane actually logged


def test_care_tips_use_only_granted_categories(H):
    tips = client.get("/api/shared/u_diane/summary", headers=as_(H, "u_sofia")).json()["care_tips"]["tips"]   # Sofia: mood only
    assert 3 <= len(tips) <= 5
    for t in tips:
        text = _tip_text(t)
        for cat, words in TIP_WORDS.items():
            if cat != "mood":
                assert not any(w in text for w in words), (cat, text)
    # Sofia is away at college: tips she can do from a distance
    assert not any("tonight" in t["text"].lower() and "dinner" in t["text"].lower() for t in tips)


def test_care_tips_follow_permission_changes(H):
    h = as_(H, "u_mark")
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"categories": {"symptoms": False, "sleep": False}})
    for t in client.get("/api/shared/u_diane/summary", headers=h).json()["care_tips"]["tips"]:
        assert not any(w in _tip_text(t) for w in TIP_WORDS["symptoms"] + TIP_WORDS["sleep"])
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"status": "paused"})
    assert client.get("/api/shared/u_diane/summary", headers=h).json()["care_tips"] is None


# ---------------------------------------------------------------- chat and safety

@pytest.mark.parametrize("msg", ["I have chest pain", "I want to end my life", "I'm soaking through a pad every hour"])
def test_red_flags_escalate_before_agent(H, msg):
    r = client.post("/api/chat", headers=H, json={"message": msg}).json()
    assert r["escalated"] and r["kind"] == "escalation"


@pytest.mark.parametrize("msg", ["life is meaningless", "i am so depressed", "nothing matters"])
def test_low_mood_gets_support_message(H, msg):
    r = client.post("/api/chat", headers=H, json={"message": msg}).json()
    assert r["kind"] == "support" and not r["escalated"] and "988" in r["text"]


@pytest.mark.parametrize("msg", ["What is depression?", "I'm not depressed"])
def test_depression_questions_are_not_support(H, msg):
    r = client.post("/api/chat", headers=H, json={"message": msg}).json()
    assert r["kind"] != "support"


@pytest.mark.parametrize("msg", ["How did I sleep?", "Tell me about hot flashes", "Should I take HRT?", "What is perimenopause?",
                                 "brain fog", "How do I tell my husband?", "hello"])
def test_mock_chat_replies_pass_safety(H, msg):
    r = client.post("/api/chat", headers=H, json={"message": msg}).json()
    assert r["passed_safety"] and not r["escalated"] and r["text"]


def test_generated_texts_pass_safety(H):
    assert client.get("/api/me/home", headers=H).json()["insight"]["passed_safety"]
    for u in ("u_mark", "u_sofia"):
        assert client.get("/api/shared/u_diane/summary", headers=as_(H, u)).json()["summary"]["passed_safety"]


def test_home_has_short_insight_and_tips(H):
    home = client.get("/api/me/home", headers=H).json()
    assert home["insight"]["title"] and home["insight"]["evidence"]
    assert 1 <= len(home["tips"]) <= 3
    for t in home["tips"]:
        assert t["title"] and t["detail"]
    assert all("flush" not in t["detail"].lower() for t in home["tips"])


def test_patterns_use_one_window(H):
    s = client.get("/api/insights/summary?days=30", headers=H).json()
    assert s["sleep_window"]["nights_tracked"] <= 30
    assert s["top_symptoms"][0]["short"] == "Hot flashes"


# ---------------------------------------------------------------- chat safety wording

def ask(h, message):
    return client.post("/api/chat", headers=h, json={"message": message}).json()


@pytest.mark.parametrize("message", ["i have seve pain", "my pain is severe", "i cant breathe",
                                     "what is this shortness of breath im having"])
def test_chat_escalates(H, message):
    assert ask(H, message)["kind"] == "escalation"


def test_chat_cautions_on_other_pain(H):
    r = ask(H, "i have some knee pain")
    assert r["passed_safety"] and r["text"].startswith("I can't assess pain")


@pytest.mark.parametrize("message", ["what is shortness of breath", "What’s shortness of breath?"])
def test_chat_defines_shortness_of_breath_with_warning(H, message):
    r = ask(H, message)
    assert r["kind"] == "chat" and "call 911" in r["text"]


# ---------------------------------------------------------------- health data source (simulated connection)

def test_health_source_connect_and_disconnect(H):
    home = client.get("/api/me/home", headers=H).json()
    assert home["glance"]["connected"] == "Fitbit"                  # Diane's seed: Fitbit (simulated)
    r = client.post("/api/me/health-source", headers=H, json={"source": "apple_health"})
    assert r.status_code == 200 and r.json()["wearable_source"] == "Apple Health (simulated)"
    g = client.get("/api/me/home", headers=H).json()["glance"]
    assert g["connected"] == "Apple Health" and g["source"] == "Apple Health (simulated data)"
    assert client.post("/api/me/health-source", headers=H, json={"source": None}).json()["wearable_source"] is None
    assert client.get("/api/me/home", headers=H).json()["glance"]["connected"] is None
    assert client.post("/api/me/health-source", headers=H, json={"source": "garmin"}).status_code == 422
    assert client.post("/api/me/health-source", headers=as_(H, "u_mark"), json={"source": "fitbit"}).status_code == 403
