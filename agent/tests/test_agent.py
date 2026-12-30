"""Agent tests that run without an API key: the LLM is replaced by small fakes.
Run from the repo root:  python3 -m pytest agent/tests
"""
import json

import pytest

from agent import agent as AG
from agent import evidence, llm, memory, swan, tools
from agent.personas import PERSONA_IDS, connect


# ---------------------------------------------------------------- evidence (RAG)

def test_knowledge_graph_loads_all_triples():
    assert len(evidence.load_graph()) == 1052


def test_search_finds_relevant_facts_and_pages():
    r = evidence.search("why do night sweats wake me up")
    assert r["facts"], r
    assert any("night sweats" in f["fact"] for f in r["facts"])
    assert {"S1", "S6"} & {p["id"] for p in r["source_pages"]}


def test_medication_facts_are_background_only():
    r = evidence.search("hormone replacement therapy estradiol hot flushes", k=10)
    meds = [f for f in r["facts"] if f["head_type"] in ("medication", "supplement", "treatment")]
    assert meds and all(f["general_only"] for f in meds)


def test_citations_resolve_and_unknown_tags_are_caught():
    src = evidence.citations_in("Sleep matters [S6]. Night sweats can disturb sleep [KG834].")
    assert [s["id"] for s in src] == ["S6", "KG834"]
    assert src[0]["url"].startswith("https://")
    assert evidence.unknown_citations("Made up [S99] and [KG99999].") == ["S99", "KG99999"]


# ---------------------------------------------------------------- grounding check

def test_grounding_accepts_numbers_from_tools_and_rejects_invented_ones():
    tool_json = json.dumps({"sleep": {"average": "5h 48m", "nights_missing": 2}, "days_logged": "12 of 14 days"})
    assert AG.grounding_issues("You averaged 5h 48m and logged 12 of 14 days [S6].", tool_json) == []
    issues = AG.grounding_issues("You slept 6h 30m on average.", tool_json)
    assert any("30" in i for i in issues)
    assert AG.grounding_issues("See [S42].", tool_json) == ["citation [S42] does not exist"]


# ---------------------------------------------------------------- permission filter

def test_owner_chat_sees_everything(conn):
    out = tools.query_symptoms(tools.Scope.owner_chat(conn, "u_diane"), 14)
    assert out["symptoms"] and "mood_days" in out and "cycle" in out and "not_shared" not in out


def test_recipient_scope_returns_only_allowed_categories(conn):
    scope = tools.Scope(conn, "u_diane", {"mood"}, "weekly_summary")
    sym = tools.query_symptoms(scope, 14)
    wear = tools.query_wearables(scope, 7)
    assert "symptoms" not in sym and "cycle" not in sym and "mood_days" in sym
    assert "sleep" not in wear and "resting_heart_rate" not in wear and "steps" not in wear
    assert set(sym["not_shared"]) == {"symptoms", "cycle"}


def test_weekly_facts_follow_the_seeded_permissions(conn):
    sofia = tools.Scope.for_recipient(conn, "u_diane", "u_sofia")        # seeded: mood only
    assert set(tools.weekly_facts(sofia)) == {"week", "mood_days"}
    mark = tools.Scope.for_recipient(conn, "u_diane", "u_mark")          # seeded: symptoms, sleep, mood
    assert set(tools.weekly_facts(mark)) == {"week", "top_symptoms", "sleep", "mood_days"}
    nobody = tools.Scope.for_recipient(conn, "u_diane", "u_nobody")      # not shared with: nothing live
    assert set(tools.weekly_facts(nobody)) == {"week"}


def test_care_note_prompt_contains_only_ticked_items(conn):
    items = [dict(label="Sleep trouble", fact="CANARY_SLEEP night sweats on 9 nights")]
    system, user = AG.render_care_note_prompt("Diane Morales", "Mark", "Husband", items, "understanding", "warm")
    assert "CANARY_SLEEP" in user and "Hot flushes" not in user and "Mood" not in user
    _, empty = AG.render_care_note_prompt("Diane Morales", "Mark", "Husband", [], "understanding", "warm")
    assert "(none)" in empty


def test_tools_are_limited_by_mode(conn):
    scope = tools.Scope.owner_chat(conn, "u_diane")
    assert "error" in tools.call(scope, "checkin", "query_swan", {"sql": "select 1"})
    assert "symptoms" in tools.call(scope, "checkin", "query_symptoms", {"days": 7})


# ---------------------------------------------------------------- missing data stays missing

def test_missing_wearable_days_are_reported_not_filled():
    conn, uid = connect("P4")                                             # no wearable data
    out = tools.query_wearables(tools.Scope.owner_chat(conn, uid), 7)
    assert out["sleep"]["nights_tracked"] == 0 and out["sleep"]["average"] is None and out["sleep"]["nights_missing"] == 7


