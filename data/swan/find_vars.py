import sys
import pandas as pd

d = pd.read_csv("data/swan/dictionary.csv", dtype=str, keep_default_na=False)
d = d[d["available"] == "True"]

kw = " ".join(sys.argv[1:]).lower()
hits = d[
    d["description"].str.lower().str.contains(kw, regex=False)
    | d["column_name"].str.lower().str.contains(kw, regex=False)
]

print(f"{len(hits)} matches for '{kw}' (showing first 25)\n")
for _, r in hits.head(25).iterrows():
    print(f"{r.table_name} | {r.column_name} | {r.description}")
    print(f"    values: {r.possible_values[:110]}")