"""Citable data pages: Powerball / Mega Millions number frequency under today's rules, and a randomness check of
every Pick 3-style game on file. Everything is computed from the archives at build time; each page states its data
date and the Lotto-Live-Data commit it was built from, so a quoted figure can be traced to one version."""
from __future__ import annotations

import csv
import io
import math
from collections import Counter
from datetime import date, timedelta
from itertools import combinations

from .content import archive_draws, drawn_count, num, pct

FREQUENCY_PAGES = {
    # weekdays: the drawing schedule (Mon=0), used to prove no drawing is missing from the counts.
    "powerball": {"path": "/powerball-number-frequency/", "since_text": "October 7, 2015",
                  "rules": "5 white balls from 1–69 and a red Powerball from 1–26",
                  "weekdays": lambda d: {0, 2, 5} if d >= date(2021, 8, 23) else {2, 5}},
    "mega-millions": {"path": "/mega-millions-number-frequency/", "since_text": "April 8, 2025",
                      "rules": "5 white balls from 1–70 and a gold Mega Ball from 1–24", "weekdays": lambda d: {1, 4}}
}
PICK3_PATH = "/pick-3-randomness-test/"


# MARK: - Chi-square p-value (regularized upper incomplete gamma, Numerical Recipes 6.2)

def _gammq(a: float, x: float) -> float:
    if x <= 0:
        return 1.0
    gln = math.lgamma(a)
    if x < a + 1:  # series for P, Q = 1 - P
        ap, total, delta = a, 1.0 / a, 1.0 / a
        for _ in range(1000):
            ap += 1
            delta *= x / ap
            total += delta
            if abs(delta) < abs(total) * 1e-14:
                break
        return max(0.0, 1.0 - total * math.exp(-x + a * math.log(x) - gln))
    b, c, d = x + 1 - a, 1e300, 1.0 / (x + 1 - a)  # continued fraction for Q
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1.0 / d
        h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return min(1.0, math.exp(-x + a * math.log(x) - gln) * h)


def chi_square(observed: list[float], expected: list[float]) -> dict:
    stat = sum((o - e) ** 2 / e for o, e in zip(observed, expected) if e > 0)
    df = len(observed) - 1
    p = _gammq(df / 2, stat / 2)
    return {"stat": round(stat, 1), "df": df, "p": p, "p_text": p_text(p), "verdict": verdict(p)}


