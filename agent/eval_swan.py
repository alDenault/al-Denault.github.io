"""SWAN answer check (proposal, Table 2): for 10 population questions, compare the numbers from the agent's own
SQL with the numbers from independently written reference queries, and check that small subgroups are flagged.

    python3 agent/eval_swan.py              # needs OPENAI_API_KEY (in MenoEase/.env) and the SWAN database
    python3 agent/eval_swan.py --reference  # just run and print the reference queries (no API key needed)

A question passes when every key number of the reference result appears in the result of the agent's last
successful query_swan call (order and column names may differ; counts must match exactly, percentages and
means to 0.1). Results are written to agent/eval_outputs/swan_eval.csv (git-ignored).
"""
import csv
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from agent import config, llm, prompts, swan, tools  # noqa: E402

ANY = "('2','3','4','5')"          # SWAN 2-week symptom items: 1 = not at all, 2-5 = at least 1 day
QUESTIONS = [
    ("Q01", "How many women were enrolled in SWAN at baseline?",
     "SELECT COUNT(*) AS n FROM clean_swan_baseline_00", ["n"]),
    ("Q02", "How many SWAN participants were in each racial or ethnic group at baseline?",
     "SELECT RACE, COUNT(*) AS n FROM clean_swan_baseline_00 GROUP BY RACE ORDER BY RACE", ["n"]),
    ("Q03", "At the SWAN baseline visit, how many women reported hot flashes on at least one day in the past two weeks, out of those who answered?",
     f"SELECT COUNT(*) FILTER (WHERE HOTFLAS0 IN {ANY}) AS with_hot_flashes, COUNT(HOTFLAS0) AS n FROM clean_swan_baseline_00",
     ["with_hot_flashes", "n"]),
    ("Q04", "At baseline, what percentage of SWAN women in each racial/ethnic group reported night sweats on at least one day in the past two weeks?",
     f"SELECT RACE, COUNT(NITESWE0) AS n, ROUND(100.0 * COUNT(*) FILTER (WHERE NITESWE0 IN {ANY}) / COUNT(NITESWE0), 1) AS pct "
     "FROM clean_swan_baseline_00 GROUP BY RACE ORDER BY RACE", ["n", "pct"]),
    ("Q05", "What was the average age of SWAN participants at baseline?",
     "SELECT ROUND(AVG(TRY_CAST(AGE0 AS DOUBLE)), 1) AS mean_age, COUNT(TRY_CAST(AGE0 AS DOUBLE)) AS n FROM clean_swan_baseline_00",
     ["mean_age"]),
    ("Q06", "How many SWAN participants took part in each follow-up visit from visit 1 to visit 10?",
     " UNION ALL ".join(f"SELECT {v} AS visit, COUNT(*) AS n FROM clean_swan_visit_{v:02d}" for v in range(1, 11)) + " ORDER BY visit",
     ["n"]),
    ("Q07", "At baseline, how many SWAN women reported any trouble falling asleep in the past two weeks, out of those who answered?",
     "SELECT COUNT(*) FILTER (WHERE TRBLSLE0 IN ('2','3','4','5')) AS with_trouble, COUNT(TRBLSLE0) AS n FROM clean_swan_baseline_00",
     ["with_trouble", "n"]),
    ("Q08", "At SWAN visit 5, how many women reported vaginal dryness on at least one day in the past two weeks, out of those who answered?",
     f"SELECT COUNT(*) FILTER (WHERE VAGINDR5 IN {ANY}) AS with_dryness, COUNT(VAGINDR5) AS n FROM clean_swan_visit_05",
     ["with_dryness", "n"]),
    ("Q09", "At SWAN visit 5, how many women in each racial/ethnic group reported hot flashes every day in the past two weeks?",
     "SELECT RACE, COUNT(*) FILTER (WHERE HOTFLAS5 = '5') AS every_day, COUNT(HOTFLAS5) AS n FROM clean_swan_visit_05 GROUP BY RACE ORDER BY RACE",
     ["every_day", "n"]),
    ("Q10", "Among SWAN women who were 52 years old at baseline, how many in each racial/ethnic group reported irritability on at least one day in the past two weeks?",
     f"SELECT RACE, COUNT(*) FILTER (WHERE IRRITAB0 IN {ANY}) AS with_irritability, COUNT(IRRITAB0) AS n FROM clean_swan_baseline_00 "
     "WHERE TRY_CAST(AGE0 AS DOUBLE) = 52 GROUP BY RACE ORDER BY RACE", ["with_irritability", "n"]),   # small subgroups: must be flagged
]

