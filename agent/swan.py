"""Population context from SWAN (Study of Women's Health Across the Nation), read-only.

The agent looks up variables in Alanna's semantic dictionary (data/swan/dictionary.csv), writes one SELECT over
the cleaned views (clean_swan_*), and gets back at most 50 rows. Guarantees:
  * the DuckDB file is opened read_only and only a single SELECT / WITH statement is accepted;
  * every grouped result must carry a count column (n); groups with n < SWAN_MIN_N are flagged as small;
  * results describe the SWAN cohort (3,302 women enrolled 1996-97), never this user's own risk.
The database is built locally by agent/build_swan_db.py from the ICPSR files (it is git-ignored).
"""
import csv
import re
from functools import lru_cache

from . import config

FORBIDDEN = re.compile(r"\b(attach|detach|copy|export|import|install|load|pragma|create|insert|update|delete|drop|alter|"
                       r"truncate|call|checkpoint|vacuum|read_csv\w*|read_parquet|read_json\w*|glob|"
                       r"read_text|read_blob|write\w*)\b", re.I)
MAX_ROWS = 50
ABOUT = ("The Study of Women's Health Across the Nation (SWAN) is a long-running US study of the menopause transition. "
         "It enrolled 3,302 women aged 42 to 52 in 1996-1997 at seven US sites, from five racial/ethnic groups "
         "(Black, non-Hispanic White, Chinese, Japanese and Hispanic), and followed them over 10 follow-up visits "
         "through the late 1990s and 2000s.")
COUNT_COL = re.compile(r"^(n|count|n_\w+|\w+_n|num_\w+|count_\w+)$", re.I)


def available() -> bool:
    return config.SWAN_DB_PATH.exists()


@lru_cache(maxsize=1)
def _dictionary() -> list[dict]:
    if not config.SWAN_DICTIONARY_PATH.exists():
        return []
    with open(config.SWAN_DICTIONARY_PATH, newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("available", "True") == "True"]


def lookup(keywords: str, limit: int = 25) -> dict:
    """Find SWAN variables whose name, description or values match the keywords."""
    rows = _dictionary()
    if not rows:
        return dict(error="SWAN dictionary not found (data/swan/dictionary.csv).")
    words = [w for w in re.findall(r"[a-z0-9]+", keywords.lower()) if len(w) > 2]
    scored = []
    for r in rows:
        hay = f"{r['column_name']} {r['description']} {r.get('possible_values', '')}".lower()
        s = sum(w in hay for w in words)
        if s:
            scored.append((s, r))
    order = lambda t: (t == "swan_screener", t)                     # cohort tables first, screener last
    scored.sort(key=lambda x: (-x[0], order(x[1]["table_name"])))
    out = [dict(view=r.get("clean_view") or "clean_" + r["table_name"], column=r["column_name"], visit=r.get("visit_no"),
                description=r["description"], values=(r.get("possible_values") or "")[:200]) for _, r in scored[:limit]]
    return dict(variables=out, hint=(
        "The SWAN COHORT is 3,302 women: 'baseline' = clean_swan_baseline_00, follow-ups = clean_swan_visit_01 ... "
        "clean_swan_visit_10. clean_swan_screener is a separate 1995-97 screening survey of about 16,000 women: use it ONLY "
        "if the question is about the screening survey. Columns end with the visit number (HOTFLAS0 = hot flashes at "
        "baseline, HOTFLAS3 = visit 3). 2-week symptom items: 1 = not at all, 2-5 = on at least one day. Missing codes are "
        "already NULL. For 'how common' questions report how many had the symptom on at least one day out of those who "
        "answered (say 'X of N women who answered', using n, not 3,302), e.g. COUNT(*) FILTER (WHERE HOTFLAS0 IN ('2','3','4','5')) AS with_symptom, COUNT(HOTFLAS0) AS n, "
        "ROUND(100.0 * COUNT(*) FILTER (WHERE HOTFLAS0 IN ('2','3','4','5')) / COUNT(HOTFLAS0)) AS pct. Any percentage you mention must be a column in the result. "
        "For 'women my age', use her_age from swan_lookup (if it is missing, ask how old she is; never guess). Women were 42-52 "
        "at baseline and about one year older at each later visit, so AGEn spans roughly 41+n to 53+n. Use the visit whose "
        "range is centred on her age (n = her age minus 47, but baseline if that is below 0) and filter her age plus or minus 2, "
        "e.g. WHERE TRY_CAST(AGE9 AS INTEGER) BETWEEN 54 AND 58 in clean_swan_visit_09 for a 56-year-old. Say which visit and "
        "age band you used. Join on SWANID. Only mention small subgroups if small_subgroups is not empty."))


def check_sql(sql: str) -> str | None:
    """Return an error message if the SQL is not a single read-only SELECT, else None."""
    s = (sql or "").strip().rstrip(";").strip()
    if not s:
        return "empty query"
    if ";" in s:
        return "only one statement is allowed"
    if not re.match(r"^(select|with)\b", s, re.I):
        return "only SELECT (or WITH ... SELECT) queries are allowed"
    if FORBIDDEN.search(re.sub(r"'[^']*'", "''", s)):
        return "the query uses a statement or function that is not allowed (read-only access)"
    return None


def run_sql(sql: str) -> dict:
    """Run one read-only query against the SWAN DuckDB database."""
    err = check_sql(sql)
    if err:
        return dict(error=err)
    if not available():
        return dict(error="The SWAN database is not built on this computer yet (run agent/build_swan_db.py).")
    import duckdb
    con = duckdb.connect(str(config.SWAN_DB_PATH), read_only=True)
    try:
        cur = con.execute(sql.strip().rstrip(";"))
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS + 1)
    except Exception as e:
        return dict(error=f"{type(e).__name__}: {str(e)[:300]}")
    finally:
        con.close()
    truncated = len(rows) > MAX_ROWS
    rows = [dict(zip(cols, [(round(v, 3) if isinstance(v, float) else v) for v in r])) for r in rows[:MAX_ROWS]]
    count_cols = [c for c in cols if COUNT_COL.match(c)]
    small = []
    for i, r in enumerate(rows):
        keys = [v for k, v in r.items() if k not in count_cols]
        if keys and all(v is None for v in keys):
            continue                     # the 'no answer' row (NULL group) is not a subgroup estimate
        for c in count_cols:
            v = r.get(c)
            if isinstance(v, (int, float)) and v < config.SWAN_MIN_N:
                small.append(dict(row=i, column=c, n=v))
                r["_small_subgroup"] = True
    out = dict(about_swan=ABOUT, columns=cols, rows=rows, truncated=truncated, min_n=config.SWAN_MIN_N,
               small_subgroups=small,
               caveat=("SWAN describes a cohort of women enrolled in 1996-97 at seven US sites. These are descriptive "
                       "cohort figures, not a risk estimate for this user."))
    if not count_cols:
        out["warning"] = "No count column found: add COUNT(*) AS n so subgroup sizes can be checked."
    if small:
        out["warning"] = f"{len(small)} subgroup(s) have fewer than {config.SWAN_MIN_N} women: say these estimates are unreliable."
    return out
