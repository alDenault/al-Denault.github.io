"""UMLS mapping through the NLM UTS REST API (needs UMLS_API_KEY in MenoEase/.env).

Improvement over knowledge_graph/3.0_umls_mapping.ipynb (which took the first search hit): we look at up to 5
candidates, from exact -> normalized -> word search, and accept the first one whose UMLS SEMANTIC TYPE fits the node
type (a Symptom must map to e.g. "Sign or Symptom", not to a drug). Every lookup is cached in cache/umls/.
"""
import json
import re
import time

from . import config

BASE = "https://uts-ws.nlm.nih.gov/rest"
SEARCH_TYPES = ["exact", "normalizedString", "words"]

CONDITION_LIKE = {"Disease or Syndrome", "Sign or Symptom", "Finding", "Pathologic Function", "Mental or Behavioral Dysfunction",
                  "Neoplastic Process", "Injury or Poisoning", "Anatomical Abnormality", "Acquired Abnormality",
                  "Congenital Abnormality", "Cell or Molecular Dysfunction"}
SUBSTANCE = {"Pharmacologic Substance", "Clinical Drug", "Organic Chemical", "Hormone", "Steroid", "Antibiotic",
             "Biologically Active Substance", "Vitamin", "Element, Ion, or Isotope", "Inorganic Chemical",
             "Amino Acid, Peptide, or Protein", "Immunologic Factor", "Chemical Viewed Functionally", "Chemical"}
ACTIVITY = {"Therapeutic or Preventive Procedure", "Health Care Activity", "Daily or Recreational Activity", "Behavior",
            "Individual Behavior", "Social Behavior", "Activity", "Educational Activity", "Occupational Activity",
            "Medical Device", "Diagnostic Procedure", "Laboratory Procedure"}
FUNCTION = {"Organism Function", "Physiologic Function", "Mental Process", "Organ or Tissue Function", "Cell Function",
            "Clinical Attribute", "Organism Attribute", "Quantitative Concept", "Qualitative Concept",
            "Laboratory or Test Result", "Temporal Concept", "Functional Concept"}
COMPATIBLE = {
    "Symptom": CONDITION_LIKE | {"Organism Function", "Mental Process"},
    "Condition": CONDITION_LIKE,
    "Risk Factor": CONDITION_LIKE | {"Individual Behavior", "Behavior"} | SUBSTANCE,
    "Life Stage": FUNCTION | {"Finding", "Age Group", "Population Group"},
    "Biomarker": FUNCTION | SUBSTANCE | {"Laboratory Procedure", "Diagnostic Procedure", "Body Substance", "Finding"},
    "Medication": SUBSTANCE | {"Therapeutic or Preventive Procedure"},
    "Supplement": SUBSTANCE | {"Food", "Plant", "Fungus"},
    "Treatment": ACTIVITY | SUBSTANCE,
    "Intervention": ACTIVITY | SUBSTANCE,
    "Lifestyle Factor": ACTIVITY | {"Food", "Finding"} | SUBSTANCE,
    "Food": {"Food", "Plant", "Organic Chemical", "Vitamin", "Element, Ion, or Isotope", "Fungus"},
    "Outcome": FUNCTION | CONDITION_LIKE,
    "Population": {"Population Group", "Age Group", "Patient or Disabled Group", "Group", "Professional or Occupational Group",
                   "Family Group", "Finding"},
}


def available() -> bool:
    return bool(config.UMLS_API_KEY)


def _get(path: str, params: dict, cache_key: str):
    f = config.CACHE_DIR / "umls" / (re.sub(r"[^a-zA-Z0-9_-]", "_", cache_key)[:150] + ".json")
    if f.exists():
        return json.loads(f.read_text())
    import requests
    f.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            r = requests.get(BASE + path, params=dict(params, apiKey=config.UMLS_API_KEY), timeout=30)
            if r.status_code == 404:
                data = {}
                break
            r.raise_for_status()
            data = r.json()
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    time.sleep(0.06)                                     # stay well under the 20 requests/second limit
    f.write_text(json.dumps(data))
    return data


def search(term: str, search_type: str) -> list[dict]:
    data = _get("/search/current", dict(string=term, searchType=search_type, returnIdType="concept", pageSize=5),
                f"search_{search_type}_{term.lower()}")
    res = (data.get("result") or {}).get("results") or []
    return [dict(cui=r["ui"], name=r.get("name"), source=r.get("rootSource")) for r in res if r.get("ui") not in (None, "NONE")]


def semantic_types(cui: str) -> list[str]:
    data = _get(f"/content/current/CUI/{cui}", {}, f"cui_{cui}")
    return [s.get("name") for s in (data.get("result") or {}).get("semanticTypes", []) if s.get("name")]


def resembles(term: str, umls_name: str) -> bool:
    import difflib
    a, b = term.lower(), umls_name.lower()
    ta, tb = set(re.findall(r"[a-z0-9]+", a)), set(re.findall(r"[a-z0-9]+", b))
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75 or (ta and ta <= tb and len(tb) <= len(ta) + 1)


def map_concept(name: str, node_type: str) -> dict:
    """Best UMLS concept for (name, type). Returns {cui, umls_name, semantic_types, match} or {cui: None, ...}."""
    allowed = COMPATIBLE.get(node_type)
    fallback = None
    for st in SEARCH_TYPES:
        for c in search(name, st):
            if st == "words" and not resembles(name, c["name"] or ""):
                continue                                 # loose word match that doesn't look like the term
            types = semantic_types(c["cui"])
            if allowed is None or set(types) & allowed:
                return dict(cui=c["cui"], umls_name=c["name"], semantic_types=types, match=st)
            if fallback is None and st == "exact":
                fallback = dict(cui=c["cui"], umls_name=c["name"], semantic_types=types, match="exact_type_mismatch")
    return fallback or dict(cui=None, umls_name=None, semantic_types=[], match=None)
