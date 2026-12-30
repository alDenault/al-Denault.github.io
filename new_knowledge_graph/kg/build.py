"""Step 4: aggregate verified triples into the final graph with full provenance, and write the outputs.

Unlike the first graph, nothing is thrown away to "keep one relation per pair": each distinct
(head, relation, tail, layer) edge is kept with ALL its sources and evidence sentences, a count of how many
independent documents support it, and a flag when sources disagree (e.g. reduces vs no_effect_on).

output/
  triples.json      the graph the agent loads (KG ids are stable within one build)
  concepts.json     concepts with UMLS CUI, preferred name, semantic types, synonyms
  sources.json      every source document (title, publisher, URL, date; NCT id/phase/enrollment for trials)
  merges.csv        every concept merge (UMLS and LLM) for review
  dropped.csv       every extracted triple that failed verification, with the reason
  review_sample.csv random 10% of edges for a manual accuracy check
  report.md         counts and coverage
"""
import csv
import json
import random
from collections import Counter, defaultdict

from . import config

NEGATIVE = {"does_not_reduce", "does_not_increase_risk_of", "no_effect_on", "not_recommended_for", "may_be_unsafe_for"}
POSITIVE_OF = {"does_not_reduce": {"reduces", "may_reduce"}, "no_effect_on": {"reduces", "may_reduce", "improves", "may_improve", "treats", "may_treat"},
               "does_not_increase_risk_of": {"increases_risk_of", "may_increase_risk_of"}, "not_recommended_for": {"recommended_for"},
               "may_be_unsafe_for": {"recommended_for"}}


def build(triples: list[dict], concepts: dict, docs: list[dict]) -> tuple[list[dict], list[dict]]:
    doc_by_id = {d["doc_id"]: d for d in docs}
    edges = defaultdict(lambda: dict(evidence=[]))
    for t in triples:
        if t["head_id"] == t["tail_id"]:
            continue
        key = (t["head_id"], t["relation"], t["tail_id"], t["layer"])
        e = edges[key]
        if all(x["doc_id"] != t["doc_id"] or x["sentence"] != t["evidence"] for x in e["evidence"]):
            e["evidence"].append(dict(doc_id=t["doc_id"], sentence=t["evidence"]))
    pair_rels = defaultdict(set)
    for (h, r, ta, layer) in edges:
        pair_rels[(h, ta)].add(r)
    out = []
    order = sorted(edges, key=lambda k: (k[3] != "guidance", concepts[k[0]]["name"].lower(), k[1], concepts[k[2]]["name"].lower()))
    for i, key in enumerate(order, 1):
        h, r, ta, layer = key
        ev = edges[key]["evidence"]
        rels = pair_rels[(h, ta)]
        conflict = any(x in NEGATIVE and rels & POSITIVE_OF.get(x, set()) for x in rels)
        hc, tc = concepts[h], concepts[ta]
        out.append(dict(
            id=f"KG{i}", layer=layer,
            head=hc["name"], head_type=hc["type"], head_cui=hc["cui"],
            relation=r,
            tail=tc["name"], tail_type=tc["type"], tail_cui=tc["cui"],
            n_sources=len({x["doc_id"] for x in ev}), conflicting_sources=conflict,
            sources=[dict(source_id=x["doc_id"], evidence=x["sentence"]) for x in ev[:5]]))
    used = {s["source_id"] for e in out for s in e["sources"]}
    srcs = [{k: v for k, v in d.items() if k != "text"} for d in docs if d["doc_id"] in used]
    return out, srcs


