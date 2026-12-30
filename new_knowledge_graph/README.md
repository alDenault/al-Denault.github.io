# MenoEase knowledge graph, version 2 (sourced)

Rebuilds the evidence knowledge graph so that **every fact can be traced to a real source** and the agent can cite it
with a link. It replaces the first graph (`agent/knowledge/std_relation_triples.json`, built in notebooks that are not
in this repo), keeping its extraction prompt and UMLS approach and fixing what made the first graph hard to trust.

**You do not need to run this to use the app.** The finished graph is committed and frozen in `output/`, and the agent
loads it automatically. Run the pipeline only to rebuild the graph.

## Run

```bash
cd menoease                                         # the repo root
python3 -m pip install -r new_knowledge_graph/requirements.txt
python3 new_knowledge_graph/run.py                  # ~20-40 min, about $1 with gpt-4o-mini
python3 new_knowledge_graph/run.py --guidance-only  # just the health-website layer (~5-10 min)
```

Needs `OPENAI_API_KEY` and `UMLS_API_KEY` (free from the [UMLS Terminology Services](https://uts.nlm.nih.gov/uts/))
in the repo-root `.env`. The graph is frozen, so add `--unfreeze` to rebuild it (see Freezing below). Everything downloaded or computed is cached in
`cache/` (git-ignored), so an interrupted run resumes where it stopped. Set `KG_MODEL=gpt-4o` for higher-quality
extraction (more expensive). The agent switches to the new graph automatically once `output/triples.json` exists
(restart the app); `MENOEASE_KG=old` switches back.

## Two layers

| | Guidance | Research |
|---|---|---|
| Sources | Public health pages: WHO, NIA, MedlinePlus, Office on Women's Health, NCCIH, FDA, CDC, NHS, NICE (`kg/sources.py`) | Completed interventional menopause trials with posted results on ClinicalTrials.gov (default 80) |
| What a fact means | Consensus information written for the public | What ONE study found (significant or not) |
| Agent use | Normal answers, cited | Only when she asks about research: "one study of N women found...", never "proven" or "approved" |

Mayo Clinic is not included (its terms of use restrict automated copying). Pages that disallow crawlers in
robots.txt are skipped.

## Pipeline

1. **collect** (`kg/collect.py`): download pages (main text only) and trials (ClinicalTrials.gov API v2). Trials keep
   NCT ID, phase, enrollment, conditions, interventions and **all** outcome analyses, not just p < 0.05.
2. **extract** (`kg/extract.py`): the team's extraction prompt, extended with a controlled relation list (with
   `may_` and negative forms) and a required **evidence sentence** for every triple.
3. **verify**: code checks the evidence sentence is really in the source (fuzzy match ≥ 0.85) and mentions both
   concepts. Failures go to `output/dropped.csv`.
4. **UMLS** (`kg/umls.py`): exact → normalized → word search; a candidate is accepted only if its semantic type fits
   the node type (a symptom can't map to a drug).
4b. **meaning check** (`kg/extract.py`): gpt-4o reads each fact with its sentence AND its context (section heading,
   list lead-in, trial title / interventions / outcome) and answers supported / reversed / unsupported. Reversed facts are
   flipped, unsupported ones dropped (logged in `dropped.csv`). This catches direction errors and changed subjects that
   string matching cannot.
5. **merge** (`kg/normalize.py`): same CUI → same concept; plurals and "(HRT)" variants folded; unmapped names may be
   merged by the LLM only into a numbered candidate list (no free-typed names). All merges in `output/merges.csv`.
6. **build** (`kg/build.py`): one edge per (head, relation, tail, layer) with **all** its sources and evidence, the number
   of independent sources, and a flag when sources disagree.

## Outputs (`output/`)

`triples.json` (the graph), `concepts.json`, `sources.json`, **`SOURCES.md` (every web page and trial used, with fact
counts, plus pages that failed or were deliberately excluded and why)**, `merges.csv`, `dropped.csv`, `review_sample.csv`
(10% sample for a manual accuracy check), `report.md` (counts and coverage).

## Freezing

`python3 new_knowledge_graph/run.py --freeze` builds and then locks the graph (`output/FROZEN.md` records the date and
models). Later runs refuse to overwrite it unless given `--unfreeze`.

## Compared with the first graph

| First graph | This version |
|---|---|
| Source lost when results were merged (`study_0`, ...) | Every edge keeps source URL, publisher, date, evidence sentence |
| Only trials with p < 0.05 | All posted results; "no effect" findings kept |
| LLM self-check only | Evidence verified against the source text by code |
| First UMLS hit | Semantic-type check, up to 5 candidates |
| LLM normalization could invent names (~10%) | Only numbered candidates accepted; every merge logged |
| One relation kept per concept pair | All relations kept, with source counts and conflict flags |
| Manual harmonization | Automatic, reviewable (`merges.csv`, `review_sample.csv`) |

## Tests

`python3 -m pytest new_knowledge_graph/tests` (offline: the LLM and UMLS are faked).

## Licensing note

Source pages are used to extract short facts with one supporting sentence each, for a non-commercial class
project. Check each site's terms before any public or commercial use.

## Viewer

Open `kg_viewer.html` in any browser (works offline, no server) to explore the frozen graph: search a concept, click it
to see every fact with its source link and evidence sentence, double-click to show only its neighbours, and filter by
layer, concept type, multi-source or conflicting facts. Rebuild it after any graph change with
`python3 new_knowledge_graph/viewer/build_viewer.py` (reads `output/`, does not change it).
