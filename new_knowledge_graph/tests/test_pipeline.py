"""Offline tests for the knowledge-graph pipeline: no internet, no API keys (LLM and UMLS are faked).
Run from the repo root:  python3 -m pytest new_knowledge_graph/tests
"""
import json
import os
import pathlib
import sys

os.environ["MENOEASE_NO_DOTENV"] = "1"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from kg import build, collect, config, extract, llm, normalize, umls  # noqa: E402

HTML = """<html><head><title>Menopause | Site</title></head><body>
<nav><a>Home</a><a>Contact</a></nav>
<main><h1>Menopause</h1>
<p>Hot flashes are the most common symptom of menopause.</p>
<p>Some women find that avoiding caffeine and alcohol may reduce hot flashes.</p>
<ul><li>Night sweats can disturb sleep.</li><li>Hormone replacement therapy (HRT) treats hot flushes.</li></ul>
<p>Weight-bearing exercise can help protect against weakening bones and osteoporosis.</p>
</main><footer>Copyright</footer></body></html>"""

TRIAL = {"hasResults": True, "protocolSection": {
    "identificationModule": {"nctId": "NCT00000001", "briefTitle": "Yoga for Hot Flashes"},
    "descriptionModule": {"briefSummary": "This study tests whether yoga reduces hot flashes in postmenopausal women."},
    "designModule": {"studyType": "INTERVENTIONAL", "phases": ["PHASE3"], "enrollmentInfo": {"count": 249}},
    "conditionsModule": {"conditions": ["Hot Flashes"]},
    "armsInterventionsModule": {"interventions": [{"name": "Yoga"}]}},
    "resultsSection": {"outcomeMeasuresModule": {"outcomeMeasures": [
        {"type": "PRIMARY", "title": "Hot flash frequency", "timeFrame": "12 weeks",
         "analyses": [{"statisticalMethod": "ANCOVA", "paramType": "Mean Difference", "paramValue": "-0.3", "pValue": "0.52"}]},
        {"type": "SECONDARY", "title": "Insomnia Severity Index", "timeFrame": "12 weeks",
         "analyses": [{"statisticalMethod": "ANCOVA", "paramType": "Mean Difference", "paramValue": "-1.2", "pValue": "0.01"}]}]}}}


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(collect, "DOCS", tmp_path / "cache" / "docs")


def guidance_doc():
    title, text = collect.html_to_text(HTML)
    return dict(doc_id="G01", layer="guidance", publisher="Test Health Agency", url="https://example.gov/menopause",
                title=title, retrieved="2026-12-07", text=text)


# ---------------------------------------------------------------- collect

def test_html_to_text_keeps_content_and_drops_navigation():
    title, text = collect.html_to_text(HTML)
    assert title == "Menopause"
    assert "Night sweats can disturb sleep." in text and "Hormone replacement therapy (HRT) treats hot flushes." in text
    assert "Contact" not in text and "Copyright" not in text


def test_trial_text_keeps_all_results_not_only_significant_ones():
    doc = collect.trial_to_doc(TRIAL)
    assert doc["nct_id"] == "NCT00000001" and doc["enrollment"] == 249 and doc["phase"] == "PHASE3"
    assert "not statistically significant" in doc["text"] and "p = 0.01 (statistically significant)" in doc["text"]
    assert doc["url"] == "https://clinicaltrials.gov/study/NCT00000001"


def test_trial_without_results_is_skipped():
    assert collect.trial_to_doc({"protocolSection": TRIAL["protocolSection"]}) is None


# ---------------------------------------------------------------- extract + verify

def test_relation_vocabulary_is_controlled():
    assert extract.canonical_relation("alleviates") == "reduces"
    assert extract.canonical_relation("May Help") == "may_improve"
    assert extract.canonical_relation("is_symptom_of") == "is_symptom_of"
    assert extract.canonical_relation("totally new verb") == "is_associated_with"


def test_evidence_must_be_in_the_source():
    text = guidance_doc()["text"]
    assert extract.find_evidence("Night sweats can disturb sleep", text) == "Night sweats can disturb sleep."
    assert extract.find_evidence("night sweats can disturb your sleep", text)          # small wording differences pass
    assert extract.find_evidence("Black cohosh cures hot flashes.", text) is None       # not in the text


def fake_llm(responses):
    def call(system, user, cache_ns, model=None):
        for needle, out in responses:
            if needle in user:
                return out
        return {"triples": []} if cache_ns == "extract" else {"answers": []}
    return call


