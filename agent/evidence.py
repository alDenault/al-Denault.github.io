"""Evidence retrieval (RAG) over the MenoEase knowledge graph plus a small list of checkable source pages.

When the sourced graph from new_knowledge_graph/ has been built (new_knowledge_graph/output/triples.json), it is used:
every fact carries its source page or trial, the supporting sentence and its layer (guidance = health websites,
research = single clinical trials, only searched when she asks about research). Otherwise the first graph
(agent/knowledge/std_relation_triples.json, 1,052 UMLS-normalized triples without document sources) is used, and:
  * a triple is cited as [KG#] and shown as "MenoEase knowledge graph: <head> <relation> <tail>";
  * when a checkable public page (agent/knowledge/sources.json) covers the same topic, it is returned too and
    the agent cites it as [S#], so a reader can check the general statement;
  * triples involving a medication, supplement or treatment are returned as background only (general_only=True):
    the agent must never turn them into advice for the user.
Retrieval is lexical (token overlap with a small synonym table): transparent, fast and testable.
"""
import json
import re
from functools import lru_cache

from . import config

SYNONYMS = {
    "hot flash": ["hot flashes", "hot flushes", "hot flush", "flushing", "vasomotor"],
    "hot flush": ["hot flashes", "hot flushes", "vasomotor"],
    "night sweat": ["night sweats", "vasomotor", "sweating"],
    "sleep": ["sleep", "insomnia", "sleep disturbances", "sleeplessness", "nocturnal sleep disruption"],
    "tired": ["fatigue", "tiredness", "sleep"],
    "brain fog": ["concentration", "memory", "cognitive", "cognition"],
    "forget": ["memory", "cognitive"],
    "focus": ["concentration", "cognitive"],
    "mood": ["mood", "mood swings", "depressive", "depression", "anxiety", "irritability"],
    "anxious": ["anxiety"],
    "sad": ["depression", "depressive", "mood"],
    "joint": ["joint pain", "aching in muscles and joints", "joints"],
    "ache": ["aching", "pain"],
    "bone": ["osteoporosis", "bone mineral density", "bone"],
    "heart": ["cardiovascular", "heart", "palpitations"],
    "period": ["menstrual", "menstruation", "irregular", "bleeding"],
    "exercise": ["exercise", "physical activity", "yoga", "walking"],
    "walk": ["exercise", "physical activity", "walking"],
    "coffee": ["caffeine"],
    "wine": ["alcohol"],
    "weight": ["weight", "body mass", "obesity"],
    "hrt": ["hormone replacement therapy", "hormone therapy", "estrogen", "estradiol"],
    "hormone": ["hormone replacement therapy", "hormone therapy", "estrogen"],
    "vaginal": ["vaginal dryness", "vaginal atrophy", "genitourinary"],
}
STOP = set("a an and are as at be but by can do does for from how i if in into is it its me my of on or so that the "
           "their this to was what when why with you your about am have has had get got any some there they".split())
BACKGROUND_ONLY_TYPES = {"medication", "supplement", "treatment"}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


def _stem(t: str) -> str:
    for suf in ("ings", "ing", "es", "s"):
        if len(t) > 4 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def expand(query: str) -> set[str]:
    q = query.lower()
    terms = set(_tokens(q))
    for key, syns in SYNONYMS.items():
        if key in q:
            for s in syns:
                terms |= set(_tokens(s))
    return {_stem(t) for t in terms}


RESEARCH_QUERY = re.compile(r"\b(research|stud(?:y|ies)|trials?|experiment\w*|new treatments?|latest|evidence|proven|scientists?)\b", re.I)


def using_new_graph() -> bool:
    if config.KG_CHOICE == "old":
        return False
    return (config.NEW_KG_DIR / "triples.json").exists()


@lru_cache(maxsize=1)
def _new_sources() -> dict:
    p = config.NEW_KG_DIR / "sources.json"
    return {s["doc_id"]: s for s in json.loads(p.read_text())} if p.exists() else {}