def write_sources_md(edges, docs):
    """output/SOURCES.md: every source used (with fact counts), every trial, and every page excluded or failed."""
    from . import sources as S
    n = Counter(s["source_id"] for e in edges for s in e["sources"])
    log_path = config.CACHE_DIR / "collect_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    g = [d for d in docs if d["layer"] == "guidance"]
    t = [d for d in docs if d["layer"] == "research"]
    L = ["# Knowledge graph sources", "",
         f"Built from {len(g)} public health web pages (guidance layer) and {len(t)} completed clinical trials with posted "
         "results from ClinicalTrials.gov (research layer). Each fact in triples.json keeps its source id and the sentence it "
         "came from. Page text is used only to extract short facts with one supporting sentence each (non-commercial class project).", "",
         "## Guidance layer: public health web pages", "",
         "| ID | Publisher | Page | Retrieved | Facts |", "|---|---|---|---|---|"]
    for d in sorted(g, key=lambda d: d["doc_id"]):
        L.append(f"| {d['doc_id']} | {d['publisher']} | [{d['title'].replace('|', '/')}]({d['url']}) | {d['retrieved']} | {n.get(d['doc_id'], 0)} |")
    bad = [x for x in log if x["status"] in ("failed", "skipped")]
    L += ["", "## Pages that could not be used", "", "| Publisher | URL | Status | Reason |", "|---|---|---|---|"]
    L += [f"| {x['publisher']} | {x['url']} | {x['status']} | {x['reason']} |" for x in bad] or ["| none | | | |"]
    L += ["", "## Sources deliberately not used", "", "| Source | Reason |", "|---|---|"]
    L += [f"| [{p}]({u}) | {r} |" for p, u, r in S.EXCLUDED]
    L += ["", "## Research layer: clinical trials (ClinicalTrials.gov)", "",
          "Search: conditions `" + S.TRIAL_QUERY["query.cond"] + "`, completed, interventional, with posted results. "
          "All posted outcome analyses are included, significant or not.", "",
          "| NCT ID | Title | Phase | Participants | Facts |", "|---|---|---|---|---|"]
    for d in sorted(t, key=lambda d: d["doc_id"]):
        L.append(f"| [{d['nct_id']}]({d['url']}) | {d['title'].replace('|', '/')} | {d['phase']} | {d['enrollment']} | {n.get(d['doc_id'], 0)} |")
    (config.OUTPUT_DIR / "SOURCES.md").write_text("\n".join(L) + "\n")


def write(edges, concepts, sources, merges, dropped, n_docs, docs=None):
    od = config.OUTPUT_DIR
    od.mkdir(parents=True, exist_ok=True)
    (od / "triples.json").write_text(json.dumps(edges, indent=1, ensure_ascii=False))
    (od / "concepts.json").write_text(json.dumps(sorted(concepts.values(), key=lambda c: c["name"].lower()), indent=1, ensure_ascii=False))
    (od / "sources.json").write_text(json.dumps(sources, indent=1, ensure_ascii=False))
    with open(od / "merges.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "concept", "umls_name", "names"])
        w.writeheader()
        w.writerows(merges)
    with open(od / "dropped.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["reason", "doc_id", "head", "relation_raw", "tail", "evidence"], extrasaction="ignore")
        w.writeheader()
        w.writerows(dropped)
    random.seed(4070)
    sample = random.sample(edges, max(1, len(edges) // 10)) if edges else []
    with open(od / "review_sample.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "layer", "head", "relation", "tail", "evidence", "source_url", "correct (y/n)", "comment"])
        src_url = {s["doc_id"]: s["url"] for s in sources}
        for e in sample:
            w.writerow([e["id"], e["layer"], e["head"], e["relation"], e["tail"], e["sources"][0]["evidence"],
                        src_url.get(e["sources"][0]["source_id"], ""), "", ""])
    nodes = {e["head"] for e in edges} | {e["tail"] for e in edges}
    mapped = sum(1 for c in concepts.values() if c["cui"])
    layers = Counter(e["layer"] for e in edges)
    rels = Counter(e["relation"] for e in edges)
    reasons = Counter(d["reason"] for d in dropped)
    lines = [
        "# MenoEase knowledge graph: build report", "",
        f"- Source documents: {n_docs} ({len(sources)} contributed at least one triple)",
        f"- Edges: {len(edges)} (guidance {layers.get('guidance', 0)}, research {layers.get('research', 0)})",
        f"- Concepts: {len(nodes)}; mapped to UMLS: {mapped} of {len(concepts)} ({100 * mapped // max(1, len(concepts))}%)",
        f"- Edges supported by 2+ independent sources: {sum(1 for e in edges if e['n_sources'] > 1)}",
        f"- Edges whose sources disagree: {sum(1 for e in edges if e['conflicting_sources'])}",
        f"- Extracted triples dropped by verification: {len(dropped)} " + ", ".join(f"{k}: {v}" for k, v in reasons.items()),
        f"- Concept merges: {sum(1 for m in merges if m['kind'] == 'umls')} by UMLS CUI, {sum(1 for m in merges if m['kind'] == 'llm')} by LLM (see merges.csv)",
        "", "## Relations", ""] + [f"- {r}: {n}" for r, n in rels.most_common()] + [
        "", "## Manual check", "", "Fill in review_sample.csv (10% random sample) to estimate edge accuracy."]
    (od / "report.md").write_text("\n".join(lines) + "\n")
    if docs is not None:
        write_sources_md(edges, docs)
    print("\n".join(lines[:9]))