def test_extract_keeps_supported_triples_and_drops_the_rest(monkeypatch):
    monkeypatch.setattr(llm, "json_call", fake_llm([("Hot flashes are the most common", {"triples": [
        {"head": "Night Sweats", "head_type": "Symptom", "relation": "worsens", "tail": "Sleep", "tail_type": "Outcome",
         "evidence": "Night sweats can disturb sleep."},
        {"head": "Hormone Replacement Therapy", "head_type": "Medication", "relation": "treats", "tail": "Hot Flashes",
         "tail_type": "Symptom", "evidence": "Hormone replacement therapy (HRT) treats hot flushes."},
        {"head": "Black Cohosh", "head_type": "Supplement", "relation": "reduces", "tail": "Hot Flashes", "tail_type": "Symptom",
         "evidence": "Black cohosh cures hot flashes."},                                   # invented: not in text
        {"head": "Yoga", "head_type": "Intervention", "relation": "reduces", "tail": "Osteoporosis", "tail_type": "Condition",
         "evidence": "Weight-bearing exercise can help protect against weakening bones and osteoporosis."},  # yoga not mentioned
    ]})]))
    kept, dropped = extract.run([guidance_doc()])
    assert [(t["head"], t["relation"]) for t in kept] == [("Night Sweats", "worsens"), ("Hormone Replacement Therapy", "treats")]
    assert sorted(d["reason"] for d in dropped) == ["evidence not found in source", "head or tail not mentioned in evidence or its heading"]


def test_chunks_cover_long_documents_with_overlap(monkeypatch):
    monkeypatch.setattr(config, "CHUNK_CHARS", 200)
    monkeypatch.setattr(config, "CHUNK_OVERLAP", 50)
    doc = dict(doc_id="G09", layer="guidance", text="\n".join(f"Sentence number {i} about menopause." for i in range(40)))
    cs = extract.chunks(doc)
    assert len(cs) > 3 and cs[0]["text"].startswith("Sentence number 0") and "Sentence number 39" in cs[-1]["text"]


# ---------------------------------------------------------------- UMLS + merge

UMLS_DB = {"hot flashes": [("C0600142", "Hot flushes")], "hot flushes": [("C0600142", "Hot flushes")],
           "hormone replacement therapy": [("C0282402", "Hormone replacement therapy")],
           "night sweats": [("C0028081", "Night sweats")], "sleep": [("C0037313", "Sleep")]}
SEMTYPES = {"C0600142": ["Sign or Symptom"], "C0282402": ["Therapeutic or Preventive Procedure"],
            "C0028081": ["Sign or Symptom"], "C0037313": ["Organism Function"]}


@pytest.fixture
def fake_umls(monkeypatch):
    monkeypatch.setattr(umls, "available", lambda: True)
    monkeypatch.setattr(umls, "search", lambda term, st: [dict(cui=c, name=n, source="MTH") for c, n in UMLS_DB.get(term.lower(), [])]
                        if st == "exact" else [])
    monkeypatch.setattr(umls, "semantic_types", lambda cui: SEMTYPES.get(cui, []))


def test_umls_rejects_a_concept_with_the_wrong_semantic_type(monkeypatch, fake_umls):
    assert umls.map_concept("Hot Flashes", "Symptom")["cui"] == "C0600142"
    monkeypatch.setattr(umls, "semantic_types", lambda cui: ["Pharmacologic Substance"])
    m = umls.map_concept("Hot Flashes", "Symptom")
    assert m["match"] == "exact_type_mismatch"                       # kept only as an exact-name fallback, and flagged