def test_personas_have_the_promised_shapes():
    assert PERSONA_IDS == ["P1", "P2", "P3", "P4", "P5"]
    c5, uid = connect("P5")
    assert c5.execute("SELECT COUNT(*) FROM journal_entries WHERE user_id=?", (uid,)).fetchone()[0] == 0
    assert AG.detect_mode(c5, uid, "hi") == "onboarding"


# ---------------------------------------------------------------- modes and check-in logging

def test_detect_mode(conn):
    assert AG.detect_mode(conn, "u_diane", "Can you log a headache for today?") == "checkin"
    assert AG.detect_mode(conn, "u_diane", "Write a note to Mark about my sleep") == "write_for_me"
    assert AG.detect_mode(conn, "u_diane", "Why am I so tired?") == "open_chat"


def test_log_today_saves_to_the_journal(conn):
    scope = tools.Scope.owner_chat(conn, "u_diane")
    out = tools.log_today(scope, symptoms=[{"name": "headaches", "severity": "mild"}, {"name": "unicorn pox"}], mood="okay")
    assert out["saved_symptoms"] == [{"name": "Headaches", "severity": "mild"}]
    assert out["not_recognized"] == ["unicorn pox"]
    from menoease_api import analytics as A
    from menoease_api.seed import today
    e = A.entry(conn, "u_diane", str(today()))
    assert e["mood"] == "okay" and [s["short"] for s in e["symptoms"]] == ["Headaches"]


def test_recipients_cannot_log(conn):
    assert "error" in tools.log_today(tools.Scope(conn, "u_diane", {"symptoms"}, "weekly_summary"), mood="good")


# ---------------------------------------------------------------- memory

def test_memory_summarizes_old_messages_and_loads_them_next_time(conn):
    for i in range(6):
        memory.add(conn, "u_diane", "user", f"question {i}")
        memory.add(conn, "u_diane", "assistant", f"answer {i}")
    assert memory.maybe_summarize(conn, "u_diane", lambda t: "She asked about sleep and wants notes for Mark.")
    assert "She asked about sleep" in memory.context_block(conn, "u_diane")
    assert len(memory.recent(conn, "u_diane")) == 6                      # recent messages stay verbatim
    memory.clear(conn, "u_diane")
    assert memory.context_block(conn, "u_diane").startswith("MEMORY: this is your first")


# ---------------------------------------------------------------- chat loop with a fake LLM

def _fake_run_tools(reply_template):
    def run(messages, specs, call_tool, max_steps=6):
        result = call_tool("query_wearables", {"days": 7})
        return reply_template.format(**result["sleep"]), [{"tool": "query_wearables", "args": {}, "result": result}]
    return run


def test_chat_grounded_reply_is_returned_and_remembered(conn, live, monkeypatch):
    monkeypatch.setattr(llm, "run_tools", _fake_run_tools("Your tracker averaged {average} over {nights_tracked} nights. Sleep matters [S6]."))
    r = AG.chat(conn, "u_diane", "How did I sleep this week?")
    assert r["grounded"] and r["text"] and r["mode"] == "open_chat"
    assert [s["id"] for s in r["sources"]] == ["S6"]
    assert len(memory.recent(conn, "u_diane")) == 2


def test_chat_invented_number_is_blocked(conn, live, monkeypatch):
    monkeypatch.setattr(llm, "run_tools", _fake_run_tools("You slept 9h 41m every night."))
    r = AG.chat(conn, "u_diane", "How did I sleep this week?")
    assert r["text"] is None and not r["grounded"]
    assert memory.recent(conn, "u_diane") == []                         # nothing ungrounded is remembered


def test_not_live_returns_none(conn, monkeypatch):
    from agent import config
    monkeypatch.setattr(config, "live", lambda: False)
    assert AG.chat(conn, "u_diane", "hi") is None and AG.daily_insight(conn, "u_diane") is None


# ---------------------------------------------------------------- SWAN

def test_swan_sql_is_read_only():
    assert swan.check_sql("SELECT 1") is None
    assert swan.check_sql("WITH a AS (SELECT 1 AS x) SELECT * FROM a") is None
    for bad in ["DROP TABLE x", "select 1; select 2", "INSERT INTO t VALUES (1)", "SELECT * FROM read_csv('/etc/passwd')",
                "ATTACH 'x.db'", "COPY t TO 'out.csv'"]:
        assert swan.check_sql(bad), bad


@pytest.mark.skipif(not swan.available(), reason="SWAN database not built (agent/build_swan_db.py)")
def test_swan_flags_small_subgroups():
    out = swan.run_sql("SELECT RACE, COUNT(*) AS n FROM clean_swan_baseline_00 GROUP BY 1 "
                       "UNION ALL SELECT 99, 5")
    assert out["small_subgroups"] and "warning" in out
    assert sum(r["n"] for r in out["rows"] if r["RACE"] != 99) == 3302


