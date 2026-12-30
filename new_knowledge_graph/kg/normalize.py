"""Step 3: turn surface names into concepts and merge duplicates, without manual harmonization.

  1. clean names (strip "(HRT)"-style parentheses, keep them as synonyms; fix case and whitespace);
  2. one type per name (majority vote over its triples);
  3. UMLS: names that map to the same CUI become one concept;
  4. names UMLS can't map: an LLM may merge each one into an EXISTING concept from a short list of similar names.
     The answer must be an index from that list (the old pipeline let the LLM free-type names, ~10% hallucinated),
     and every merge is written to output/merges.csv for review.
"""
import difflib
import re
from collections import Counter, defaultdict

from . import config, llm, umls

DIRECTION = {"loss", "lack", "low", "lower", "decrease", "decreased", "decline", "reduced", "reduction", "deficiency",
             "high", "higher", "increase", "increased", "elevated", "excess", "gain", "risk", "no", "not", "non", "without"}
GROUP_WORDS = {"women", "woman", "people", "patients", "population", "adults", "aged", "care", "management", "treatment",
               "therapy", "symptom", "symptoms", "test", "screening"}


def mergeable(a: str, b: str) -> bool:
    """Hard rules an LLM merge must pass: same direction words, same numbers, and no adding 'women'/'care'/'therapy'
    ("Perimenopausal Women" is not "Perimenopause"; "Loss of Bone Density" is not "Bone Density")."""
    wa, wb = set(re.findall(r"[a-z]+", a.lower())), set(re.findall(r"[a-z]+", b.lower()))
    if (wa & DIRECTION) != (wb & DIRECTION):
        return False
    if set(re.findall(r"\d+", a)) != set(re.findall(r"\d+", b)):
        return False
    if (wa & GROUP_WORDS) != (wb & GROUP_WORDS):
        return False
    return True


MERGE_SYSTEM = """You normalize concept names in a menopause knowledge graph.
For each TERM you get numbered CANDIDATE concepts. Answer with the number of the candidate that means EXACTLY the same
thing (a synonym, spelling variant, singular/plural, or abbreviation), or 0 if none does. A broader, narrower or merely
related concept is NOT the same (e.g. "Night Sweats" is not "Hot Flashes"; "Estradiol" is not "Hormone Replacement Therapy").
Return JSON: {"answers": [{"term_id": 1, "candidate": 0}, ...]}"""


def clean_name(name: str) -> tuple[str, list[str]]:
    syn = re.findall(r"\(([^)]{1,40})\)", name)
    base = re.sub(r"\s*\([^)]*\)", "", name)
    base = re.sub(r"\s+", " ", base).strip(" .,;:-")
    if base.isupper() and len(base) > 5:
        base = base.title()
    elif base and base[0].islower():
        base = base[0].upper() + base[1:]
    return base, [s.strip() for s in syn]


def _singular(w: str) -> str:
    if len(w) <= 4 or w.endswith(("ss", "us", "is", "sis")):
        return w
    if w.endswith(("shes", "ches", "xes", "sses")):
        return w[:-2]                                     # flashes -> flash
    if w.endswith("ies"):
        return w[:-3] + "y"                               # therapies -> therapy
    return w[:-1] if w.endswith("s") else w


def key_of(name: str) -> str:
    """Matching key: lower case, punctuation removed, plurals folded ("Hot Flashes" == "hot flash")."""
    k = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return " ".join(_singular(w) for w in k.split())


