import duckdb

con = duckdb.connect("data/raw/swandataset.db", read_only=True)

raw_missing = con.execute("""
    SELECT COUNT(*) FROM swan_visit_03
    WHERE CAST(HOTFLAS3 AS VARCHAR) IN ('-9','-8','-7','-1','.')
""").fetchone()[0]
raw_null = con.execute("SELECT COUNT(*) FROM swan_visit_03 WHERE HOTFLAS3 IS NULL").fetchone()[0]
clean_null = con.execute("SELECT COUNT(*) FROM clean_swan_visit_03 WHERE HOTFLAS3 IS NULL").fetchone()[0]

print("raw rows with missing codes:", raw_missing)
print("raw rows already NULL:", raw_null)
print("clean rows NULL:", clean_null)
print("check: clean NULL == codes + NULLs ->", clean_null == raw_missing + raw_null)
print("raw rows that are blank/space only:", con.execute(
    "SELECT COUNT(*) FROM swan_visit_03 WHERE TRIM(CAST(HOTFLAS3 AS VARCHAR)) = ''").fetchone()[0])
print("clean NULL rows now:", con.execute(
    "SELECT COUNT(*) FROM clean_swan_visit_03 WHERE HOTFLAS3 IS NULL").fetchone()[0])
print("distinct clean values:", con.execute(
    "SELECT DISTINCT HOTFLAS3 FROM clean_swan_visit_03 ORDER BY 1").fetchall())