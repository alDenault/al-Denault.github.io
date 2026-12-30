"""Step 2: extract triples from each document chunk with an LLM, then VERIFY each one against the source text.

Improvements over the first graph (knowledge_graph/2.0_extract_structured.ipynb):
  * every triple carries the sentence that supports it (evidence), copied from the text;
  * code checks that the evidence really is in the source (fuzzy match) and that head and tail are mentioned in it;
    anything else is dropped and logged in output/dropped.csv (the old pipeline only asked the LLM to self-check);
  * relations come from a controlled vocabulary with explicit uncertain ("may_") and negative forms, so
    "no significant difference" results are kept instead of lost;
  * research (trial) chunks are extracted as findings of that one study, never as general facts.
"""
import difflib
import re

from . import config, llm

TYPES = ", ".join(config.NODE_TYPES)
RELS = ", ".join(config.RELATIONS)

SYSTEM = f"""You are an expert medical knowledge graph constructor specializing in menopause and women's health.
Extract ALL relevant concepts and relationships stated in the TEXT BLOCK as knowledge triples.

STEPS
1. Terminology: find concepts of these types: {TYPES}. Map synonyms to one standard English name
   (e.g. "HRT", "hormone therapy", "MHT" -> "Hormone Replacement Therapy"; "hot flushes" -> "Hot Flashes").
   Use the same name every time a concept appears. No abbreviations in parentheses.
2. Relations: use ONLY these relations: {RELS}.
   Use "may_" forms for possible / some-people / conditional statements, and "does_not_..." or "no_effect_on" for
   negative findings. Keep the meaning faithful: "can help some women" -> may_reduce, not reduces.
3. Evidence: for every triple copy the ONE sentence (or list item) from the TEXT BLOCK that states it, verbatim.
4. Verify: discard any triple that the text does not explicitly state or clearly imply.

OUTPUT: JSON object {{"triples": [{{"head": "", "head_type": "", "relation": "", "tail": "", "tail_type": "",
"evidence": ""}}]}}. If nothing qualifies: {{"triples": []}}."""

RESEARCH_NOTE = """
This TEXT BLOCK describes ONE clinical trial. Extract what THIS study tested and found:
- intervention -> outcome relations from the results; use "no_effect_on" when the analysis was not statistically
  significant, and "may_reduce"/"may_improve" (not "reduces"/"improves") when it was significant: one trial is not proof;
- include the population studied when stated (e.g. Postmenopausal Women) with relation "occurs_during" or as head type
  Population only if clearly stated;
- the evidence is the outcome/analysis line (or summary sentence) that supports the triple.
Do not add general knowledge that is not in this text."""

RELATION_SYNONYMS = {
    "alleviates": "reduces", "mitigates": "reduces", "decreases": "reduces", "lowers": "reduces", "relieves": "reduces",
    "eases": "reduces", "may_mitigate": "may_reduce", "may_alleviate": "may_reduce", "may_relieve": "may_reduce",
    "helps": "may_improve", "may_help": "may_improve", "helps_with": "may_improve", "benefits": "may_improve",
    "is_a_symptom_of": "is_symptom_of", "symptom_of": "is_symptom_of", "symptom": "is_symptom_of",
    "is_type_of": "is_a_type_of", "type_of": "is_a_type_of", "related_to": "is_associated_with",
    "associated_with": "is_associated_with", "linked_to": "is_associated_with", "affects": "is_associated_with",
    "contributes_to": "may_cause", "leads_to": "causes", "results_in": "causes", "can_cause": "may_cause",
    "raises_risk_of": "increases_risk_of", "increases_the_risk_of": "increases_risk_of",
    "does_not_increase_risk": "does_not_increase_risk_of", "has_no_effect_on": "no_effect_on",
    "not_effective_for": "no_effect_on", "worsen": "worsens", "aggravates": "worsens", "exacerbates": "worsens",
    "treat": "treats", "used_to_treat": "treats", "prevent": "prevents", "can_trigger": "may_trigger",
}


