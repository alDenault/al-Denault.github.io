"""Build the SWAN DuckDB database the agent queries, from the 13 ICPSR files.

    python3 agent/build_swan_db.py "/path/to/swan data"

Writes data/raw/swandataset.db (git-ignored; the ICPSR terms of use do not allow sharing the data), loading
each ICPSR study into the table name used by Alanna's dictionary (data/swan/dictionary.csv), then adds
clean_* tables with SWAN missing-value codes and blank text set to NULL, using the same rules as Alanna's
data/swan/build_clean_views.py. They are stored as tables rather than views: views with ~1,000 CASE expressions
per table were slow to query and ran out of memory on a laptop.
"""
import pathlib
import sys

STUDIES = {                       # ICPSR study number -> table name in the dictionary
    "04368": "swan_screener",     # Cross-Sectional Screener
    "28762": "swan_baseline_00",
    "29221": "swan_visit_01",
    "29401": "swan_visit_02",
    "29701": "swan_visit_03",
    "30142": "swan_visit_04",
    "30181": "swan_family",       # Family Medical History
    "30501": "swan_visit_05",
    "31181": "swan_visit_06",
    "31901": "swan_visit_07",
    "32122": "swan_visit_08",
    "32721": "swan_visit_09",
    "32961": "swan_visit_10",
}
REPO = pathlib.Path(__file__).resolve().parents[1]
OUT = REPO / "data" / "raw" / "swandataset.db"


def main(src: str):
    import duckdb
    src = pathlib.Path(src)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    con = duckdb.connect(str(OUT))
    for study, table in STUDIES.items():
        files = list(src.glob(f"ICPSR_{study}/DS0001/*-Data.tsv"))
        if not files:
            print("MISSING", study, table)
            continue
        path = str(files[0]).replace("'", "''")
        con.execute(f"CREATE TABLE \"{table}\" AS SELECT * FROM read_csv('{path}', delim='\\t', header=true, "
                    f"sample_size=-1, quote='', null_padding=true)")
        n = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        print(f"loaded {table:18s} {n:6d} rows  (ICPSR {study})")
    build_clean_tables(con)
    con.close()


def _missing_codes(raw: str):
    text, numeric = set(), set()
    for c in [c.strip() for c in (raw or "").split(",") if c.strip()]:
        text.add(c)
        try:
            numeric.add(float(c))
        except ValueError:
            pass                                  # e.g. "." is a text-only code
    return text, numeric


def build_clean_tables(con):
    """clean_<table>: missing-value codes from the dictionary and blank text -> NULL (rules of build_clean_views.py)."""
    import pandas as pd
    d = pd.read_csv(REPO / "data" / "swan" / "dictionary.csv", dtype=str, keep_default_na=False)
    d = d[d["available"] == "True"]
    for table, g in d.groupby("table_name"):
        df = con.execute(f'SELECT * FROM "{table}"').df()
        keep = [c for c in df.columns if c in set(g.column_name)]
        df = df[keep]
        for _, r in g[g.column_name.isin(keep)].iterrows():
            col = df[r.column_name]
            text, numeric = _missing_codes(r.missing_codes)
            as_text = col.astype("string").str.strip()
            mask = as_text.isin(text) | (as_text == "")
            if numeric:
                mask |= pd.to_numeric(col, errors="coerce").isin(numeric)
            if mask.any():
                df[r.column_name] = col.where(~mask.fillna(False), None)
        con.register("df_clean", df)
        con.execute(f'DROP VIEW IF EXISTS "clean_{table}"')
        con.execute(f'CREATE OR REPLACE TABLE "clean_{table}" AS SELECT * FROM df_clean')
        con.unregister("df_clean")
        print(f"built clean_{table:18s} {len(keep):5d} columns")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(REPO.parent / "swan data"))
