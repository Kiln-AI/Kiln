"""Writes the expansion screen data fetched from the ClickHouse public demo (pypi.* tables).

Values were returned by these queries (run through a web-fetch tool, since the host is blocked
from the sandbox) and are transcribed here verbatim:
  monthly: SELECT project, month, sum(count) FROM pypi.pypi_downloads_per_month
           WHERE month BETWEEN '2024-12-01' AND '2026-11-01' AND project IN (...) GROUP BY project, month
  screen:  same table, month = '2026-11-01', ~60 candidate packages
  dependents: the same CTE over pypi.projects used for pypi_dependents_counts.csv
"""

import csv
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "data"

# Monthly series, first value is the first month listed; months are consecutive to 2026-11.
SERIES = {
    "agno": ("2024-12", [581, 5369, 44766, 81231, 129132, 182239, 272948, 578772, 642755, 733807, 962094, 761878, 1180376, 1194170, 1148112, 1733069, 1775954, 3755223, 3055119, 2272799, 2201255, 1900581, 2293054, 2618040]),
    "ai": ("2024-12", [2449, 3040, 3267, 3825, 3295, 2599, 2588, 2951, 2742, 2749, 2639, 4440, 3792, 4843, 10710, 10443, 9563, 6367, 3490, 15115, 29514, 107008, 108012, 181466]),
    "aisuite": ("2024-12", [18261, 18262, 23029, 34845, 47223, 51508, 46828, 81507, 100692, 73949, 81492, 64960, 45091, 58149, 48388, 55066, 53184, 50558, 60044, 52655, 55891, 27764, 59028, 73055]),
    "baml-py": ("2024-12", [29765, 41943, 41135, 59811, 73821, 75069, 76266, 123239, 184185, 278543, 230471, 257306, 214112, 216931, 282691, 379620, 392204, 388863, 426544, 489945, 732120, 738715, 540625, 550018]),
    "chatlas": ("2024-12", [1221, 701, 2491, 4860, 21518, 17269, 16236, 28371, 33297, 22922, 16662, 16441, 15368, 25916, 33526, 43257, 71253, 65438, 38431, 131545, 105965, 48507, 91875, 47946]),
    "ell-ai": ("2024-12", [20815, 13938, 16519, 23141, 33450, 39785, 13785, 26417, 13317, 22040, 25626, 30856, 52236, 99136, 79037, 72096, 87432, 46690, 80585, 112173, 145815, 60031, 53815, 38953]),
    "esperanto": ("2024-12", [6319, 2622, 5424, 4687, 4416, 2158, 5045, 6838, 5313, 6440, 8316, 11430, 15369, 20608, 22569, 26202, 23935, 20920, 37814, 46336, 45348, 71168, 82811, 58712]),
    "haystack-ai": ("2024-12", [278524, 309574, 348350, 385117, 366298, 406577, 419166, 434228, 413559, 349832, 369405, 450625, 472814, 509078, 518570, 717895, 750990, 951426, 1016994, 1059625, 826519, 587319, 627643, 766191]),
    "instructor": ("2024-12", [1062676, 1447523, 1640422, 2452962, 2856740, 3305652, 3191915, 2722257, 2832414, 4073127, 5433795, 5912226, 6017687, 7562294, 8100935, 9015110, 13082555, 14394352, 15849180, 19880373, 26637915, 8611268, 9561446, 10427289]),
    "kosong": ("2025-10", [8762, 35619, 26543, 230119, 232011, 722561, 702347, 354202, 231185, 503181, 144542, 49336, 92780, 32440]),
    "langchain-anthropic": ("2024-12", [1080427, 1367485, 1757008, 2307030, 2396460, 2387059, 2830643, 3696340, 3634796, 4790412, 7120225, 7456430, 7410062, 8747911, 12162280, 15887467, 17279812, 19468660, 21440529, 23551909, 22886591, 18106051, 22547003, 26161104]),
    "langchain-core": ("2024-12", [24452685, 27235151, 31594212, 35953805, 54045011, 52783879, 57173346, 64141011, 67000032, 64105157, 72125318, 73734821, 73862291, 78856181, 84873282, 103840596, 107273251, 132831270, 170947627, 176017959, 169249021, 146804123, 159702109, 158033718]),
    "langchain-openai": ("2024-12", [7714571, 9201130, 10602346, 12491280, 14135938, 16446070, 17271027, 21845448, 23956550, 27143991, 33489469, 35607243, 36465359, 39879510, 45788904, 54111736, 63294249, 70343816, 69958929, 69458995, 69352842, 37917068, 44046543, 47095781]),
    "litelm": ("2026-03", [2369, 1552, 1048, 2831, 1700, 1076, 1660, 4369, 7031]),
    "llama-index-core": ("2024-12", [2950896, 3084417, 3341649, 4818453, 4453691, 4122671, 4085797, 4069812, 4411439, 8207882, 5197403, 6020520, 5285310, 4928757, 5269065, 6797244, 6777747, 11894282, 15838472, 16404018, 13350864, 6773919, 6417166, 5489897]),
    "llama-index-llms-anthropic": ("2024-12", [95826, 96407, 134210, 209919, 249478, 153500, 190643, 216728, 270228, 273603, 292518, 293365, 273788, 280627, 339731, 408461, 458076, 1158921, 467241, 418469, 420423, 293177, 308925, 394775]),
    "llama-index-llms-openai": ("2024-12", [2186492, 2450401, 2433125, 3405849, 3531842, 3659742, 3437815, 3246967, 3168013, 3255000, 4290507, 4434290, 3972035, 3856474, 5588910, 6969045, 6772256, 19192681, 38172168, 39166216, 28257294, 3957005, 3332867, 2307317]),
    "lm15": ("2026-04", [822, 227, 1004, 202, 183, 2790, 10721, 5436]),
    "magentic": ("2024-12", [9357, 12339, 8328, 12318, 11770, 9237, 8540, 9869, 10677, 9202, 11045, 8831, 7582, 11272, 13103, 18792, 20457, 24439, 26758, 21912, 20412, 15479, 24958, 29023]),
    "mirascope": ("2024-12", [13778, 13849, 17234, 25976, 22034, 20916, 22713, 26940, 25986, 22438, 57754, 26652, 27000, 33754, 41576, 58978, 69569, 72577, 106975, 70303, 36105, 23224, 33150, 23170]),
    "openrouter": ("2024-12", [1850, 2309, 4102, 6170, 8288, 8414, 8348, 14897, 11341, 11985, 18811, 20076, 28659, 56575, 96167, 203103, 332034, 562334, 813510, 1865574, 3778150, 1705820, 2275512, 2303416]),
    "strands-agents": ("2025-05", [22597, 88308, 260626, 603071, 1236818, 1387617, 1515432, 1702856, 3964124, 5122373, 5388029, 5414454, 9775091, 34427588, 36172755, 37190013, 37227208, 39217152, 38188560]),
}

