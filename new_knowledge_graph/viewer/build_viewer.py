"""Build an interactive, offline HTML view of the frozen knowledge graph.

    python3 new_knowledge_graph/viewer/build_viewer.py

Reads output/triples.json, concepts.json and sources.json (read only: the frozen graph is not changed) and writes
new_knowledge_graph/kg_viewer.html, a single file that opens in any browser without a server or internet.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "output"


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def build() -> dict:
    triples = json.loads((OUT / "triples.json").read_text())
    concepts = json.loads((OUT / "concepts.json").read_text())
    sources = json.loads((OUT / "sources.json").read_text())

    by_name = {}
    for c in concepts:
        by_name.setdefault(_key(c["name"]), c)

    nodes, ids = [], {}

    def node(name: str, ntype: str, cui) -> str:
        k = _key(name)
        if k not in ids:
            c = by_name.get(k, {})
            ids[k] = f"n{len(ids)}"
            nodes.append(dict(id=ids[k], label=name, type=ntype or c.get("type") or "Other",
                              cui=cui or c.get("cui"), umls=c.get("umls_name")))
        return ids[k]

    edges = []
    for t in triples:
        a = node(t["head"], t["head_type"], t.get("head_cui"))
        b = node(t["tail"], t["tail_type"], t.get("tail_cui"))
        edges.append(dict(id=t["id"], **{"from": a}, to=b, rel=t["relation"], layer=t["layer"],
                          n=t.get("n_sources", 1), conflict=bool(t.get("conflicting_sources")),
                          src=[[s["source_id"], s["evidence"]] for s in t["sources"]]))

    src = {s["doc_id"]: dict(publisher=s["publisher"], title=s["title"], url=s["url"], layer=s["layer"])
           for s in sources}
    return dict(nodes=nodes, edges=edges, sources=src)


def frozen_date() -> str:
    f = OUT / "FROZEN.md"
    m = re.search(r"Frozen on (\S+?)\.?\s", f.read_text()) if f.exists() else None
    return m.group(1) if m else "(not frozen)"


def main() -> None:
    data = build()
    # "</" inside the embedded JSON would end the <script> block early
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / "template.html").read_text()
    html = html.replace("__FROZEN__", frozen_date())
    html = html.replace("__VISJS__", (HERE / "vis-network.min.js").read_text())
    html = html.replace("__DATA__", payload)
    target = ROOT / "kg_viewer.html"
    target.write_text(html)
    print(f"wrote {target} ({len(data['nodes'])} concepts, {len(data['edges'])} facts, "
          f"{len(data['sources'])} sources, {target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
