import duckdb
import pandas as pd

con = duckdb.connect("data/raw/swandataset.db", read_only=True)

d = pd.read_csv("data/swan/dictionary.csv", dtype=str, keep_default_na=False)
d = d[d["available"] == "True"]

tables = [r[0] for r in con.execute(
    "SELECT table_name FROM information_schema.tables "
    "WHERE table_schema = 'main' AND table_type = 'BASE TABLE' ORDER BY 1"
).fetchall()]

print("Tables in database:", tables)
print("Tables in dictionary but not in database:", sorted(set(d.table_name) - set(tables)))

for t in tables:
    cols = [r[0] for r in con.execute(f'DESCRIBE "{t}"').fetchall()]
    n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    if "VISIT" in cols:
        visits = [v[0] for v in con.execute(f'SELECT DISTINCT VISIT FROM "{t}" ORDER BY 1').fetchall()]
    else:
        visits = "no VISIT column"

    dict_cols = set(d[d.table_name == t].column_name)
    only_dict = sorted(dict_cols - set(cols))
    only_table = sorted(set(cols) - dict_cols)

    print(f"\n{t}: {n} rows, {len(cols)} columns")
    print("  VISIT values:", visits)
    print("  in dictionary but not table:", len(only_dict), only_dict[:5])
    print("  in table but not dictionary:", len(only_table), only_table[:5])