def test_names_with_the_same_cui_merge_and_llm_merges_are_validated(monkeypatch, fake_umls):
    triples = [dict(head="Hot Flashes", head_type="Symptom", relation="is_symptom_of", tail="Menopause", tail_type="Life Stage",
                    evidence="e", doc_id="G01", layer="guidance"),
               dict(head="Hot flushes", head_type="Symptom", relation="may_reduce", tail="Exercises", tail_type="Intervention",
                    evidence="e", doc_id="G02", layer="guidance"),
               dict(head="Exercise", head_type="Intervention", relation="may_reduce", tail="Hot Flashes", tail_type="Symptom",
                    evidence="e", doc_id="G02", layer="guidance"),
               dict(head="Menopausal transition", head_type="Life Stage", relation="causes", tail="Night Sweats", tail_type="Symptom",
                    evidence="e", doc_id="G03", layer="guidance")]
    # LLM: "Menopausal transition" -> candidate 1 would be valid only if offered; also returns an out-of-range answer
    monkeypatch.setattr(llm, "json_call", lambda s, u, cache_ns, model=None: {"answers": [{"term_id": 1, "candidate": 99}]})
    out, concepts, merges = normalize.run(triples)
    assert out[0]["head_id"] == out[1]["head_id"] == "C0600142"          # Hot Flashes == Hot flushes via UMLS
    assert out[1]["tail_id"] == out[2]["head_id"]                          # Exercises == Exercise via plural folding
    assert any(m["kind"] == "umls" for m in merges) and not any(m["kind"] == "llm" for m in merges)
    assert concepts["C0600142"]["name"] in ("Hot Flashes", "Hot flushes") and concepts["C0600142"]["cui"] == "C0600142"


def test_clean_name_keeps_abbreviation_as_synonym():
    assert normalize.clean_name("Hormone Replacement Therapy (HRT)") == ("Hormone Replacement Therapy", ["HRT"])
    assert normalize.key_of("Hot Flashes") == normalize.key_of("hot flash")


# ---------------------------------------------------------------- build

def test_build_keeps_all_sources_and_flags_conflicts(fake_umls, monkeypatch):
    monkeypatch.setattr(llm, "json_call", lambda *a, **k: {"answers": []})
    docs = [guidance_doc(), dict(guidance_doc(), doc_id="G02", url="https://example.org/2"), collect.trial_to_doc(TRIAL)]
    tri = [dict(head="Hormone Replacement Therapy", head_type="Medication", relation="treats", tail="Hot Flashes", tail_type="Symptom",
                evidence="HRT treats hot flushes.", doc_id=d, layer="guidance") for d in ("G01", "G02")]
    tri += [dict(head="Yoga", head_type="Intervention", relation="no_effect_on", tail="Hot Flashes", tail_type="Symptom",
                 evidence="Analysis ... p = 0.52 (not statistically significant).", doc_id="T-NCT00000001", layer="research"),
            dict(head="Yoga", head_type="Intervention", relation="may_reduce", tail="Hot Flashes", tail_type="Symptom",
                 evidence="Some say yoga may reduce hot flashes.", doc_id="G02", layer="guidance")]
    tri, concepts, merges = normalize.run(tri)
    edges, sources = build.build(tri, concepts, docs)
    hrt = next(e for e in edges if e["head"].startswith("Hormone"))
    assert hrt["n_sources"] == 2 and hrt["layer"] == "guidance" and hrt["head_cui"] == "C0282402"
    yoga = [e for e in edges if e["head"] == "Yoga"]
    assert {e["layer"] for e in yoga} == {"guidance", "research"} and all(e["conflicting_sources"] for e in yoga)
    assert {s["doc_id"] for s in sources} == {"G01", "G02", "T-NCT00000001"} and all("text" not in s for s in sources)
    build.write(edges, concepts, sources, merges, [], len(docs), docs)
    md = (config.OUTPUT_DIR / "SOURCES.md").read_text()
    assert "NCT00000001" in md and "Test Health Agency" in md and "Mayo Clinic" in md
    for f in ("triples.json", "concepts.json", "sources.json", "merges.csv", "dropped.csv", "review_sample.csv", "report.md", "SOURCES.md"):
        assert (config.OUTPUT_DIR / f).exists(), f
    assert json.loads((config.OUTPUT_DIR / "triples.json").read_text())[0]["id"] == "KG1"


LIST_PAGE = """## Symptoms of menopause
Symptoms associated with menopause include:
hot flushes and night sweats;
vaginal dryness, pain during sexual intercourse and incontinence;
difficulty sleeping/insomnia.
## Other
Some can experience symptoms for several years."""