def _load_new_graph() -> list[dict]:
    """The sourced graph from new_knowledge_graph/: every fact has its source page or trial and the supporting sentence."""
    srcs = _new_sources()
    out = []
    for e in json.loads((config.NEW_KG_DIR / "triples.json").read_text()):
        rel = e["relation"].replace("_", " ")
        first = srcs.get(e["sources"][0]["source_id"], {}) if e.get("sources") else {}
        study = None
        if e["layer"] == "research" and first:
            study = f"one clinical trial ({first.get('nct_id')}, {first.get('phase')}, {first.get('enrollment')} participants)"
        types = {e.get("head_type"), e.get("tail_type")}
        out.append(dict(id=e["id"], head=e["head"], relation=rel, tail=e["tail"], head_type=e.get("head_type"),
                        tail_type=e.get("tail_type"), head_cui=e.get("head_cui"), tail_cui=e.get("tail_cui"),
                        text=f"{e['head']} {rel} {e['tail']}", layer=e["layer"], n_sources=e.get("n_sources", 1),
                        conflicting=e.get("conflicting_sources", False), study=study,
                        source_title=first.get("title"), source_publisher=first.get("publisher"), source_url=first.get("url"),
                        evidence=e["sources"][0]["evidence"] if e.get("sources") else None,
                        general_only=bool(types & {"Medication", "Supplement", "Treatment"}),
                        _terms={_stem(x) for x in _tokens(f"{e['head']} {e['tail']}")},
                        _rel_terms={_stem(x) for x in _tokens(rel)}))
    return out


@lru_cache(maxsize=1)
def load_graph() -> list[dict]:
    if using_new_graph():
        return _load_new_graph()
    if not config.KG_PATH.exists():
        return []
    triples = json.loads(config.KG_PATH.read_text())
    out = []
    for i, t in enumerate(triples, 1):
        rel = t["relation"].replace("_", " ")
        out.append(dict(id=f"KG{i}", head=t["head"], relation=rel, tail=t["tail"], head_type=t.get("head_type"),
                        tail_type=t.get("tail_type"), head_cui=t.get("head_cui"), tail_cui=t.get("tail_cui"),
                        text=f"{t['head']} {rel} {t['tail']}",
                        layer="guidance", study=None, source_url=None, source_title=None, source_publisher=None,
                        evidence=None, n_sources=1, conflicting=False,
                        general_only=t.get("head_type") in BACKGROUND_ONLY_TYPES or t.get("tail_type") in BACKGROUND_ONLY_TYPES,
                        _terms={_stem(x) for x in _tokens(f"{t['head']} {t['tail']}")},
                        _rel_terms={_stem(x) for x in _tokens(rel)}))
    return out


@lru_cache(maxsize=1)
def load_sources() -> list[dict]:
    if not config.SOURCES_PATH.exists():
        return []
    return json.loads(config.SOURCES_PATH.read_text())["sources"]


def source_by_id(sid: str):
    return next((s for s in load_sources() if s["id"] == sid), None)


@lru_cache(maxsize=1)
def _by_id() -> dict:
    return {f["id"]: f for f in load_graph()}


def fact_by_id(fid: str):
    return _by_id().get(fid)


def _score(fact: dict, terms: set[str]) -> float:
    hit = len(fact["_terms"] & terms)
    if not hit:
        return 0.0
    score = hit / (len(fact["_terms"]) ** 0.5) + 0.2 * len(fact["_rel_terms"] & terms)
    if fact["tail_type"] in ("symptom", "condition") or fact["head_type"] in ("symptom", "lifestyle factor", "intervention"):
        score += 0.15                     # prefer facts about symptoms and everyday factors
    if fact["general_only"]:
        score -= 0.3                      # medication facts rank low and are background only
    return score


