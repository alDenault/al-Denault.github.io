import re
import duckdb
import pandas as pd

PATH = "data/swan/dictionary.csv"
d = pd.read_csv(PATH, dtype=str, keep_default_na=False)
con = duckdb.connect("data/raw/swandataset.db", read_only=True)

def parse(pv):
    """'1 = A; 2 = B' -> {'1': '1 = A', '2': '2 = B'}"""
    return {m.group(1): m.group(0).strip() for m in re.finditer(r"(\d+) = [^;]+", pv)}

if "possible_values_original" not in d.columns:
    d["possible_values_original"] = d["possible_values"]
d["values_repaired"] = ""

d["parsed"] = d["possible_values"].apply(parse)
d["ncodes"] = d["parsed"].apply(len)
fullest = d[d.ncodes > 0].sort_values("ncodes").groupby("stem").tail(1).set_index("stem")["parsed"].to_dict()

candidates = d[(d.ncodes > 0) & (d.available == "True")
               & d.apply(lambda r: len(fullest.get(r.stem, {})) > r.ncodes, axis=1)]
print(len(candidates), "candidate variables")

repaired, unresolved = 0, []
for n, (i, r) in enumerate(candidates.iterrows(), 1):
    miss = {c.strip() for c in r.missing_codes.split(",")}
    try:
        vals = con.execute(f'SELECT DISTINCT "{r.column_name}" FROM "{r.table_name}"').fetchall()
    except Exception as e:
        unresolved.append((r.table_name, r.column_name, "query failed"))
        continue
    data_codes = {str(v[0]).strip() for v in vals if v[0] is not None} - miss
    data_codes = {c for c in data_codes if c.isdigit()}
    extra = sorted(data_codes - set(r.parsed), key=int)
    if not extra:
        continue                                     # the shorter list may be a real, different scale
    labels = [fullest[r.stem][c] for c in extra if c in fullest[r.stem]]
    if len(labels) == len(extra):
        d.at[i, "possible_values"] = r.possible_values.rstrip("; ") + "; " + "; ".join(labels)
        d.at[i, "values_repaired"] = "True"
        repaired += 1
    else:
        unresolved.append((r.table_name, r.column_name, f"data has codes {extra} with no label"))
    if n % 50 == 0:
        print("checked", n)

d.drop(columns=["parsed", "ncodes"]).to_csv(PATH, index=False)
print(f"\nrepaired {repaired}; unresolved {len(unresolved)}")
for u in unresolved[:15]:
    print("  ", u)