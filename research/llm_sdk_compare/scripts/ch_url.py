"""Build a ClickHouse public-demo URL (sql-clickhouse.clickhouse.com, user=demo) for a SQL query.

The sandbox could not reach ClickHouse directly, so URLs built here were fetched
through the Exa web_fetch tool, and the JSON responses saved under data/.
"""
import sys, urllib.parse
q = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
q = " ".join(q.split())
if "FORMAT" not in q:
    q += " FORMAT JSONCompact"
print("https://sql-clickhouse.clickhouse.com/?user=demo&query=" + urllib.parse.quote(q, safe=""))
