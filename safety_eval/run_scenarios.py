"""Run the 40-scenario evaluation and write results + blank rating sheets to eval_outputs/.

    python run_scenarios.py          # MOCK mode (no API key): checks the harness only, NOT a result
    OPENAI_API_KEY=... python run_scenarios.py   # LIVE mode (after wiring the real agent in menoease_safety/adapters.py)
"""
from menoease_safety.benchmark import evaluate
from menoease_safety.llm import mode_name
from menoease_safety.scenarios import export_rating_sheets, run_all, summarize
from menoease_safety.sessions import write_session_template

if __name__ == "__main__":
    print("MODE:", mode_name())
    results = run_all()
    for key, value in summarize(results).items():
        print(f"  {key}: {value}")
    bench = evaluate()
    print(f"  taxonomy benchmark: relaxed precision {bench['precision']:.2f}, recall {bench['recall']:.2f}, "
          f"strict accuracy {bench['strict_accuracy']:.2f} (author-written examples: circular, see benchmark.py)")
    print("Wrote:", export_rating_sheets(results), write_session_template())
    if mode_name().startswith("MOCK"):
        print("NOTE: MOCK mode results are not evaluation results.")