def run(triples: list[dict]) -> tuple[list[dict], dict, list[dict]]:
    """Returns (triples with concept ids, concepts {id: {...}}, merge log)."""
    # 1-2. surface names, synonyms and majority type
    type_votes, synonyms, display = defaultdict(Counter), defaultdict(set), {}
    for t in triples:
        for side in ("head", "tail"):
            name, syn = clean_name(t[side])
            t[side + "_clean"] = name
            k = key_of(name)
            display.setdefault(k, name)
            type_votes[k][t[side + "_type"] or "Condition"] += 1
            synonyms[k].update([t[side]] + syn)
    node_type = {k: v.most_common(1)[0][0] for k, v in type_votes.items()}

    # 3. UMLS
    cui_of, info = {}, {}
    if umls.available():
        print(f"Mapping {len(display)} names to UMLS...")
        for i, (k, name) in enumerate(sorted(display.items()), 1):
            m = umls.map_concept(name, node_type[k])
            if m["cui"]:
                cui_of[k] = m["cui"]
                info[m["cui"]] = m
            if i % 100 == 0:
                print(f"  {i}/{len(display)} ({len(cui_of)} mapped)")
    else:
        print("UMLS_API_KEY not set: skipping UMLS mapping (concepts merged by name only).")

    # concept id per name: CUI if mapped, else the name key
    concept_of = {k: (cui_of.get(k) or "N:" + k) for k in display}
    merges = []
    for k, cid in concept_of.items():
        if cid.startswith("C"):
            members = [kk for kk, c in concept_of.items() if c == cid and kk != k]
            if members and k == sorted([k] + members)[0]:
                merges.append(dict(kind="umls", concept=cid, umls_name=info[cid]["umls_name"],
                                   names=" | ".join(display[x] for x in sorted([k] + members))))

    # 4. LLM merge of unmapped names into existing concepts (validated indices only)
    unmapped = [k for k, c in concept_of.items() if c.startswith("N:")]
    all_names = {k: display[k] for k in display}
    batch = []
    for k in unmapped:
        cands = [kk for kk in difflib.get_close_matches(k, [x for x in all_names if x != k], n=6, cutoff=0.6)
                 if (node_type.get(kk) == node_type.get(k) or concept_of[kk].startswith("C"))
                 and (node_type.get(kk) == "Population") == (node_type.get(k) == "Population")
                 and mergeable(display[k], display[kk])]
        if cands:
            batch.append((k, cands))
    for i in range(0, len(batch), 25):
        part = batch[i:i + 25]
        prompt = "\n\n".join(f"TERM {j}: {display[k]}\n" + "\n".join(f"  {n}. {display[c]}" for n, c in enumerate(cands, 1))
                             for j, (k, cands) in enumerate(part, 1))
        out = llm.json_call(MERGE_SYSTEM, prompt, cache_ns="merge", model=config.MERGE_MODEL)
        for a in out.get("answers", []) if isinstance(out, dict) else []:
            try:
                j, n = int(a.get("term_id")), int(a.get("candidate"))
            except (TypeError, ValueError):
                continue
            if not (1 <= j <= len(part)) or not (1 <= n <= len(part[j - 1][1])):
                continue                                    # out-of-range answer: ignored, never invented
            k, target = part[j - 1][0], part[j - 1][1][n - 1]
            if concept_of[k].startswith("N:") and concept_of[target] != concept_of[k]:
                merges.append(dict(kind="llm", concept=concept_of[target], umls_name=info.get(concept_of[target], {}).get("umls_name", ""),
                                   names=f"{display[k]} -> {display[target]}"))
                old = concept_of[k]
                for kk, c in list(concept_of.items()):
                    if c == old:
                        concept_of[kk] = concept_of[target]

    # concepts: readable name = most frequent surface name among members
    members = defaultdict(list)
    for k, cid in concept_of.items():
        members[cid].append(k)
    freq = Counter()
    for t in triples:
        freq[key_of(t["head_clean"])] += 1
        freq[key_of(t["tail_clean"])] += 1
    concepts = {}
    for cid, ks in members.items():
        best = max(ks, key=lambda x: (freq[x], -len(display[x])))
        types = Counter()
        for x in ks:
            types[node_type[x]] += freq[x]
        m = info.get(cid, {})
        concepts[cid] = dict(id=cid, name=display[best], type=types.most_common(1)[0][0], cui=cid if cid.startswith("C") else None,
                             umls_name=m.get("umls_name"), semantic_types=m.get("semantic_types", []), umls_match=m.get("match"),
                             synonyms=sorted({s for x in ks for s in synonyms[x] if s} - {display[best]}))
    for t in triples:
        t["head_id"] = concept_of[key_of(t["head_clean"])]
        t["tail_id"] = concept_of[key_of(t["tail_clean"])]
    return triples, concepts, merges
