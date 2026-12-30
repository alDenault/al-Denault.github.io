import pandas as pd

d = pd.read_csv("data/swan/dictionary.csv", dtype=str, keep_default_na=False)
r = d[d.values_repaired == "True"]
print(len(r), "repaired rows\n")
for _, x in r.sample(12, random_state=1).iterrows():
    print(x.table_name, x.column_name, "|", x.description)
    print("  before:", x.possible_values_original)
    print("  after: ", x.possible_values, "\n")