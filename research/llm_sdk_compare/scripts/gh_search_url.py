"""Build GitHub issue-search API URLs. Fetched through the Exa web_fetch tool (the sandbox
cannot call api.github.com for third-party repos); only `total_count` is used."""
import sys, urllib.parse
repo, q = sys.argv[1], sys.argv[2]
print("https://api.github.com/search/issues?per_page=1&q=" + urllib.parse.quote(f"repo:{repo} {q}", safe=":/"))
