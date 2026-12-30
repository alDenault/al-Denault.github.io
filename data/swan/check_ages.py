import duckdb

con = duckdb.connect("data/raw/swandataset.db", read_only=True)
for n in range(0, 11):
    t = "swan_baseline_00" if n == 0 else f"swan_visit_{n:02d}"
    lo, hi, k = con.execute(
        f"SELECT MIN(TRY_CAST(AGE{n} AS INTEGER)), MAX(TRY_CAST(AGE{n} AS INTEGER)), COUNT(AGE{n}) FROM clean_{t}"
    ).fetchone()
    print(f"AGE{n}: {lo}-{hi}  ({k} women)")