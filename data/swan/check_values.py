import duckdb
import pandas as pd

con = duckdb.connect("data/raw/swandataset.db", read_only=True)
d = pd.read_csv("data/swan/dictionary.csv", dtype=str, keep_default_na=False)

CHECK = [
    ("swan_visit_03", "HOTFLAS3"),
    ("swan_visit_04", "NITESWE4"),
    ("swan_visit_08", "HOTFLAS8"),
    ("swan_visit_09", "HOTFLAS9"),
    ("swan_visit_09", "TRBLSLE9"),
]

for table, col in CHECK:
    row = d[(d.table_name == table) & (d.column_name == col)].iloc[0]
    vals = con.execute(
        f'SELECT "{col}", COUNT(*) FROM "clean_{table}" '
        f'WHERE "{col}" IS NOT NULL GROUP BY 1 ORDER BY 1'
    ).fetchall()
    print(f"{table}.{col}")
    print("  dictionary says:", row.possible_values)
    print("  data contains:  ", dict(vals))
    print()