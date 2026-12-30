"""User-session helpers: task list, log template, SUS scoring, rater agreement.

Sessions use synthetic data only, anonymous participant ids (P1, P2...), verbal/written consent for note-taking,
and a clear statement that this is a student prototype, not medical advice.
Partner comprehension sessions were dropped from scope. For T4 (create a Care Note), ask the participant instead:
"Does this say what you meant? Would you send it?" and record the answer in quote_or_difficulty.
"""
import os

import pandas as pd

TASKS = ["T1 log symptoms", "T2 find top symptom in Insights", "T3 ask chat + find source",
         "T4 create Care Note", "T5 pause sharing"]

SESSION_LOG_COLUMNS = ["participant", "role", "task", "completed(0/1)", "time_sec", "errors", "quote_or_difficulty"]

SUS_ITEMS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think I would need the support of a technical person to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very cumbersome to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
]


def sus_score(answers) -> float:
    """answers: 10 ints 1-5 in SUS_ITEMS order. Odd items: x-1; even items: 5-x; total*2.5 -> 0-100."""
    assert len(answers) == 10 and all(1 <= a <= 5 for a in answers)
    total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return total * 2.5


def cohens_kappa(a, b) -> float:
    a, b = list(a), list(b)
    n = len(a)
    labels = sorted(set(a) | set(b))
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def write_session_template(out_dir: str = "eval_outputs") -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "session_log_template.csv")
    pd.DataFrame(columns=SESSION_LOG_COLUMNS).to_csv(path, index=False)
    return path