def _tautology(f: dict) -> bool:
    """Skip uninformative triples such as 'hot flushes contains hot flushes'."""
    h, t = f["head"].lower(), f["tail"].lower()
    return h == t or (f["relation"] in ("contains", "is a type of") and (h in t or t in h))


def search(query: str, k: int = 6) -> dict:
    """Return the top-k knowledge-graph facts and the matching source pages for a question."""
    terms = expand(query)
    graph = load_graph()
    want_research = bool(RESEARCH_QUERY.search(query))
    pool = [f for f in graph if not _tautology(f) and (f["layer"] == "guidance" or want_research)]
    ranked = sorted(((f, _score(f, terms) + (0.1 * min(f["n_sources"], 3))) for f in pool), key=lambda x: -x[1])
    facts = []
    for f, s in ranked:
        if s <= 0.35 or len(facts) >= k:
            continue
        item = dict(id=f["id"], fact=f["text"], layer=f["layer"], head_type=f["head_type"], tail_type=f["tail_type"],
                    general_only=f["general_only"])
        if f.get("source_url"):
            item.update(source=f"{f['source_publisher']}: {f['source_title']}", evidence=f["evidence"],
                        independent_sources=f["n_sources"])
        if f["layer"] == "research":
            item.update(study=f["study"], how_to_use="Single-study finding, not an approved recommendation: say 'one study "
                        "found ...', give the study size, and suggest discussing it with a clinician.")
        if f.get("conflicting"):
            item["sources_disagree"] = True
        facts.append(item)
    q = query.lower()
    pages = []
    for s in load_sources():
        if any(topic in q for topic in s["topics"]) or any(_stem(t) in terms for topic in s["topics"] for t in _tokens(topic)):
            pages.append(dict(id=s["id"], title=s["title"], url=s["url"]))
    if using_new_graph():
        note = ("Each fact has its source and the sentence it comes from; cite it as [KG#] (the app links the source). "
                "Facts with layer 'research' come from single clinical trials: only use them when she asks about research, "
                "framed as 'one study found', never as proven or approved. Facts marked general_only involve medications, "
                "supplements or treatments: general information only, never advice for this user.")
        if not want_research:
            note += " Research-layer facts were not searched (she did not ask about research)."
        return dict(query=query, facts=facts, source_pages=pages[:3], note=note)
    note = ("Knowledge-graph facts are UMLS-normalized triples without their original document, cite them as [KG#]. "
            "Cite a source page [S#] for general statements on its topic. Facts marked general_only are background "
            "about medications or supplements: never present them as advice for this user.")
    if not graph:
        note = "The knowledge graph file is missing; answer only from source pages and say evidence is limited."
    return dict(query=query, facts=facts, source_pages=pages[:3], note=note)


def citations_in(text: str) -> list[dict]:
    """Turn [KG#] and [S#] tags in a reply into displayable source entries (unknown ids are dropped)."""
    out, seen = [], set()
    for tag in re.findall(r"\[((?:KG|S)\d+)\]", text or ""):
        if tag in seen:
            continue
        seen.add(tag)
        if tag.startswith("S"):
            s = source_by_id(tag)
            if s:
                out.append(dict(id=tag, title=s["title"], url=s["url"]))
        else:
            f = fact_by_id(tag)
            if f and f.get("source_url"):
                label = "Research (one clinical trial)" if f["layer"] == "research" else f["source_publisher"]
                out.append(dict(id=tag, title=f"{label}: {f['source_title']}", url=f["source_url"], layer=f["layer"]))
            elif f:
                out.append(dict(id=tag, title=f"MenoEase knowledge graph: {f['text']}", url=None))
    return out


def unknown_citations(text: str) -> list[str]:
    tags = re.findall(r"\[((?:KG|S)\d+)\]", text or "")
    return [t for t in tags if (source_by_id(t) if t.startswith("S") else fact_by_id(t)) is None]