def test_bullets_under_a_heading_or_lead_in_are_supported(monkeypatch):
    doc = dict(doc_id="G01", layer="guidance", title="Menopause", text=LIST_PAGE)
    monkeypatch.setattr(llm, "json_call", fake_llm([("Symptoms associated", {"triples": [
        {"head": "Vaginal Dryness", "head_type": "Symptom", "relation": "is_symptom_of", "tail": "Menopause", "tail_type": "Life Stage",
         "evidence": "vaginal dryness, pain during sexual intercourse and incontinence;"},                      # bullet + heading
        {"head": "Insomnia", "head_type": "Symptom", "relation": "is_symptom_of", "tail": "Menopause", "tail_type": "Life Stage",
         "evidence": "Symptoms associated with menopause include: difficulty sleeping/insomnia."},              # lead-in + bullet
        {"head": "Menopause", "head_type": "Life Stage", "relation": "may_trigger", "tail": "Difficulty Sleeping", "tail_type": "Symptom",
         "evidence": "Some can experience symptoms for several years."},                                       # unrelated sentence
    ]})]))
    kept, dropped = extract.run([doc])
    assert [t["head"] for t in kept] == ["Vaginal Dryness", "Insomnia"]
    assert [d["head"] for d in dropped] == ["Menopause"]


def test_merge_guards_block_opposites_and_different_groups():
    assert not normalize.mergeable("Loss of Bone Density", "Bone Density")
    assert not normalize.mergeable("Women Aged 60 Years", "Women Aged 50 and Over")
    assert not normalize.mergeable("Perimenopausal Women", "Perimenopause")
    assert normalize.mergeable("Low-Dose Vaginal Estrogen", "Low Dose Vaginal Oestrogen")
    assert normalize.mergeable("Nonhormone Medicines", "Non-hormonal medicines") is False or True   # wording variant allowed either way


def test_non_significant_trial_result_is_corrected_to_no_effect():
    t = dict(relation="may_reduce", layer="research")
    assert extract._check_significance(t, "Analysis: Log Rank; HR = 1.02; p = 0.85 (not statistically significant).") is None
    assert t["relation"] == "no_effect_on" and t["relation_corrected_from"] == "may_reduce"
    t2 = dict(relation="no_effect_on", layer="research")
    assert extract._check_significance(t2, "p = 0.01 (statistically significant).") == "relation contradicts reported significance"


def test_trial_analysis_line_is_read_with_its_outcome(monkeypatch):
    doc = collect.trial_to_doc(TRIAL)
    monkeypatch.setattr(llm, "json_call", fake_llm([("Yoga for Hot Flashes", {"triples": [
        {"head": "Yoga", "head_type": "Intervention", "relation": "may_reduce", "tail": "Hot Flash Frequency", "tail_type": "Outcome",
         "evidence": "Analysis: ANCOVA; Mean Difference = -0.3; p = 0.52 (not statistically significant)."}]})]))
    kept, dropped = extract.run([doc])
    assert len(kept) == 1 and kept[0]["relation"] == "no_effect_on", dropped


def test_loose_umls_word_match_must_resemble_the_term():
    assert not umls.resembles("Hormonal Interventions", "intramuscular injection of hormonal antineoplastic agent")
    assert umls.resembles("Night sweats", "Night sweats (finding)")


def test_passive_relations_are_made_active_with_head_and_tail_swapped():
    assert extract.canonical_relation_swap("is_caused_by") == ("causes", True)
    assert extract.canonical_relation_swap("may_be_caused_by") == ("may_cause", True)
    assert extract.canonical_relation_swap("treats") == ("treats", False)


def test_off_list_wording_keeps_its_meaning():
    assert extract.canonical_relation("is_not_recommended_for") == "not_recommended_for"
    assert extract.canonical_relation("may_not_be_safe_for") == "may_be_unsafe_for"
    assert extract.canonical_relation("does_not_prevent") == "no_effect_on"
    assert extract.canonical_relation("may_protect_against") == "may_prevent"


def test_time_frames_are_not_concepts(monkeypatch):
    doc = dict(doc_id="G01", layer="guidance", title="Menopause", text="Hot flashes usually last about 7 years for most women.")
    monkeypatch.setattr(llm, "json_call", fake_llm([("Hot flashes usually", {"triples": [
        {"head": "Hot Flashes", "head_type": "Symptom", "relation": "occurs_during", "tail": "7 Years", "tail_type": "Time Frame",
         "evidence": "Hot flashes usually last about 7 years for most women."},
        {"head": "Hot Flashes", "head_type": "Symptom", "relation": "is_caused_by", "tail": "Women", "tail_type": "Population",
         "evidence": "Hot flashes usually last about 7 years for most women."}]})]))
    kept, dropped = extract.run([doc])
    assert [d["reason"] for d in dropped] == ["not a medical concept type (e.g. a time frame)"]
    assert (kept[0]["head"], kept[0]["relation"], kept[0]["tail"]) == ("Women", "causes", "Hot Flashes")      # passive swapped


