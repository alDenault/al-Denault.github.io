"""SYNTHETIC wearable data for MenoEase personas. All values are simulated, never real.

Each persona gets daily sleep minutes, resting heart rate and steps (the three signals the agent's tools read),
with a weekly rhythm, slow drift, noise, runs of missing days, and a night-sweat effect on sleep and heart rate.
generate() also returns the night-sweat dates so the journal writer can log the SAME days.

    python data/synthetic/wearables.py        # writes data/synthetic/wearable_<persona>.csv and prints a summary
"""
import csv
import datetime as dt
import random
from pathlib import Path

PERSONAS = {
    # age is metadata for later demographic use; sweat_* = effect of a night-sweat night; gap_start = chance a
    # missing run begins on a worn day; slump_prob = chance a week is a low-activity week
    "sleep_disrupted": dict(age=51, sleep=405, sleep_sd=40, hr=68, hr_sd=2.5, steps=5500, steps_sd=1400,
                            sweat_rate=0.35, sweat_sleep=-75, sweat_hr=3, gap_start=0.02, slump_prob=0.10),
    "variable_cycle":  dict(age=46, sleep=440, sleep_sd=30, hr=64, hr_sd=2.0, steps=7500, steps_sd=1600,
                            sweat_rate=0.08, sweat_sleep=-30, sweat_hr=2, gap_start=0.02, slump_prob=0.05),
    "mood_heavy":      dict(age=49, sleep=410, sleep_sd=45, hr=67, hr_sd=2.5, steps=5000, steps_sd=1500,
                            sweat_rate=0.06, sweat_sleep=-30, sweat_hr=2, gap_start=0.05, slump_prob=0.30),
    "low_symptom":     dict(age=56, sleep=450, sleep_sd=25, hr=60, hr_sd=2.0, steps=9500, steps_sd=1800,
                            sweat_rate=0.02, sweat_sleep=-20, sweat_hr=1, gap_start=0.02, slump_prob=0.0),
    "sparse_wearer":   dict(age=53, sleep=425, sleep_sd=35, hr=65, hr_sd=2.5, steps=6500, steps_sd=1500,
                            sweat_rate=0.12, sweat_sleep=-40, sweat_hr=2, gap_start=0.25, slump_prob=0.10),
    "skin_gut":        dict(age=48, sleep=435, sleep_sd=30, hr=63, hr_sd=2.0, steps=7200, steps_sd=1600,
                            sweat_rate=0.03, sweat_sleep=-25, sweat_hr=1, gap_start=0.03, slump_prob=0.05),
    "aches_dizzy":     dict(age=54, sleep=420, sleep_sd=35, hr=66, hr_sd=2.5, steps=5200, steps_sd=1500,
                            sweat_rate=0.04, sweat_sleep=-25, sweat_hr=1, gap_start=0.03, slump_prob=0.20),
}


def generate(name, start, end, seed=42):
    """Return dict(wearable=[row dicts], sweat_dates=[ISO dates]) for one persona, start..end inclusive."""
    p = PERSONAS[name]
    rng = random.Random(f"{seed}-{name}")
    rows, sweat_dates = [], []
    sleep_drift = hr_drift = 0.0
    gap_left = 0
    slump_week = None
    slump = False
    d = start
    while d <= end:
        week = d.isocalendar()[1]
        if week != slump_week:                                    # decide once per week
            slump_week, slump = week, rng.random() < p["slump_prob"]
        sweat = rng.random() < p["sweat_rate"]                    # decided for every day, worn or not
        if sweat:
            sweat_dates.append(d.isoformat())
        sleep_drift = 0.7 * sleep_drift + rng.gauss(0, 8)         # slow drift so days are not independent
        hr_drift = 0.85 * hr_drift + rng.gauss(0, 1.0)
        if gap_left > 0:
            gap_left -= 1                                         # watch not worn: no row at all
        elif rng.random() < p["gap_start"]:
            gap_left = rng.randint(1, 5)
        else:
            weekend = d.weekday() >= 5
            sleep = p["sleep"] + sleep_drift + rng.gauss(0, p["sleep_sd"]) + (20 if weekend else 0) + (p["sweat_sleep"] if sweat else 0)
            hr = p["hr"] + hr_drift + rng.gauss(0, p["hr_sd"]) + (p["sweat_hr"] if sweat else 0)
            steps = p["steps"] + rng.gauss(0, p["steps_sd"]) + (800 if weekend else 0)
            if slump:
                steps *= 0.6
            rows.append(dict(
                user_id=name,
                summary_date=d.isoformat(),
                sleep_minutes=int(min(600, max(180, round(sleep)))),
                resting_hr=int(min(100, max(45, round(hr)))),
                steps=int(max(500, round(steps))),
                synced_at=f"{(d + dt.timedelta(days=1)).isoformat()} 07:{rng.randint(10, 50):02d}:00"))
        d += dt.timedelta(days=1)
    return dict(wearable=rows, sweat_dates=sweat_dates)


def summarize(name, res, days):
    rows, sweat = res["wearable"], set(res["sweat_dates"])
    w = [r for r in rows if r["summary_date"] in sweat]
    o = [r for r in rows if r["summary_date"] not in sweat]
    avg = lambda xs, k: round(sum(r[k] for r in xs) / len(xs), 1) if xs else None
    print(f"{name:16} days_with_data={len(rows)}/{days} ({100 - round(100 * len(rows) / days)}% missing)  "
          f"avg_sleep={avg(rows, 'sleep_minutes')}  sweat_nights={len(sweat)}  "
          f"sleep sweat/no-sweat={avg(w, 'sleep_minutes')}/{avg(o, 'sleep_minutes')}  "
          f"hr={avg(rows, 'resting_hr')}  steps={avg(rows, 'steps')}")


if __name__ == "__main__":
    DAYS = 90
    end = dt.date.today() - dt.timedelta(days=1)        # the app's demo date may differ: set explicitly if needed
    start = end - dt.timedelta(days=DAYS - 1)
    out = Path(__file__).parent
    for name in PERSONAS:
        res = generate(name, start, end)
        with open(out / f"wearable_{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(res["wearable"][0].keys()))
            w.writeheader()
            w.writerows(res["wearable"])
        summarize(name, res, DAYS)
    print("written to", out)