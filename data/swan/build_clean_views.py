import duckdb
import pandas as pd

con = duckdb.connect("data/raw/swandataset.db")  # read-write: we are adding views

d = pd.read_csv("data/swan/dictionary.csv", dtype=str, keep_default_na=False)
d = d[d["available"] == "True"]

built, failed = 0, []

for table, g in d.groupby("table_name"):
    actual = {r[0] for r in con.execute(f'DESCRIBE "{table}"').fetchall()}
    g = g[g["column_name"].isin(actual)]

    exprs = []
    for _, r in g.iterrows():
        col = f'"{r.column_name}"'
        conds = []

        codes = [c.strip() for c in r.missing_codes.split(",") if c.strip()]
        if codes:
            text_list = ", ".join("'" + c.replace("'", "''") + "'" for c in codes)
            conds.append(f"CAST({col} AS VARCHAR) IN ({text_list})")
            numeric = []
            for c in codes:
                try:
                    numeric.append(str(float(c)))
                except ValueError:
                    pass  # e.g. "." is text only
            if numeric:
                conds.append(f"TRY_CAST({col} AS DOUBLE) IN ({', '.join(numeric)})")

        # blank or whitespace-only text also counts as missing
        if r.data_type == "VARCHAR":
            conds.append(f"TRIM(CAST({col} AS VARCHAR)) = ''")

        if conds:
            exprs.append(f"CASE WHEN {' OR '.join(conds)} THEN NULL ELSE {col} END AS {col}")
        else:
            exprs.append(col)

    try:
        con.execute(f'CREATE OR REPLACE VIEW "clean_{table}" AS SELECT {", ".join(exprs)} FROM "{table}"')
        print("built", f"clean_{table}", f"({len(exprs)} columns)")
        built += 1
    except Exception as e:
        print("FAILED", table, str(e)[:300])
        failed.append(table)

print(f"\nDone: {built} views built, {len(failed)} failed", failed)
con.close()