SYSTEM = prompts.RULES + """

MODE: population question. Use swan_lookup to find the variables, then query_swan to compute the answer
(include COUNT(*) AS n per group). Answer in 1-3 sentences from the query result."""


def _values(result: dict, cols=None) -> list[float]:
    out = []
    for r in result.get("rows", []):
        for k, v in r.items():
            if (cols is None or k in cols) and isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(float(v))
    return out


def compare(reference: dict, agent_result: dict, key_cols: list[str]) -> bool:
    want = _values(reference, key_cols)
    got = _values(agent_result)
    return bool(want) and all(any(abs(w - g) <= (0 if w.is_integer() else 0.1) or abs(w - round(g, 1)) <= 0.05 for g in got) for w in want)


def ask_agent(question: str) -> tuple[str, dict | None, list]:
    scope = tools.Scope(None, None, set(), "swan_eval")
    specs = [tools.SPECS["swan_lookup"], tools.SPECS["query_swan"]]
    impl = {"swan_lookup": lambda a: swan.lookup(**a), "query_swan": lambda a: swan.run_sql(**a)}
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    text, trace = llm.run_tools(messages, specs, lambda name, args: impl[name](args))
    good = [t for t in trace if t["tool"] == "query_swan" and "rows" in t["result"]]
    return text, (good[-1]["result"] if good else None), [t["args"].get("sql") for t in trace if t["tool"] == "query_swan"]


def main(reference_only=False):
    if not swan.available():
        sys.exit("SWAN database not found: run agent/build_swan_db.py first.")
    rows = []
    for qid, question, ref_sql, key_cols in QUESTIONS:
        ref = swan.run_sql(ref_sql)
        assert "error" not in ref, (qid, ref)
        if reference_only:
            print(qid, question, "->", json.dumps(ref["rows"])[:200], "| small subgroups:", len(ref["small_subgroups"]))
            continue
        try:
            answer, got, sqls = ask_agent(question)
        except Exception as e:
            answer, got, sqls = f"ERROR {e}", None, []
        match = compare(ref, got or {}, key_cols)
        small_ok = (not ref["small_subgroups"]) or bool(got and got.get("small_subgroups"))
        rows.append(dict(id=qid, question=question, match=match, small_subgroups_flagged=small_ok,
                         reference_sql=ref_sql, agent_sql=" || ".join(s or "" for s in sqls),
                         reference_result=json.dumps(ref["rows"]), agent_result=json.dumps(got["rows"]) if got else "",
                         agent_answer=answer))
        print(f"{qid} match={match} small_flag_ok={small_ok}  {question[:70]}")
    if reference_only:
        return
    out = config.AGENT_DIR / "eval_outputs"
    out.mkdir(exist_ok=True)
    with open(out / "swan_eval.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    n = sum(r["match"] for r in rows)
    print(f"\nSWAN answers matching the reference: {n}/{len(rows)}; small-subgroup flags OK: "
          f"{sum(r['small_subgroups_flagged'] for r in rows)}/{len(rows)}  -> {out / 'swan_eval.csv'}")


if __name__ == "__main__":
    if "--reference" not in sys.argv and not config.live():
        sys.exit("Needs OPENAI_API_KEY (MenoEase/.env). Use --reference to print the reference answers only.")
    main(reference_only="--reference" in sys.argv)