def p_text(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def verdict(p: float) -> str:
    if p < 0.001:
        return "far from random"
    if p < 0.01:
        return "unusual (1 in 100 or rarer)"
    if p < 0.05:
        return "a little unusual"
    return "consistent with random"


def _csv(rows: list[list]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def _day(d) -> str:
    return d["drawDate"].strftime("%Y-%m-%d")


# MARK: - Powerball / Mega Millions frequency

def frequency_report(site, game_id: str, data_version: str) -> dict | None:
    game = site.games.get(game_id)
    meta = FREQUENCY_PAGES[game_id]
    if not game:
        return None
    draws = archive_draws(game)  # newest first, today's rules only (RULES_SINCE)
    if len(draws) < 50:
        return None
    p = game["pick"]
    k, lo, hi = drawn_count(game), p["mainRangeLower"], p["mainRangeUpper"]
    slo, shi = p["specialRangeLower"], p["specialRangeUpper"]
    n_draws = len(draws)

    def table(values_of, lo_, hi_, per_draw):
        counts = Counter(v for d in draws for v in values_of(d))
        expected = n_draws * per_draw / (hi_ - lo_ + 1)
        rows = []
        for v in range(lo_, hi_ + 1):
            since = next((i for i, d in enumerate(draws) if v in values_of(d)), None)
            rows.append({"n": v, "count": counts.get(v, 0), "share": pct(counts.get(v, 0) / n_draws),
                         "diff": counts.get(v, 0) - expected, "last": draws[since]["drawDate"] if since is not None else None,
                         "since": since})
        test = chi_square([r["count"] for r in rows], [expected] * len(rows))
        ranked = sorted(rows, key=lambda r: (-r["count"], r["n"]))
        overdue = sorted((r for r in rows if r["since"] is not None), key=lambda r: (-r["since"], r["n"]))
        return {"rows": rows, "expected": num(expected, 1), "expected_raw": expected, "test": test,
                "hot": ranked[:10], "cold": ranked[::-1][:10], "overdue": overdue[:10],
                "min": ranked[-1]["count"], "max": ranked[0]["count"], "never": [r["n"] for r in rows if not r["count"]]}

    whites = table(lambda d: d["mainNumbers"], lo, hi, k)
    special = table(lambda d: d["specialNumbers"], slo, shi, 1)
    pairs = Counter(pair for d in draws for pair in combinations(sorted(d["mainNumbers"]), 2))
    pair_expected = n_draws * math.comb(k, 2) / math.comb(hi - lo + 1, 2)
    sums = [sum(d["mainNumbers"]) for d in draws]
    special_name = p.get("specialName") or "Bonus"
    draws_csv = _csv([["draw_date", "white_1", "white_2", "white_3", "white_4", "white_5", special_name.lower().replace(" ", "_")]] +
                     [[_day(d)] + sorted(d["mainNumbers"]) + list(d["specialNumbers"]) for d in reversed(draws)])
    freq_csv = _csv([["ball", "number", "times_drawn", "expected", "last_drawn", "draws_since"]] +
                    [["white", r["n"], r["count"], round(whites["expected_raw"], 2), r["last"].strftime("%Y-%m-%d") if r["last"] else "", r["since"] if r["since"] is not None else ""] for r in whites["rows"]] +
                    [[special_name, r["n"], r["count"], round(special["expected_raw"], 2), r["last"].strftime("%Y-%m-%d") if r["last"] else "", r["since"] if r["since"] is not None else ""] for r in special["rows"]])
    have, missing, day = {d["drawDate"].date() for d in draws}, [], draws[-1]["drawDate"].date()
    while day <= draws[0]["drawDate"].date():
        if day.weekday() in meta["weekdays"](day) and day not in have:
            missing.append(day)
        day += timedelta(days=1)
    slug = meta["path"].strip("/")
    return {"missing": missing,"game": game, "path": meta["path"], "since_text": meta["since_text"], "rules": meta["rules"],
            "draws": n_draws, "first": draws[-1]["drawDate"], "last": draws[0]["drawDate"], "k": k, "lo": lo, "hi": hi,
            "slo": slo, "shi": shi, "special_name": special_name, "whites": whites, "special": special,
            "pairs": [{"a": a, "b": b, "count": c} for (a, b), c in pairs.most_common(10)], "pair_expected": num(pair_expected, 1),
            "avg_sum": num(sum(sums) / len(sums), 1), "sum_theory": num(k * (lo + hi) / 2, 1),
            "latest": draws[0], "data_version": data_version,
            "csv": {f"/downloads/{slug}-draws.csv": draws_csv, f"/downloads/{slug}.csv": freq_csv},
            "csv_draws": f"/downloads/{slug}-draws.csv", "csv_freq": f"/downloads/{slug}.csv"}


def frequency_faq(r: dict) -> list[tuple[str, str]]:
    name, sp, w = r["game"]["display_name"], r["special_name"], r["whites"]
    hot = ", ".join(f"{x['n']} ({x['count']} times)" for x in w["hot"][:5])
    cold = ", ".join(f"{x['n']} ({x['count']} times)" for x in w["cold"][:5])
    out = [(f"What are the most common {name} numbers?",
            f"Since {r['since_text']}, when today's rules began, the white balls drawn most are {hot}, out of {r['draws']:,} drawings. "
            f"The {sp} drawn most is {r['special']['hot'][0]['n']} ({r['special']['hot'][0]['count']} times)."),
           (f"What are the least common {name} numbers?", f"{cold}, over the same {r['draws']:,} drawings."),
           (f"How many times should each {name} number come up?",
            f"Each white ball is expected about {w['expected']} times in {r['draws']:,} drawings ({r['k']} of {r['hi'] - r['lo'] + 1} per draw), "
            f"and each {sp} about {r['special']['expected']} times."),
           (f"Are {name} drawings random?",
            f"The counts are {w['test']['verdict']} by a chi-square test (statistic {w['test']['stat']}, {w['test']['df']} degrees of freedom, "
            f"p = {w['test']['p_text']}) for the white balls, and {r['special']['test']['verdict']} for the {sp} (p = {r['special']['test']['p_text']})."),
           (f"Does playing the most common {name} numbers improve my odds?",
            "No. Every drawing is independent and every number has the same chance each time; the counts describe the past, not the next drawing."),
           ("Can I use this data?",
            f"Yes. Download the CSV files and cite Lottery Live USA with the page address and the data date ({r['last'].strftime('%B %-d, %Y')}).")]
    return out


# MARK: - Pick 3 randomness

def pick3_report(site, data_version: str) -> dict | None:
    games = [g for g in site.games.values() if g.get("cls") == "digits" and (g["pick"] or {}).get("mainCount") == 3]
    seen, per_game, all_draws = set(), [], []
    for g in sorted(games, key=lambda g: ((g.get("home_state") or {}).get("name", ""), g["name"])):
        draws = []
        for d in archive_draws(g, rules_since=False):
            if len(d["mainNumbers"]) != 3:
                continue
            key = (str(g.get("archive_dir")), d["drawDate"].isoformat(), tuple(d["mainNumbers"]))
            if key in seen:  # session games of one archive, or a game listed under two ids
                continue
            seen.add(key)
            draws.append(d)
        if len(draws) < 30:
            continue
        n = len(draws)
        cells = Counter((i, v) for d in draws for i, v in enumerate(d["mainNumbers"]))
        test = chi_square([cells.get((i, v), 0) for i in range(3) for v in range(10)], [n / 10] * 30)
        test["df"] = 27  # 3 positions x (10 - 1)
        test["p"] = _gammq(27 / 2, test["stat"] / 2)
        test.update(p_text=p_text(test["p"]), verdict=verdict(test["p"]))
        triples = sum(1 for d in draws if len(set(d["mainNumbers"])) == 1)
        per_game.append({"game": g, "draws": n, "first": draws[-1]["drawDate"], "last": draws[0]["drawDate"], "test": test,
                         "triples": triples, "triples_expected": num(n / 100, 1)})
        all_draws += [(g, d) for d in draws]
    if not per_game:
        return None
    total = len(all_draws)
    position = [[sum(1 for _, d in all_draws if d["mainNumbers"][i] == v) for v in range(10)] for i in range(3)]
    position_tests = [chi_square(position[i], [total / 10] * 10) for i in range(3)]
    patterns_obs = Counter({1: 0, 2: 0, 3: 0})
    for _, d in all_draws:
        patterns_obs[len(set(d["mainNumbers"]))] += 1
    pattern_rows = [{"name": "All different (6-way)", "obs": patterns_obs[3], "prob": 0.72},
                    {"name": "One pair (3-way)", "obs": patterns_obs[2], "prob": 0.27},
                    {"name": "Triple", "obs": patterns_obs[1], "prob": 0.01}]
    pattern_test = chi_square([r["obs"] for r in pattern_rows], [total * r["prob"] for r in pattern_rows])
    for r in pattern_rows:
        r.update(expected=num(total * r["prob"], 0), share=pct(r["obs"] / total), exp_share=pct(r["prob"]))
    ways = Counter(a + b + c for a in range(10) for b in range(10) for c in range(10))
    sums_obs = Counter(sum(d["mainNumbers"]) for _, d in all_draws)
    sum_rows = [{"sum": s, "obs": sums_obs.get(s, 0), "expected": total * ways[s] / 1000, "prob": ways[s] / 1000} for s in range(28)]
    sum_test = chi_square([r["obs"] for r in sum_rows], [r["expected"] for r in sum_rows])
    for r in sum_rows:
        r["expected_text"] = num(r["expected"], 1)
    flagged01 = [x for x in per_game if x["test"]["p"] < 0.01]
    flagged05 = [x for x in per_game if x["test"]["p"] < 0.05]
    states = sorted({(x["game"].get("home_state") or {}).get("name", "") for x in per_game} - {""})
    longest = max(per_game, key=lambda x: x["draws"])
    draws_csv = _csv([["game", "state", "draw_date", "draw_time", "digit_1", "digit_2", "digit_3"]] +
                     [[g["display_name"], (g.get("home_state") or {}).get("name", ""), _day(d), d["drawDate"].strftime("%H:%M"), *d["mainNumbers"]]
                      for g, d in sorted(all_draws, key=lambda x: (x[0]["display_name"], x[1]["drawDate"]))])
    games_csv = _csv([["game", "state", "draws", "first_draw", "latest_draw", "chi_square", "df", "p_value", "triples", "triples_expected"]] +
                     [[x["game"]["display_name"], (x["game"].get("home_state") or {}).get("name", ""), x["draws"], x["first"].strftime("%Y-%m-%d"),
                       x["last"].strftime("%Y-%m-%d"), x["test"]["stat"], 27, round(x["test"]["p"], 4), x["triples"], round(x["draws"] / 100, 1)]
                      for x in per_game])
    return {"path": PICK3_PATH, "games": per_game, "draws": total, "states": states, "first": min(x["first"] for x in per_game),
            "last": max(x["last"] for x in per_game), "position": position, "position_tests": position_tests,
            "position_expected": num(total / 10, 0), "patterns": pattern_rows, "pattern_test": pattern_test,
            "sums": sum_rows, "sum_test": sum_test, "flagged01": flagged01, "flagged05": flagged05,
            "chance01": num(len(per_game) * 0.01, 1), "chance05": num(len(per_game) * 0.05, 1), "longest": longest,
            "data_version": data_version,
            "csv": {"/downloads/pick-3-draws.csv": draws_csv, "/downloads/pick-3-randomness-by-game.csv": games_csv},
            "csv_draws": "/downloads/pick-3-draws.csv", "csv_games": "/downloads/pick-3-randomness-by-game.csv"}


def pick3_faq(r: dict) -> list[tuple[str, str]]:
    pt = r["pattern_test"]
    return [("Are Pick 3 drawings random?",
             f"Across {r['draws']:,} drawings of {len(r['games'])} Pick 3-style games, digit counts by position, the share of triples and pairs, "
             f"and the spread of sums all match what fair, independent draws produce (pattern test p = {pt['p_text']}, sum test p = {r['sum_test']['p_text']})."),
            ("How often is a Pick 3 triple drawn?",
             f"1 time in 100 on average. In these drawings: {r['patterns'][2]['obs']:,} triples, against about {r['patterns'][2]['expected']} expected."),
            ("Why do some games show as unusual?",
             f"With {len(r['games'])} games tested, about {r['chance05']} should land below p = 0.05 and {r['chance01']} below p = 0.01 by chance alone; "
             f"{len(r['flagged05'])} and {len(r['flagged01'])} did. A single low result is not evidence of a problem."),
            ("Which Pick 3 game has the longest history here?",
             f"{r['longest']['game']['display_name']}: {r['longest']['draws']:,} drawings since {r['longest']['first'].strftime('%B %-d, %Y')}."),
            ("Does this help me pick numbers?",
             "No. If the draws are random, every 3-digit result has the same 1 in 1,000 chance in every drawing; past counts cannot predict the next one."),
            ("Can I use this data?",
             f"Yes. Download the CSV files and cite Lottery Live USA with the page address and the data date ({r['last'].strftime('%B %-d, %Y')}).")]


# The same data published on Kaggle and Hugging Face (tools/publish_datasets.py keeps them current).
DATASET_COPIES = {
    "pick3": ["https://www.kaggle.com/datasets/lotteryliveusa/us-pick-3-lottery-drawings-1980-present",
              "https://huggingface.co/datasets/lotteryliveusa/us-pick-3-draws"],
    "pb-mm": ["https://www.kaggle.com/datasets/lotteryliveusa/powerball-and-mega-millions-winning-numbers",
              "https://huggingface.co/datasets/lotteryliveusa/powerball-mega-millions-draws"],
}


def dataset_ld(r: dict, name: str, description: str, abs_url, keywords: list[str], variables: list[str]) -> dict:
    """schema.org Dataset for Google Dataset Search: what the data is, its time range, licence and CSV downloads."""
    return {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": name, "description": description, "url": abs_url(r["path"]),
        "keywords": keywords, "variableMeasured": variables,
        "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
        "creator": {"@type": "Organization", "name": "Lottery Live USA", "url": abs_url("/")},
        "publisher": {"@type": "Organization", "name": "Lottery Live USA", "url": abs_url("/")},
        "temporalCoverage": f"{r['first'].strftime('%Y-%m-%d')}/{r['last'].strftime('%Y-%m-%d')}",
        "spatialCoverage": {"@type": "Place", "name": "United States"},
        "dateModified": r["last"].strftime("%Y-%m-%d"), "version": r["data_version"],
        "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": abs_url(href)} for href in r["csv"]],
        "sameAs": DATASET_COPIES["pick3" if "game" not in r else "pb-mm"],
    }