def test_swan_dictionary_lookup():
    out = swan.lookup("hot flashes past 2 weeks")
    assert any(v["column"] == "HOTFLAS0" for v in out["variables"])


def test_dates_in_tool_results_ground_plain_day_numbers():
    tool_json = json.dumps({"week": "2026-12-01 to 2026-12-07", "mood_days": {"good": 0, "okay": 5}})
    assert AG.grounding_issues("From December 1 to December 7 you had 0 good and 5 okay days.", tool_json) == []


@pytest.mark.skipif(not swan.available(), reason="SWAN database not built")
def test_swan_missing_answer_row_is_not_a_small_subgroup():
    out = swan.run_sql("SELECT HOTFLAS0, COUNT(*) AS n FROM clean_swan_baseline_00 GROUP BY 1")
    assert out["small_subgroups"] == []


def test_reviewer_flag_triggers_one_rewrite(conn, live, monkeypatch):
    replies = iter(["Your tracker averaged {average}. Studies show this matters.", "Your tracker averaged {average}."])

    def run(messages, specs, call_tool, max_steps=6):
        result = call_tool("query_wearables", {"days": 7})
        return next(replies).format(**result["sleep"]), [{"tool": "query_wearables", "args": {}, "result": result}]
    monkeypatch.setattr(llm, "run_tools", run)
    r = AG.chat(conn, "u_diane", "How did I sleep?")
    assert r["text"] and "Studies" not in r["text"] and r["grounded"]


def test_age_is_in_her_chat_prompt_but_not_in_recipient_facts(conn):
    assert "49 years old" in AG._system(conn, "u_diane", "open_chat")
    mark = tools.Scope.for_recipient(conn, "u_diane", "u_mark")
    assert "49" not in json.dumps(tools.weekly_facts(mark)).replace("2026-12-0", "")


def test_swan_results_carry_the_study_background():
    if not swan.available():
        pytest.skip("SWAN database not built")
    out = swan.run_sql("SELECT COUNT(*) AS n FROM clean_swan_baseline_00")
    assert "3,302" in out["about_swan"] and "1996" in out["about_swan"]


# ---------------------------------------------------------------- the sourced graph (new_knowledge_graph/output)

@pytest.fixture
def new_graph(tmp_path, monkeypatch):
    from agent import config as C
    (tmp_path / "triples.json").write_text(json.dumps([
        dict(id="KG1", layer="guidance", head="Night Sweats", head_type="Symptom", head_cui="C0028081", relation="may_cause",
             tail="Sleep Disturbance", tail_type="Symptom", tail_cui="C0037317", n_sources=2, conflicting_sources=False,
             sources=[dict(source_id="G01", evidence="Night sweats can disturb sleep.")]),
        dict(id="KG2", layer="research", head="Yoga", head_type="Intervention", head_cui=None, relation="no_effect_on",
             tail="Night Sweats", tail_type="Symptom", tail_cui="C0028081", n_sources=1, conflicting_sources=False,
             sources=[dict(source_id="T-NCT00000001", evidence="p = 0.52 (not statistically significant).")])]))
    (tmp_path / "sources.json").write_text(json.dumps([
        dict(doc_id="G01", layer="guidance", publisher="NHS", title="Menopause symptoms", url="https://www.nhs.uk/conditions/menopause/symptoms/"),
        dict(doc_id="T-NCT00000001", layer="research", publisher="ClinicalTrials.gov", title="Yoga for Night Sweats",
             url="https://clinicaltrials.gov/study/NCT00000001", nct_id="NCT00000001", phase="PHASE3", enrollment=249)]))
    monkeypatch.setattr(C, "NEW_KG_DIR", tmp_path)
    monkeypatch.setattr(C, "KG_CHOICE", "auto")
    for fn in (evidence.load_graph, evidence._by_id, evidence._new_sources):
        fn.cache_clear()
    yield
    for fn in (evidence.load_graph, evidence._by_id, evidence._new_sources):
        fn.cache_clear()


def test_new_graph_cites_real_sources_and_hides_research_unless_asked(new_graph):
    plain = evidence.search("why do night sweats keep me up")
    assert [f["id"] for f in plain["facts"]] == ["KG1"] and plain["facts"][0]["source"] == "NHS: Menopause symptoms"
    research = evidence.search("is there research on yoga for night sweats")
    r = next(f for f in research["facts"] if f["id"] == "KG2")
    assert "249 participants" in r["study"] and "not an approved" in r["how_to_use"]
    cites = evidence.citations_in("Night sweats can disturb sleep [KG1]. One study found no effect [KG2].")
    assert cites[0]["url"] == "https://www.nhs.uk/conditions/menopause/symptoms/"
    assert cites[1]["title"].startswith("Research (one clinical trial)") and cites[1]["url"].endswith("NCT00000001")