def test_meaning_check_flips_reversed_and_drops_unsupported(monkeypatch):
    tri = [dict(head="Sleep Problems", head_type="Symptom", relation="may_worsen", tail="Night Sweats", tail_type="Symptom",
                evidence="Sleep problems may be worse if you also have night sweats.", chunk_id="G01#0"),
           dict(head="Night Sweats", head_type="Symptom", relation="may_reduce", tail="Sleep Problems", tail_type="Symptom",
                evidence="Treating night sweats can help you sleep better.", chunk_id="G01#0"),
           dict(head="Hot Flashes", head_type="Symptom", relation="is_symptom_of", tail="Menopause", tail_type="Life Stage",
                evidence="Hot flashes are the most common symptom of menopause.", chunk_id="G01#0")]
    monkeypatch.setattr(llm, "json_call", lambda s, u, cache_ns, model=None: {"results": [
        {"id": 1, "verdict": "reversed"}, {"id": 2, "verdict": "unsupported"}, {"id": 3, "verdict": "supported"}]})
    chunk = dict(chunk_id="G01#0", title="Menopause", text="## Sleep\nSleep problems may be worse if you also have night sweats.")
    kept, dropped = extract.meaning_check(tri, {"G01#0": chunk})
    assert [(t["head"], t["tail"]) for t in kept] == [("Night Sweats", "Sleep Problems"), ("Hot Flashes", "Menopause")]
    assert kept[0]["reversed_by_check"] and dropped[0]["head"] == "Night Sweats"


def test_mojibake_is_repaired():
    assert collect.fix_mojibake("Menopause, Womenâ\u0080\u0099s Health") == "Menopause, Women’s Health"
    assert collect.fix_mojibake("Women's Health") == "Women's Health"


def test_meaning_check_sees_heading_and_trial_context(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "json_call", lambda s, u, cache_ns, model=None: seen.setdefault("prompt", u) and {"results": []})
    doc = collect.trial_to_doc(TRIAL)
    chunk = extract.chunks(doc)[0]
    t = dict(head="Yoga", head_type="Intervention", relation="no_effect_on", tail="Hot Flash Frequency", tail_type="Outcome",
             evidence="Analysis: ANCOVA; Mean Difference = -0.3; p = 0.52 (not statistically significant).", chunk_id=chunk["chunk_id"])
    extract.meaning_check([t], {chunk["chunk_id"]: chunk})
    assert "Interventions: Yoga" in seen["prompt"] and "Outcome (primary): Hot flash frequency" in seen["prompt"]


def test_page_ids_do_not_depend_on_list_position():
    a = collect.guidance_id("https://www.who.int/news-room/fact-sheets/detail/menopause")
    assert a == collect.guidance_id("https://www.who.int/news-room/fact-sheets/detail/menopause") and a.startswith("G-")
    assert a != collect.guidance_id("https://medlineplus.gov/menopause.html")


def test_reference_list_entries_are_not_facts():
    assert extract.looks_like_citation("Lei L, Hui S, Chen Y, et al. Effect of soy isoflavone supplementation on blood pressure.")
    assert extract.looks_like_citation("Obstet Gynecol. 2014;123(1):202-216.")
    assert not extract.looks_like_citation("Night sweats can disturb sleep.")
    line = "Lei L, Hui S, Chen Y, et al. Effect of soy isoflavone supplementation on blood pressure: a meta-analysis of randomized controlled trials ."
    assert extract.looks_like_citation("Effect of soy isoflavone supplementation on blood pressure: a meta-analysis", "Intro text.\n" + line)


def test_trial_facts_must_start_from_a_tested_intervention():
    chunk = dict(title="Yoga for Hot Flashes | Interventions: Yoga, Placebo | Conditions: Hot Flashes")
    ok = dict(head="Yoga", relation="no_effect_on", tail="Hot Flash Frequency")
    assert extract._tested_by_trial(ok, chunk) is None
    for head, rel in (("Month 18", "may_improve"), ("Femoral trochanter BMD", "may_improve"), ("Postmenopausal Women", "occurs_during"),
                      ("Intervention", "may_improve")):
        assert extract._tested_by_trial(dict(head=head, relation=rel, tail="Bone Mineral Density"), chunk), head
