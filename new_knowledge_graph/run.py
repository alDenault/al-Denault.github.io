"""Build the MenoEase knowledge graph.

    python3 new_knowledge_graph/run.py                 # everything: collect, extract, verify, UMLS, merge, build
    python3 new_knowledge_graph/run.py --guidance-only # just the health-website layer (faster)
    python3 new_knowledge_graph/run.py --refetch       # download the pages and trials again

Needs OPENAI_API_KEY and UMLS_API_KEY in MenoEase/.env, and internet access. Every download, LLM answer and UMLS
lookup is cached in new_knowledge_graph/cache/, so if it stops you can just run it again.
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from kg import build, collect, config, extract, normalize, umls  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--guidance-only", action="store_true")
    ap.add_argument("--refetch", action="store_true")
    ap.add_argument("--max-trials", type=int, default=config.MAX_TRIALS)
    ap.add_argument("--freeze", action="store_true", help="lock the graph after this build (later runs won't overwrite it)")
    ap.add_argument("--unfreeze", action="store_true", help="allow rebuilding a frozen graph")
    a = ap.parse_args()
    frozen = config.OUTPUT_DIR / "FROZEN.md"
    if frozen.exists() and not a.unfreeze:
        sys.exit(f"The knowledge graph is frozen ({frozen}). Use --unfreeze to rebuild it on purpose.")
    import os
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY missing (MenoEase/.env).")
    if not umls.available():
        print("WARNING: UMLS_API_KEY missing: concepts will not be mapped to UMLS.")
    config.MAX_TRIALS = a.max_trials
    layers = ("guidance",) if a.guidance_only else ("guidance", "research")
    collect.run(layers, force=a.refetch)
    docs = collect.load_docs(layers)
    if a.max_trials is not None:
        trials = [d for d in docs if d["layer"] == "research"][: a.max_trials]
        docs = [d for d in docs if d["layer"] == "guidance"] + trials
    print(f"{len(docs)} documents: {sum(d['layer'] == 'guidance' for d in docs)} guidance, {sum(d['layer'] == 'research' for d in docs)} trials")
    triples, dropped = extract.run(docs)
    triples, concepts, merges = normalize.run(triples)
    edges, sources = build.build(triples, concepts, docs)
    build.write(edges, concepts, sources, merges, dropped, len(docs), docs)
    if a.freeze:
        import datetime as dt
        frozen.write_text(f"# Frozen knowledge graph\n\nFrozen on {dt.date.today()}.\n\n"
                          f"- Extraction model: {config.MODEL}; meaning check: {config.VERIFY_MODEL}; merges: {config.MERGE_MODEL}\n"
                          f"- {len(edges)} edges from {len(sources)} sources (see report.md and SOURCES.md)\n\n"
                          "Rebuilding requires `python3 new_knowledge_graph/run.py --unfreeze`.\n")
        print(f"Frozen: {frozen}")
    elif frozen.exists() and a.unfreeze:
        frozen.unlink()
    print(f"\nDone. Outputs in {config.OUTPUT_DIR}. The agent uses them automatically (restart the app).")


if __name__ == "__main__":
    main()
