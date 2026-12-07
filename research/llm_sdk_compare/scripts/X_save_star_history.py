"""GH Archive WatchEvents per month for the expansion repos (ClickHouse public demo, github.github_events),
transcribed from the query result fetched through a web-fetch tool. Old repo names are folded into the
current one: hwchase17/langchain, jerryjliu/{gpt_index,llama_index}, jxnl/instructor, strands-agents/sdk-python.
The archive mirror under-counts from Oct 2025 (see REPORT.md data gaps), so charts use it only to Sep 2025."""
import csv
from pathlib import Path

ROWS = {
    "567-labs/instructor": ("2023-08", [96, 223, 201, 1042, 399, 426, 378, 411, 987, 597, 658, 442, 398, 351, 312, 354, 352, 446, 378, 335, 313, 262, 144, 148, 122, 101, 100, 54, 71, 74, 45, 45, 26, 22, 7, 0, 2, 9, 1, 2]),
    "andrewyng/aisuite": ("2024-11", [5327, 3337, 415, 1477, 317, 163, 159, 50, 90, 24, 22, 73, 87, 208, 53, 27, 37, 18, 4, 39, 3, 1, 14, 0, 1]),
    "langchain-ai/langchain": ("2022-10", [143, 431, 834, 3587, 3169, 9278, 13690, 9923, 7527, 5487, 3567, 3063, 2904, 3623, 2720, 3127, 2310, 3090, 2929, 2679, 2225, 2061, 1946, 1517, 1427, 1529, 1936, 2266, 2746, 2839, 1973, 1738, 1288, 1446, 1270, 1185, 771, 930, 1009, 973, 731, 816, 665, 241, 87, 15, 14, 183, 36, 27, 5]),
    "run-llama/llama_index": ("2022-11", [146, 384, 2342, 1472, 5103, 3866, 2201, 1674, 1450, 1163, 1192, 1158, 1380, 1452, 1509, 1170, 1440, 1117, 1054, 903, 982, 1017, 757, 637, 640, 673, 792, 927, 1076, 749, 597, 422, 484, 360, 319, 199, 236, 251, 249, 188, 171, 148, 71, 29, 4, 2, 38, 13, 1]),
    "strands-agents/harness-sdk": ("2025-05", [950, 404, 429, 291, 294, 110, 107, 248, 79, 60, 48, 43, 21, 14, 1, 3, 54, 9, 4, 2]),
    "vercel-labs/ai-python": ("2026-05", [1, 0, 1]),
}

out = Path(__file__).resolve().parent.parent / "data" / "X_gharchive_watch_events_monthly.csv"
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["repo", "month", "watch_events"])
    for repo, (start, vals) in ROWS.items():
        y, m = map(int, start.split("-"))
        for v in vals:
            w.writerow([repo, f"{y:04d}-{m:02d}-01", v])
            m += 1
            if m == 13:
                y, m = y + 1, 1