RELATION_SYNONYMS.update({
    "is_not_recommended_for": "not_recommended_for", "is_recommended_for": "recommended_for",
    "does_not_prevent": "no_effect_on", "does_not_treat": "no_effect_on", "does_not_help": "no_effect_on",
    "does_not_improve": "no_effect_on", "does_not_have_effect_on": "no_effect_on", "does_not_affect": "no_effect_on",
    "does_not_increase": "does_not_increase_risk_of", "does_not_cause": "no_effect_on",
    "may_not_be_safe": "may_be_unsafe_for", "may_not_be_safe_for": "may_be_unsafe_for", "is_not_safe_for": "may_be_unsafe_for",
    "may_be_unsafe": "may_be_unsafe_for", "is_unsafe_for": "may_be_unsafe_for",
    "may_lower": "may_reduce", "lowers_risk_of": "reduces", "may_lower_risk_of": "may_reduce",
    "may_protect_against": "may_prevent", "protects_against": "prevents", "may_aggravate": "may_worsen",
    "is_used_to_treat": "treats", "used_for": "treats", "may_be_used_to_treat": "may_treat",
    "may_be_sign_of": "is_symptom_of", "is_sign_of": "is_symptom_of", "is_leading_cause_of": "causes",
})
PASSIVE = {"caused": "causes", "triggered": "triggers", "treated": "treats", "reduced": "reduces", "relieved": "reduces",
           "alleviated": "reduces", "improved": "improves", "worsened": "worsens", "prevented": "prevents",
           "aggravated": "worsens", "measured": "measures", "increased": "increases_risk_of", "affected": "is_associated_with"}


def canonical_relation_swap(rel: str) -> tuple[str, bool]:
    """(canonical relation, swap head and tail?). Passive forms are turned active, as in the first graph's
    relation standardizer: 'is_caused_by' -> 'causes' with head and tail swapped; 'may_be_caused_by' -> 'may_cause'."""
    r = re.sub(r"[^a-z_]", "", (rel or "").strip().lower().replace(" ", "_").replace("-", "_"))
    m = re.fullmatch(r"(may_)?(?:be_|is_|are_|can_be_)?(\w+?)_by", r)
    if m and m.group(2) in PASSIVE:
        active = PASSIVE[m.group(2)]
        may = {"causes": "may_cause", "triggers": "may_trigger", "treats": "may_treat", "reduces": "may_reduce",
               "improves": "may_improve", "worsens": "may_worsen", "prevents": "may_prevent",
               "increases_risk_of": "may_increase_risk_of"}
        if m.group(1) and active in may:
            active = may[active]
        return active, True
    return canonical_relation(r), False


def canonical_relation(rel: str) -> str:
    r = re.sub(r"[^a-z_]", "", (rel or "").strip().lower().replace(" ", "_").replace("-", "_"))
    if r in config.RELATIONS or r in config.EXTRA_RELATIONS:
        return r
    return RELATION_SYNONYMS.get(r, "is_associated_with")


def canonical_type(t: str) -> str | None:
    t = (t or "").strip().title()
    if t in config.NODE_TYPES:
        return t
    return config.TYPE_MAP.get(t, "Condition" if not t else t)


