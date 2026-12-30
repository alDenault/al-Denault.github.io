import pandas as pd

PATH = "data/swan/dictionary.csv"
d = pd.read_csv(PATH, dtype=str, keep_default_na=False)

# Skip the empty family table
d["available"] = d["table_name"] != "swan_family"

# Missing-value codes, pulled out of the notes text
d["missing_codes"] = d["notes"].str.extract(r"Missing-value codes:\s*(.*)")[0].fillna("")

# Visit number from table name: swan_visit_03 -> 3, swan_baseline_00 -> 0, swan_screener -> blank
d["visit_no"] = d["table_name"].str.extract(r"(\d+)$")[0]
d["visit_no"] = d["visit_no"].apply(lambda x: str(int(x)) if isinstance(x, str) else "")

# Name of the cleaned view for each table
d["clean_view"] = "clean_" + d["table_name"]

# Concept name without the visit number: HOTFLAS10 -> HOTFLAS
def stem(row):
    v = row["visit_no"]
    col = row["column_name"]
    return col[: -len(v)] if v and col.endswith(v) else col
d["stem"] = d.apply(stem, axis=1)

# Fix the wrong SWANID description
mask = (d["table_name"] == "swan_visit_10") & (d["column_name"] == "SWANID")
d.loc[mask, "description"] = "Respondent ID"

# Text used later for search
d["embed_text"] = d["stem"] + ": " + d["description"] + " | " + d["possible_values"]

d.to_csv(PATH, index=False)
print("Done:", len(d), "rows;", d["available"].sum(), "available")
print(d[["table_name", "column_name", "stem", "missing_codes"]].head(5).to_string())