NOV_2026_SCREEN = """openai 388245457
anthropic 211979123
google-genai 165621844
langchain-core 158033718
langchain 155895844
litellm 106681449
langchain-openai 47095781
strands-agents 38188560
pydantic-ai-slim 37129803
langchain-anthropic 26161104
openai-agents 19812182
groq 15793355
mistralai 13887620
ollama 12519347
google-adk 11247419
cohere 10905300
instructor 10427289
dspy 6621380
llama-index-core 5489897
agno 2618040
openrouter 2303416
outlines 1305635
langchain-litellm 1163116
haystack-ai 766191
smolagents 749176
llm 659106
baml-py 550018
any-llm-sdk 246381
ai 181466
aisuite 73055
griptape 66427
esperanto 58712
chatlas 47946
tensorzero 39099
ell-ai 38953
kosong 32440
magentic 29023
marvin 27692
mirascope 23170
ai-sdk-python 10685
llmai 8444
litelm 7031
any-agent 6081
genai 5925
lm15 5436
dot-inference 5430
rigging 4295
promptic 3787
kani 3444
llm-api-adapter 3222
celeste-ai 2809
onellm 2281
bridgellm 1065
justllms 1023
llm-sdk 945
borgllm 854
llmgate 764
unillm 600
simplemind 383
python-ai-sdk 224
cyra-ai 113"""

DEPENDENTS = """langchain-core 3679 2969 2291
langchain-openai 1914 1023 1327
llama-index-core 1399 1203 1040
langchain-anthropic 707 440 408
instructor 324 176 251
haystack-ai 298 265 222
strands-agents 186 163 113
agno 149 106 73
llama-index-llms-openai 146 79 104
openrouter 27 22 15
aisuite 22 4 20
baml-py 20 9 17
mirascope 17 5 13
chatlas 12 9 7
magentic 6 2 4
ell-ai 5 2 3
kosong 3 2 3
lm15 2 2 1
ai 2 2 2
esperanto 2 1 2
litelm 1 1 1"""


def months(start: str, n: int) -> list[str]:
    y, m = map(int, start.split("-"))
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}-01")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def main() -> None:
    with open(D / "X_clickpy_monthly_downloads.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["project", "month", "downloads"])
        for p, (start, vals) in sorted(SERIES.items()):
            ms = months(start, len(vals))
            assert ms[-1] == "2026-11-01", p
            for m, v in zip(ms, vals):
                w.writerow([p, m, v])
    with open(D / "X_screen_nov2026_downloads.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["project", "downloads_2026_11"])
        for line in NOV_2026_SCREEN.splitlines():
            w.writerow(line.split())
    with open(D / "X_pypi_dependents_counts.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["library", "dependents_latest_release", "dependents_released_last_12m", "dependents_required_non_optional"])
        for line in DEPENDENTS.splitlines():
            w.writerow(line.split())


if __name__ == "__main__":
    main()