def chunks(doc: dict) -> list[dict]:
    """Split a document into overlapping chunks on line boundaries."""
    text, out, start, k = doc["text"], [], 0, 0
    while start < len(text):
        end = min(len(text), start + config.CHUNK_CHARS)
        if end < len(text):
            nl = text.rfind("\n", start + config.CHUNK_CHARS // 2, end)
            end = nl if nl > 0 else end
        title = doc.get("title", "")
        if doc["layer"] == "research":                     # every trial chunk knows what was tested and on whom
            title += " | Interventions: " + ", ".join(doc.get("interventions") or []) + " | Conditions: " + ", ".join(doc.get("conditions") or [])
        out.append(dict(chunk_id=f"{doc['doc_id']}#{k}", doc_id=doc["doc_id"], layer=doc["layer"], text=text[start:end], title=title))
        if end >= len(text):
            break
        start, k = max(end - config.CHUNK_OVERLAP, start + 1), k + 1
    return out


def _norm(s: str) -> str:
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", re.sub(r"^#+\s*", "", s)).strip(" .;:")


def _candidates(chunk_text: str) -> list[str]:
    """Sentences, whole lines, and runs of 2-3 consecutive lines (a lead-in like 'Symptoms include:' + a bullet)."""
    lines = [ln.strip() for ln in chunk_text.split("\n") if ln.strip()]
    out = [s for s in re.split(r"(?<=[.!?])\s+|\n+", chunk_text) if s.strip()] + lines
    for n in (2, 3):
        out += [" ".join(lines[i:i + n]) for i in range(len(lines) - n + 1)]
    for i, ln in enumerate(lines):                       # lead-in line + any later bullet of the same list
        if ln.rstrip().endswith(":"):
            out += [ln + " " + nxt for nxt in lines[i + 1:i + 12]]
    return out


def find_evidence(evidence: str, chunk_text: str) -> str | None:
    """Return the source text matching the quoted evidence, or None if it is not in the text."""
    ev = _norm(evidence)
    if len(ev) < 12:
        return None
    src = _norm(chunk_text)
    sentences = _candidates(chunk_text)
    if ev in src:
        for s in sorted(sentences, key=len):                 # the shortest source span containing it
            if ev in _norm(s):
                return re.sub(r"^#+\s*", "", s.strip())
        return evidence.strip()
    best, score = None, 0.0
    for s in sentences:
        ns = _norm(s)
        if abs(len(ns) - len(ev)) > max(40, len(ev)):
            continue
        r = difflib.SequenceMatcher(None, ev, ns).ratio()
        if r > score:
            best, score = s.strip(), r
    return best if score >= config.EVIDENCE_MATCH else None


SPELLING = {"ageing": "aging", "oestrogen": "estrogen", "flushes": "flashes", "flush": "flash", "haemorrhage": "hemorrhage",
            "anaemia": "anemia", "behaviour": "behavior", "tumour": "tumor", "fibre": "fiber", "menopausal": "menopause",
            "postmenopausal": "postmenopause", "perimenopausal": "perimenopause"}


def _words(s: str) -> set[str]:
    words = re.findall(r"[a-z]{4,}", (s or "").lower())
    return {SPELLING.get(w, w)[:5] for w in words}


SYN_HINTS = {"hormone replacement therapy": "hrt hormone therapy mht estrogen oestrogen", "hot flashes": "flush flushes flashes vasomotor",
             "postmenopausal women": "menopause postmenopausal women", "insomnia": "sleep sleeping", "sleep disturbance": "sleep sleeping"}


def mentions(concept: str, evidence: str) -> bool:
    """Is the concept (or an obvious variant) mentioned in the evidence sentence? Lenient: any shared word stem."""
    c = concept.lower()
    words = _words(c) | _words(SYN_HINTS.get(c, ""))
    return bool(words & _words(evidence)) or c in evidence.lower()


def context_for(sentence: str, chunk: dict) -> str:
    """The evidence plus what frames it on the page: the nearest heading, a list lead-in line, and the page title.
    A bullet like 'Vaginal dryness...' under 'Symptoms of menopause' supports 'Vaginal Dryness is_symptom_of Menopause'."""
    lines = [ln.strip() for ln in chunk["text"].split("\n")]
    first = _norm(sentence)[:60]
    idx = next((i for i, ln in enumerate(lines) if first and first[:40] in _norm(ln)), None)
    frame = [chunk.get("title", "")]
    if idx is not None:
        for ln in reversed(lines[:idx]):
            if ln.startswith("## ") or ln.startswith("Outcome ("):     # page heading, or the trial outcome above its analyses
                frame.append(ln[3:] if ln.startswith("## ") else ln)
                break
        for ln in reversed(lines[max(0, idx - 12):idx]):
            if ln.endswith(":"):
                frame.append(ln)
                break
    return sentence + " || " + " | ".join(frame)


POSITIVE_EFFECT = {"reduces", "may_reduce", "improves", "may_improve", "treats", "may_treat", "prevents", "may_prevent",
                   "worsens", "may_worsen", "increases_risk_of", "may_increase_risk_of"}


CITATION = re.compile(r"\bet al\b|\bdoi\b|\bPMID\b|\b(19|20)\d\d;\s*\d+|\b[A-Z][a-z]+ [A-Z]{1,2}, [A-Z][a-z]+ [A-Z]{1,2}\b")


def looks_like_citation(sentence: str, chunk_text: str = "") -> bool:
    """Reference-list entries ('Lei L, Hui S, Chen Y, et al. Effect of ...') are titles of papers, not statements.
    Checks the whole source line the quote came from, since the quote often starts after 'et al.'."""
    if CITATION.search(sentence or ""):
        return True
    key = _norm(sentence)[:50]
    for line in (chunk_text or "").split("\n"):
        if key and key[:40] in _norm(line):
            return bool(CITATION.search(line))
    return False


GENERIC_HEADS = {"intervention", "treatment", "placebo", "study", "trial", "drug", "participants", "group"}


def _tested_by_trial(t: dict, chunk: dict) -> str | None:
    """A trial finding must go FROM something the trial tested (one of its interventions, or named in its title)
    TO an outcome. 'Month 18 --may_improve--> BMD' or 'Postmenopausal Women --occurs_during--> Breast Cancer' are not findings."""
    head = t["head"].lower()
    if head in GENERIC_HEADS or t["relation"] == "occurs_during":
        return "trial fact does not start from a tested intervention"
    tested = chunk.get("title", "")                       # trial title + 'Interventions: ...' + conditions
    if mentions(t["head"], tested.split("| Conditions:")[0]):
        return None
    return "trial fact does not start from a tested intervention"


def _check_significance(t: dict, sentence: str) -> str | None:
    """Trial results: the relation must agree with the reported significance. A non-significant result can only be
    'no_effect_on' (corrected automatically); a significant one can't be 'no_effect_on' (dropped)."""
    s = sentence.lower()
    if "not statistically significant" in s and t["relation"] in POSITIVE_EFFECT:
        t["relation_corrected_from"] = t["relation"]
        t["relation"] = "no_effect_on"
    elif "(statistically significant)" in s and t["relation"] == "no_effect_on":
        return "relation contradicts reported significance"
    return None


def extract_chunk(chunk: dict) -> tuple[list[dict], list[dict]]:
    system = SYSTEM + (RESEARCH_NOTE if chunk["layer"] == "research" else "")
    out = llm.json_call(system, "TEXT BLOCK:\n" + chunk["text"], cache_ns="extract")
    kept, dropped = [], []
    for t in out.get("triples", []) if isinstance(out, dict) else []:
        if not isinstance(t, dict) or not t.get("head") or not t.get("tail"):
            continue
        rel, swap = canonical_relation_swap(t.get("relation", ""))
        h, ht, ta, tt = str(t["head"]).strip(), canonical_type(t.get("head_type")), str(t["tail"]).strip(), canonical_type(t.get("tail_type"))
        if swap:
            h, ht, ta, tt = ta, tt, h, ht
        t = dict(head=h, head_type=ht, relation_raw=str(t.get("relation", "")), relation=rel, tail=ta, tail_type=tt,
                 evidence=str(t.get("evidence", "")).strip(), chunk_id=chunk["chunk_id"], doc_id=chunk["doc_id"],
                 layer=chunk["layer"])
        if ht is None or tt is None:
            dropped.append(dict(t, reason="not a medical concept type (e.g. a time frame)"))
            continue
        sentence = find_evidence(t["evidence"], chunk["text"])
        reason = None
        if sentence is None:
            reason = "evidence not found in source"
        elif chunk["layer"] == "guidance" and not (mentions(t["head"], sentence) or mentions(t["tail"], sentence)):
            # (trial analysis lines name neither drug nor outcome: for trials only the outcome-heading check below applies)
            reason = "neither head nor tail mentioned in evidence"
        elif not (mentions(t["head"], context_for(sentence, chunk)) and mentions(t["tail"], context_for(sentence, chunk))):
            reason = "head or tail not mentioned in evidence or its heading"
        elif t["head"].lower() == t["tail"].lower():
            reason = "head equals tail"
        if not reason and t["layer"] == "research":
            reason = _check_significance(t, sentence)
        if reason:
            dropped.append(dict(t, reason=reason))
        else:
            t["evidence"] = sentence
            kept.append(t)
    return kept, dropped


CHECK_SYSTEM = """You check facts extracted for a menopause knowledge graph. Each item has a SENTENCE from a health
source and a CLAIM written as: head --relation--> tail. Decide for each item:
- "supported": the sentence states or clearly implies exactly this claim, in this direction.
- "reversed": the sentence supports the same claim with head and tail swapped
  (e.g. sentence "Sleep problems may be worse if you have night sweats", claim "Sleep Problems --may_worsen--> Night Sweats").
- "unsupported": the sentence says something different (a different subject, e.g. TREATING night sweats improves sleep
  is not "Night Sweats --may_reduce--> Sleep Problems"; an opposite effect; a stronger certainty than stated; or unrelated).
CONTEXT shows where the sentence sits: the page or trial title (with the trial's interventions and conditions), the
section heading or trial outcome above it, and a list lead-in such as "Symptoms include:". Read the sentence WITH its
context: a bullet "Vaginal dryness" under "Symptoms of menopause" supports "Vaginal Dryness --is_symptom_of--> Menopause";
a trial line "Analysis: ...; p = 0.007 (statistically significant)" under the outcome "New vertebral fractures" in a
teriparatide trial supports "Teriparatide --may_reduce--> New Vertebral Fractures".
Return JSON: {"results": [{"id": 1, "verdict": "supported"}, ...]}"""


def meaning_check(triples: list[dict], chunk_by_id: dict) -> tuple[list[dict], list[dict]]:
    """Second LLM pass (stronger model): does each claim mean what its sentence says? Reversed claims are flipped,
    unsupported ones dropped. This catches what string matching can't (direction errors, changed subjects)."""
    kept, dropped = [], []
    by_doc = {}
    for t in triples:                                  # batch per document: saved answers stay valid when sources change
        by_doc.setdefault(t.get("doc_id", ""), []).append(t)
    batches = [ts[i:i + config.VERIFY_BATCH] for ts in by_doc.values() for i in range(0, len(ts), config.VERIFY_BATCH)]
    for part in batches:
        def ctx(t):
            c = chunk_by_id.get(t["chunk_id"])
            return context_for(t["evidence"], c).split(" || ", 1)[1] if c else ""
        lines = [f"{n}. SENTENCE: {t['evidence']}\n   CONTEXT: {ctx(t)}\n   CLAIM: {t['head']} --{t['relation']}--> {t['tail']}"
                 for n, t in enumerate(part, 1)]
        out = llm.json_call(CHECK_SYSTEM, "\n".join(lines), cache_ns="check", model=config.VERIFY_MODEL)
        verdicts = {}
        for r in out.get("results", []) if isinstance(out, dict) else []:
            try:
                verdicts[int(r.get("id"))] = str(r.get("verdict", "")).lower()
            except (TypeError, ValueError):
                continue
        for n, t in enumerate(part, 1):
            v = verdicts.get(n, "supported")             # no answer for an item: keep it (string checks already passed)
            if v == "reversed":
                t["head"], t["tail"], t["head_type"], t["tail_type"] = t["tail"], t["head"], t["tail_type"], t["head_type"]
                t["reversed_by_check"] = True
                kept.append(t)
            elif v == "unsupported":
                dropped.append(dict(t, reason="meaning check: claim not supported by the sentence"))
            else:
                kept.append(t)
    return kept, dropped


def run(docs: list[dict]) -> tuple[list[dict], list[dict]]:
    all_kept, all_dropped = [], []
    cs = [c for d in docs for c in chunks(d)]
    print(f"Extracting triples from {len(cs)} chunks ({len(docs)} documents) with {config.MODEL}...")
    for i, c in enumerate(cs, 1):
        k, d = extract_chunk(c)
        all_kept += k
        all_dropped += d
        if i % 10 == 0 or i == len(cs):
            print(f"  {i}/{len(cs)} chunks: {len(all_kept)} triples kept, {len(all_dropped)} dropped")
    print(f"Meaning check of {len(all_kept)} triples with {config.VERIFY_MODEL}...")
    chunk_by_id = {c["chunk_id"]: c for c in cs}
    all_kept, more = meaning_check(all_kept, chunk_by_id)
    all_dropped += more
    # Final filters (after the meaning check, so its saved answers stay valid and reruns cost nothing)
    final = []
    for t in all_kept:
        reason = None
        if t["layer"] == "guidance" and looks_like_citation(t["evidence"], chunk_by_id.get(t["chunk_id"], {}).get("text", "")):
            reason = "evidence is a reference-list citation, not a statement"
        elif t["layer"] == "research":
            reason = _tested_by_trial(t, chunk_by_id.get(t["chunk_id"], {}))
        if reason:
            all_dropped.append(dict(t, reason=reason))
        else:
            final.append(t)
    print(f"  final filters: {len(all_kept) - len(final)} more dropped (citations, trial facts not about a tested intervention)")
    all_kept = final
    print(f"  {len(all_kept)} kept ({sum(1 for t in all_kept if t.get('reversed_by_check'))} reversed to the correct direction), "
          f"{len(more)} dropped as not supported")
    return all_kept, all_dropped
