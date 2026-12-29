"""Data-driven page content: odds math, draw analytics, schedules, FAQs and related links.

Everything here is computed from each game's own rules (config.json pickRule / payoutTable) and its stored
draws, so every page carries its own numbers. Wording rules (see website-wheels memory): describe past draws
only; never call a number "due" or "overdue", and never say a strategy raises or cannot raise the odds.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
import re
from itertools import combinations, combinations_with_replacement, product
from math import comb, factorial
from statistics import mean
from zoneinfo import ZoneInfo

from .model import TZ_ABBR, format_money

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAIN_ZONES = [("ET", "America/New_York"), ("CT", "America/Chicago"), ("MT", "America/Denver"), ("PT", "America/Los_Angeles")]
ZONE_ABBR = {**TZ_ABBR, "America/Anchorage": "AKT", "Pacific/Honolulu": "HT", "America/Indiana/Indianapolis": "ET",
             "America/Detroit": "ET", "America/Kentucky/Louisville": "ET", "America/Boise": "MT", "America/St_Thomas": "AST"}


# MARK: - Formatting helpers

def one_in(p: float) -> str:
    if p <= 0:
        return "—"
    x = 1 / p
    if x < 10:
        return f"1 in {x:,.2f}"
    if x < 1000:
        return f"1 in {x:,.1f}"
    return f"1 in {x:,.0f}"


def pct(p: float, digits: int = 1) -> str:
    if p == 0:
        return "0%"
    if p < 0.000001:
        return "<0.0001%"
    if p < 0.001:
        return f"{p * 100:.4f}%"
    if p < 0.01:
        return f"{p * 100:.2f}%"
    return f"{p * 100:.{digits}f}%"


def num(x: float, digits: int = 1) -> str:
    return f"{x:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{x:,.0f}"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


def years_text(draws: float, per_year: float) -> str:
    if per_year <= 0:
        return "—"
    y = draws / per_year
    if y < 1:
        w = max(1, round(y * 52))
        return f"about {w:,} week{'s' if w != 1 else ''}"
    if y < 1000:
        return f"about {y:,.0f} years" if y >= 10 else f"about {y:,.1f} years"
    return f"about {y:,.0f} years"


def date_text(d: datetime) -> str:
    return d.strftime("%b %-d, %Y")


def join_words(items: list[str]) -> str:
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# MARK: - Game classification

def classify(game: dict) -> str | None:
    """lotto (k of N, k drawn), keno (k spots, more drawn), digits (Pick 2-5), pop (one number drawn) or None."""
    p, kind = game["pick"], game["match_kind"]
    if game["shape"] != "numeric" or not p or kind in ("caribbeanNumbersMatch", "dateFieldsMatch") or p.get("mainCount") is None:
        return None
    lo, hi, k = p["mainRangeLower"], p["mainRangeUpper"], p["mainCount"]
    if lo == 0 and hi == 9 and (kind.startswith("positionalDigits") or not p.get("mainMustBeUnique", True)):
        return "digits"
    if kind == "membershipPick":
        return "pop"
    sizes = Counter(len(d["mainNumbers"]) for d in game["drawings"] if d["mainNumbers"])
    if not sizes:
        return None
    drawn = sizes.most_common(1)[0][0]
    if drawn > k:
        return "keno"
    if drawn == k and p.get("mainMustBeUnique", True):
        return "lotto"
    return None


def pool_range(game: dict, cls: str) -> tuple[int, int]:
    p = game["pick"]
    lo, hi = p["mainRangeLower"], p["mainRangeUpper"]
    if cls == "pop" and lo == 0 and not any(0 in d["mainNumbers"] for d in game["drawings"]):
        lo = 1  # some configs list 0-15 for Cash Pop; its balls are 1-15
    return lo, hi


def drawn_count(game: dict) -> int:
    sizes = Counter(len(d["mainNumbers"]) for d in game["drawings"] if d["mainNumbers"])
    return sizes.most_common(1)[0][0] if sizes else 0


def special_pool(game: dict) -> tuple[int, int] | None:
    p = game["pick"] or {}
    if p.get("specialCount") == 1 and p.get("specialRangeLower") is not None and p.get("specialRangeUpper") is not None:
        return p["specialRangeLower"], p["specialRangeUpper"]
    return None


def draws_per_week(game: dict) -> int:
    days = {d["drawDate"].weekday() for d in game["drawings"][:40]}
    return len(days) or 1


def tier_value(game: dict, keys: list[str]) -> float | None:
    """Fixed base prize in dollars for the first matching tier key; None for jackpots, pari-mutuel or unlisted tiers."""
    tiers = {str(t.get("tierKey")): t for t in game["payout"]}
    for key in keys:
        t = tiers.get(key)
        if t is not None:
            return None if t.get("isJackpotTier") or t.get("basePrize") is None else float(t["basePrize"])
    return None


def tier_prize(game: dict, keys: list[str]) -> str | None:
    tiers = {str(t.get("tierKey")): t for t in game["payout"]}
    for key in keys:
        t = tiers.get(key)
        if t is None:
            continue
        if t.get("isJackpotTier"):
            return game["jackpot"]["text"] if game.get("jackpot") else "Jackpot"
        if t.get("basePrize") is not None:
            return format_money(Decimal(str(t["basePrize"])))
        return "Varies"
    return None


def price_of(game: dict) -> float | None:
    if game.get("national_price") is not None:
        return game["national_price"]
    p = game["pick"] or {}
    if p.get("price"):
        return float(p["price"])
    return float(game["ticket_price"]) if game.get("ticket_price") else None


def money2(x: float | None) -> str:
    if x is None:
        return "—"
    return f"${x:,.2f}" if x != int(x) else f"${int(x):,}"


# MARK: - Odds

def lotto_odds(game: dict, cls: str) -> dict:
    lo, hi = pool_range(game, cls)
    n_pool = hi - lo + 1
    k = game["pick"]["mainCount"]
    drawn = k if cls == "lotto" else drawn_count(game)
    pk = game["pick"] or {}
    s_k = pk.get("specialCount") or 0
    s_pool = (pk["specialRangeUpper"] - pk["specialRangeLower"] + 1) if cls == "lotto" and s_k and pk.get("specialRangeLower") is not None \
        and pk.get("specialRangeUpper") is not None else None
    s_total = comb(s_pool, s_k) if s_pool else 1
    s_name = pk.get("specialName") or "bonus"
    total = comb(n_pool, k)
    rows = []
    for m in range(k, -1, -1):
        if m > drawn or k - m > n_pool - drawn:
            continue
        main_ways = comb(drawn, m) * comb(n_pool - drawn, k - m)
        p_main = main_ways / total
        if s_pool:
            for j in range(s_k, -1, -1):
                if s_k - j > s_pool - s_k:
                    continue
                s_ways = comb(s_k, j) * comb(s_pool - s_k, s_k - j)
                p = p_main * s_ways / s_total
                label = (f"{m} + {s_name}" if j else f"{m} + 0") if s_k == 1 else f"{m} + {j}"
                keys = [f"{m}+{j}"]
                prize = tier_prize(game, keys)
                rows.append({"label": label, "m": m, "s": j, "p": p, "odds": one_in(p), "pct": pct(p, 2), "prize": prize,
                             "value": tier_value(game, keys), "ways": main_ways * s_ways})
        else:
            keys = [str(m), f"{m}+0", f"{m}of{k}"]
            prize = tier_prize(game, keys)
            rows.append({"label": f"Match {m} of {k}", "m": m, "s": 0, "p": p_main, "odds": one_in(p_main), "pct": pct(p_main, 2),
                         "prize": prize, "value": tier_value(game, keys), "ways": main_ways})
    combos = total * s_total
    for r in rows:
        p_at_least = sum(comb(drawn, j) * comb(n_pool - drawn, k - j) for j in range(r["m"], min(k, drawn) + 1)
                         if k - j <= n_pool - drawn) / total
        r["at_least"] = one_in(p_at_least)
    top = rows[0]
    prized = [r for r in rows if r["prize"] and r["prize"] not in ("$0", "No prize")]
    p_any = sum(r["p"] for r in prized) if len(prized) >= 2 else None
    return {"kind": cls, "n_pool": n_pool, "k": k, "drawn": drawn, "s_pool": s_pool, "s_k": s_k, "s_total": s_total, "lo": lo, "hi": hi,
            "total_main": total, "combos": combos, "rows": rows, "p_top": top["p"], "top_label": top["label"],
            "p_any": p_any, "any_tiers": len(prized), "special_name": (game["pick"] or {}).get("specialName")}


def digit_patterns(n: int) -> list[dict]:
    """Every n-digit result grouped by its repeat pattern, with the box 'ways' of each."""
    groups: dict[tuple, int] = Counter()
    for digits in product(range(10), repeat=n):
        groups[tuple(sorted(Counter(digits).values(), reverse=True))] += 1
    out = []
    for sig, count in sorted(groups.items(), key=lambda kv: -factorial(n) // _prod_fact(kv[0])):
        ways = factorial(n) // _prod_fact(sig)
        out.append({"sig": sig, "count": count, "ways": ways, "name": pattern_name(sig, n), "p": count / 10 ** n})
    return out


def _prod_fact(sig) -> int:
    r = 1
    for c in sig:
        r *= factorial(c)
    return r


def pattern_name(sig: tuple, n: int) -> str:
    if sig[0] == 1:
        return "All digits different"
    if sig[0] == n:
        return "All digits the same"
    names = {2: "pair", 3: "triple", 4: "four of a kind"}
    parts = Counter(c for c in sig if c > 1)
    words = []
    for c in sorted(parts, reverse=True):
        w = names.get(c, f"{c} alike")
        words.append(("two " + w + "s") if parts[c] == 2 and c == 2 else (("one " if parts[c] == 1 else f"{parts[c]} ") + w))
    return ", ".join(words).capitalize()


def digit_odds(game: dict) -> dict:
    n = game["pick"]["mainCount"]
    patterns = digit_patterns(n)
    space = 10 ** n
    rows = [{"label": "Straight (exact order)", "p": 1 / space, "odds": one_in(1 / space), "prize": tier_prize(game, ["straight"]),
             "value": tier_value(game, ["straight"]),
             "note": f"1 of the {space:,} possible results"}]
    for pt in patterns:
        if pt["ways"] < 2:
            continue
        p = pt["ways"] / space
        rows.append({"label": f"Box, {pt['ways']}-way ({pt['name'].lower()})", "p": p, "odds": one_in(p),
                     "prize": tier_prize(game, [f"box{pt['ways']}way"] + (["box"] if n == 2 else [])),
                     "value": tier_value(game, [f"box{pt['ways']}way"] + (["box"] if n == 2 else [])),
                     "note": f"any order of a pick with this pattern: {pt['ways']} of {space:,} results"})
    if n >= 3:
        rows.append({"label": "Front pair / back pair", "p": 1 / 100, "odds": one_in(1 / 100),
                     "prize": tier_prize(game, ["frontpair", "backpair"]), "value": tier_value(game, ["frontpair", "backpair"]), "note": "2 digits in exact position"})
    return {"kind": "digits", "n": n, "space": space, "rows": rows, "patterns": patterns, "p_top": 1 / space,
            "top_label": "Straight", "combos": space, "p_any": None}


def pop_odds(game: dict) -> dict:
    lo, hi = pool_range(game, "pop")
    n_pool = hi - lo + 1
    rows = [{"label": f"Play {c} number{'s' if c > 1 else ''}", "p": c / n_pool, "odds": one_in(c / n_pool), "pct": pct(c / n_pool)}
            for c in range(1, min(n_pool, 8) + 1)]
    return {"kind": "pop", "n_pool": n_pool, "lo": lo, "hi": hi, "rows": rows, "p_top": 1 / n_pool, "top_label": "Your number drawn",
            "combos": n_pool, "p_any": 1 / n_pool}


def odds_for(game: dict, cls: str | None) -> dict | None:
    if cls in ("lotto", "keno"):
        return lotto_odds(game, cls)
    if cls == "digits":
        return digit_odds(game)
    if cls == "pop":
        return pop_odds(game)
    return None


def perspective(odds: dict, per_year: float, price: float | None) -> list[dict]:
    """Chance of hitting the top tier (and any prize) over a year at 1-100 tickets per draw."""
    rows = []
    for tickets in (1, 5, 10, 50, 100):
        draws = per_year
        p_top_year = 1 - (1 - odds["p_top"]) ** (tickets * draws)
        p_any_draw = 1 - (1 - odds["p_any"]) ** tickets if odds.get("p_any") else None
        rows.append({"tickets": tickets, "cost_year": money2(price * tickets * per_year) if price else "—",
                     "top_year": one_in(p_top_year) if p_top_year < 0.5 else pct(p_top_year),
                     "any_draw": pct(p_any_draw) if p_any_draw is not None else "—"})
    return rows


# MARK: - Draw analytics

def lotto_draw_facts(nums: list[int], lo: int, hi: int) -> dict:
    mid = (lo + hi) // 2
    odd = sum(1 for n in nums if n % 2)
    low = sum(1 for n in nums if n <= mid)
    s = sorted(nums)
    consec = sum(1 for a, b in zip(s, s[1:]) if b == a + 1)
    return {"sum": sum(nums), "odd": odd, "even": len(nums) - odd, "low": low, "high": len(nums) - low,
            "spread": s[-1] - s[0] if s else 0, "consec": consec}


def sum_distribution(lo: int, hi: int, k: int) -> dict[int, int]:
    """Number of k-number combinations from lo..hi with each total (unique numbers)."""
    dp = [Counter() for _ in range(k + 1)]
    dp[0][0] = 1
    for n in range(lo, hi + 1):
        for c in range(k, 0, -1):
            for s, ways in list(dp[c - 1].items()):
                dp[c][s + n] += ways
    return dict(dp[k])


def digit_sum_distribution(n: int) -> dict[int, int]:
    dist = Counter({0: 1})
    for _ in range(n):
        nxt = Counter()
        for s, w in dist.items():
            for d in range(10):
                nxt[s + d] += w
        dist = nxt
    return dict(dist)


def bucketize(dist: dict[int, int], observed: Counter, total_draws: int, buckets: int = 8) -> list[dict]:
    keys = sorted(dist)
    lo, hi = keys[0], keys[-1]
    width = max(1, -(-(hi - lo + 1) // buckets))
    total = sum(dist.values())
    rows = []
    start = lo
    while start <= hi:
        end = min(hi, start + width - 1)
        p = sum(dist.get(s, 0) for s in range(start, end + 1)) / total
        obs = sum(observed.get(s, 0) for s in range(start, end + 1))
        rows.append({"range": f"{start}–{end}" if end > start else str(start), "p": pct(p), "expected": num(p * total_draws),
                     "observed": obs, "obs_pct": pct(obs / total_draws) if total_draws else "—"})
        start = end + 1
    return rows


def hypergeom(n_pool: int, good: int, drawn: int, x: int) -> float:
    if x > good or drawn - x > n_pool - good or x < 0:
        return 0.0
    return comb(good, x) * comb(n_pool - good, drawn - x) / comb(n_pool, drawn)


def pool_analysis(game: dict, cls: str) -> dict:
    """Stats for k-of-N style games (lotto and keno draws)."""
    draws = game["drawings"]
    lo, hi = pool_range(game, cls)
    n_pool = hi - lo + 1
    drawn = drawn_count(game)
    total = len(draws)
    freq, last, seen = Counter(), {}, {}
    for i, d in enumerate(draws):
        for n in d["mainNumbers"]:
            freq[n] += 1
            last.setdefault(n, i)
            seen.setdefault(n, []).append(i)
    expected = total * drawn / n_pool

    def gaps(n):
        idx = seen.get(n, [])
        g = [b - a for a, b in zip(idx, idx[1:])]
        return (num(mean(g), 1) if g else "—"), (max(g) if g else "—")
    f10 = Counter(n for d in draws[:10] for n in d["mainNumbers"])
    f25 = Counter(n for d in draws[:25] for n in d["mainNumbers"])
    table = []
    for n in range(lo, hi + 1):
        c = freq.get(n, 0)
        ago = last.get(n)
        avg_gap, max_gap = gaps(n)
        table.append({"avg_gap": avg_gap, "max_gap": max_gap, "n": n, "count": c, "c10": f10.get(n, 0), "c25": f25.get(n, 0), "share": pct(c / total) if total else "—", "expected": num(expected),
                      "diff": ("+" if c - expected >= 0 else "−") + num(abs(c - expected)),
                      "last": date_text(draws[ago]["drawDate"]) if ago is not None else f"Not in last {total}",
                      "ago": ago if ago is not None else None})
    facts = [lotto_draw_facts(d["mainNumbers"], lo, hi) for d in draws if len(d["mainNumbers"]) == drawn]
    odd_in_pool = sum(1 for n in range(lo, hi + 1) if n % 2)
    mid = (lo + hi) // 2
    low_in_pool = sum(1 for n in range(lo, hi + 1) if n <= mid)
    oe_obs = Counter(f["odd"] for f in facts)
    lh_obs = Counter(f["low"] for f in facts)
    odd_even = [{"label": f"{x} odd / {drawn - x} even", "p": pct(hypergeom(n_pool, odd_in_pool, drawn, x)),
                 "expected": num(hypergeom(n_pool, odd_in_pool, drawn, x) * len(facts)), "observed": oe_obs.get(x, 0)}
                for x in range(drawn, -1, -1) if hypergeom(n_pool, odd_in_pool, drawn, x) > 0.0005]
    low_high = [{"label": f"{x} low / {drawn - x} high", "p": pct(hypergeom(n_pool, low_in_pool, drawn, x)),
                 "expected": num(hypergeom(n_pool, low_in_pool, drawn, x) * len(facts)), "observed": lh_obs.get(x, 0)}
                for x in range(drawn, -1, -1) if hypergeom(n_pool, low_in_pool, drawn, x) > 0.0005]
    sums = Counter(f["sum"] for f in facts)
    sum_rows = bucketize(sum_distribution(lo, hi, drawn), sums, len(facts)) if drawn <= 6 else []
    sum_mean_theory = drawn * (lo + hi) / 2
    pairs = Counter()
    if drawn <= 10:
        for d in draws:
            for a, b in combinations(sorted(d["mainNumbers"]), 2):
                pairs[(a, b)] += 1
    top_pairs = [{"pair": f"{a} & {b}", "count": c} for (a, b), c in pairs.most_common(10) if c > 1]
    pair_expect = total * (drawn * (drawn - 1)) / (n_pool * (n_pool - 1))
    repeats = [len(set(a["mainNumbers"]) & set(b["mainNumbers"])) for a, b in zip(draws, draws[1:])]
    repeat_dist = Counter(repeats)
    decades = []
    step = 10
    start = lo
    while start <= hi:
        end = min(hi, start + step - 1 if start > 0 else step - 1)
        size = end - start + 1
        obs = sum(freq.get(n, 0) for n in range(start, end + 1))
        decades.append({"range": f"{start}–{end}", "size": size, "observed": obs, "expected": num(total * drawn * size / n_pool),
                        "share": pct(obs / (total * drawn)) if total else "—"})
        start = end + 1
    special = None
    sp = special_pool(game) if cls == "lotto" else None
    if sp:
        s_lo, s_hi = sp
        s_n = s_hi - s_lo + 1
        sf, sl = Counter(), {}
        for i, d in enumerate(draws):
            for n in d["specialNumbers"]:
                sf[n] += 1
                sl.setdefault(n, i)
        special = {"name": game["pick"].get("specialName") or "Bonus ball", "lo": s_lo, "hi": s_hi, "expected": num(total / s_n),
                   "rows": [{"n": n, "count": sf.get(n, 0), "share": pct(sf.get(n, 0) / total) if total else "—",
                             "last": date_text(draws[sl[n]]["drawDate"]) if n in sl else f"Not in last {total}",
                             "ago": sl.get(n)} for n in range(s_lo, s_hi + 1)]}
        special["never"] = [r["n"] for r in special["rows"] if r["count"] == 0]
        special["top"] = sorted(special["rows"], key=lambda r: (-r["count"], r["n"]))[:3]
    hot = sorted(table, key=lambda r: (-r["count"], r["n"]))
    never = [r["n"] for r in table if r["count"] == 0]
    avg_sum = mean(f["sum"] for f in facts) if facts else 0
    return {"cls": cls, "lo": lo, "hi": hi, "n_pool": n_pool, "drawn": drawn, "total": total, "table": table,
            "expected": expected, "expected_text": num(expected), "hot": hot[:5], "cold": hot[::-1][:5], "never": never,
            "odd_even": odd_even, "low_high": low_high, "mid": mid, "sum_rows": sum_rows, "avg_sum": num(avg_sum),
            "sum_mean_theory": num(sum_mean_theory), "min_sum": min((f["sum"] for f in facts), default=0),
            "max_sum": max((f["sum"] for f in facts), default=0), "top_pairs": top_pairs, "pair_expect": num(pair_expect, 2),
            "repeat_dist": sorted(repeat_dist.items()), "repeat_avg": num(mean(repeats), 2) if repeats else "0",
            "repeat_theory": num(drawn * drawn / n_pool, 2), "decades": decades, "special": special,
            "with_consec": sum(1 for f in facts if f["consec"]), "facts_count": len(facts),
            "odd_in_pool": odd_in_pool, "low_in_pool": low_in_pool,
            "first": draws[-1]["drawDate"], "last": draws[0]["drawDate"]}


def digit_analysis(game: dict) -> dict:
    draws = [d for d in game["drawings"] if len(d["mainNumbers"]) == game["pick"]["mainCount"]]
    n = game["pick"]["mainCount"]
    total = len(draws)
    pos = [Counter(d["mainNumbers"][i] for d in draws) for i in range(n)]
    pos_table = [{"digit": dg, "cells": [pos[i].get(dg, 0) for i in range(n)], "total": sum(pos[i].get(dg, 0) for i in range(n))}
                 for dg in range(10)]
    patterns = digit_patterns(n)
    obs_pat = Counter(tuple(sorted(Counter(d["mainNumbers"]).values(), reverse=True)) for d in draws)
    pattern_rows = [{"name": pt["name"], "ways": pt["ways"], "p": pct(pt["p"]), "expected": num(pt["p"] * total),
                     "observed": obs_pat.get(pt["sig"], 0)} for pt in patterns]
    sums = Counter(sum(d["mainNumbers"]) for d in draws)
    sum_rows = bucketize(digit_sum_distribution(n), sums, total, buckets=min(10, 9 * n + 1))
    straights = Counter("".join(map(str, d["mainNumbers"])) for d in draws)
    repeat_straights = [(s, c) for s, c in straights.most_common(5) if c > 1]
    boxes = Counter("".join(map(str, sorted(d["mainNumbers"]))) for d in draws)
    repeat_boxes = [(s, c) for s, c in boxes.most_common(5) if c > 1]
    digit_total = Counter(dg for d in draws for dg in d["mainNumbers"])
    hot = sorted(range(10), key=lambda dg: (-digit_total.get(dg, 0), dg))
    last_seen = {}
    for i, d in enumerate(draws):
        for dg in d["mainNumbers"]:
            last_seen.setdefault(dg, i)
    d10 = Counter(dg for d in draws[:10] for dg in d["mainNumbers"])
    d25 = Counter(dg for d in draws[:25] for dg in d["mainNumbers"])
    pos_last = [{dg: next((i for i, d in enumerate(draws) if d["mainNumbers"][p] == dg), None) for dg in range(10)} for p in range(n)]
    digit_rows = [{"digit": dg, "c10": d10.get(dg, 0), "c25": d25.get(dg, 0),
                   "since": [pos_last[p][dg] if pos_last[p][dg] is not None else "—" for p in range(n)], "count": digit_total.get(dg, 0), "share": pct(digit_total.get(dg, 0) / (total * n)) if total else "—",
                   "expected": num(total * n / 10), "ago": last_seen.get(dg)} for dg in range(10)]
    return {"cls": "digits", "n": n, "total": total, "pos_table": pos_table, "pattern_rows": pattern_rows, "sum_rows": sum_rows,
            "avg_sum": num(mean(sums.elements())) if total else "0", "sum_theory": num(4.5 * n), "repeat_straights": repeat_straights,
            "repeat_boxes": repeat_boxes, "hot": hot[:3], "cold": hot[::-1][:3], "digit_rows": digit_rows,
            "expected_digit": num(total * n / 10), "expected_pos": num(total / 10),
            "first": draws[-1]["drawDate"] if draws else None, "last": draws[0]["drawDate"] if draws else None,
            "positions": ["1st", "2nd", "3rd", "4th", "5th"][:n]}


def pop_analysis(game: dict) -> dict:
    draws = game["drawings"]
    lo, hi = pool_range(game, "pop")
    total = len(draws)
    freq, last = Counter(), {}
    for i, d in enumerate(draws):
        for n in d["mainNumbers"][:1]:
            freq[n] += 1
            last.setdefault(n, i)
    n_pool = hi - lo + 1
    f10 = Counter(d["mainNumbers"][0] for d in draws[:10] if d["mainNumbers"])
    f25 = Counter(d["mainNumbers"][0] for d in draws[:25] if d["mainNumbers"])
    table = [{"n": n, "count": freq.get(n, 0), "c10": f10.get(n, 0), "c25": f25.get(n, 0), "share": pct(freq.get(n, 0) / total) if total else "—", "expected": num(total / n_pool),
              "last": date_text(draws[last[n]]["drawDate"]) if n in last else f"Not in last {total}", "ago": last.get(n)}
             for n in range(lo, hi + 1)]
    odd = sum(1 for d in draws if d["mainNumbers"] and d["mainNumbers"][0] % 2)
    repeats = sum(1 for a, b in zip(draws, draws[1:]) if a["mainNumbers"][:1] == b["mainNumbers"][:1])
    hot = sorted(table, key=lambda r: (-r["count"], r["n"]))
    return {"cls": "pop", "lo": lo, "hi": hi, "n_pool": n_pool, "total": total, "table": table, "hot": hot[:3], "cold": hot[::-1][:3],
            "odd": odd, "even": total - odd, "repeats": repeats, "repeat_theory": num((total - 1) / n_pool),
            "odd_in_pool": sum(1 for n in range(lo, hi + 1) if n % 2),
            "first": draws[-1]["drawDate"], "last": draws[0]["drawDate"]}


def analysis_for(game: dict, cls: str | None) -> dict | None:
    if len(game["drawings"]) < 2:
        return None
    if cls in ("lotto", "keno"):
        return pool_analysis(game, cls)
    if cls == "digits":
        return digit_analysis(game)
    if cls == "pop":
        return pop_analysis(game)
    return None


def draw_row_facts(game: dict, cls: str | None, d: dict, prev: dict | None = None) -> dict:
    """Extra columns for history tables."""
    nums = d["mainNumbers"]
    if cls in ("lotto", "keno") and nums:
        lo, hi = pool_range(game, cls)
        f = lotto_draw_facts(nums, lo, hi)
        rep = sorted(set(nums) & set(prev["mainNumbers"])) if prev else []
        return {"a": str(f["sum"]), "b": f"{f['odd']}-{f['even']}", "c": f"{f['low']}-{f['high']}",
                "d": ", ".join(map(str, rep)) if rep else ("—" if prev else ""), "e": str(f["spread"])}
    if cls == "digits" and nums:
        sig = tuple(sorted(Counter(nums).values(), reverse=True))
        ways = factorial(len(nums)) // _prod_fact(sig)
        return {"a": str(sum(nums)), "b": f"{ways}-way" if ways > 1 else "single", "c": "".join(map(str, sorted(nums))),
                "d": "".join(map(str, nums[:2])), "e": "".join(map(str, nums[-2:]))}
    if cls == "pop" and nums:
        n = nums[0]
        return {"a": "odd" if n % 2 else "even", "b": "low" if n <= (pool_range(game, cls)[0] + pool_range(game, cls)[1]) // 2 else "high", "c": ""}
    return {"a": "", "b": "", "c": ""}


def history_columns(cls: str | None) -> list[str]:
    if cls in ("lotto", "keno"):
        return ["Sum", "Odd-Even", "Low-High", "Repeated", "Spread"]
    if cls == "digits":
        return ["Sum", "Box type", "Box order", "Front pair", "Back pair"]
    if cls == "pop":
        return ["Odd/Even", "Low/High"]
    return []


def monthly_summary(game: dict, cls: str | None) -> list[dict]:
    months: dict[str, list] = {}
    for d in game["drawings"]:
        months.setdefault(d["drawDate"].strftime("%B %Y"), []).append(d)
    rows = []
    for label, ds in months.items():
        freq = Counter(n for d in ds for n in (d["mainNumbers"] if cls != "pop" else d["mainNumbers"][:1]))
        top = freq.most_common()
        best = top[0][1] if top else 0
        leaders = [str(n) for n, c in top if c == best][:4]
        sums = [sum(d["mainNumbers"]) for d in ds if d["mainNumbers"]]
        jackpots = [d.get("jackpot") for d in ds if d.get("jackpot")]
        rows.append({"month": label, "draws": len(ds), "leaders": ", ".join(leaders) + (f" ({best}×)" if best else ""),
                     "avg_sum": num(mean(sums)) if sums and cls in ("lotto", "keno", "digits") else "—",
                     "jackpot": format_money(max(jackpots)) if jackpots else None})
    return rows


def jackpot_story(game: dict) -> dict | None:
    pts = [(d["drawDate"], d.get("jackpot")) for d in reversed(game["drawings"]) if d.get("jackpot")]
    if len(pts) < 3:
        return None
    resets = [(a, b) for a, b in zip(pts, pts[1:]) if b[1] < a[1] * Decimal("0.8")]
    hi = max(pts, key=lambda x: x[1])
    lo = min(pts, key=lambda x: x[1])
    return {"high": format_money(hi[1]), "high_date": date_text(hi[0]), "low": format_money(lo[1]), "low_date": date_text(lo[0]),
            "resets": [{"date": date_text(b[0]), "before": format_money(a[1]), "after": format_money(b[1])} for a, b in resets],
            "count": len(pts)}


def returns_table(odds: dict | None, price: float | None) -> dict | None:
    """Average amount each fixed-prize tier pays back per play: chance x base prize."""
    if not odds or not price or odds["kind"] not in ("lotto", "keno", "digits"):
        return None
    rows = []
    for r in odds["rows"]:
        if r.get("value"):
            per_play = r["p"] * r["value"]
            rows.append({"label": r["label"], "odds": r["odds"], "prize": money2(round(r["value"], 2)) + (" (recent average)" if r.get("avg_actual") else ""), "per_play": f"${per_play:,.3f}",
                         "per_dollar": f"{per_play / price * 100:.1f}¢"})
    if not rows:
        return None
    total = sum(r["p"] * r["value"] for r in odds["rows"] if r.get("value") and odds["kind"] != "digits")
    return {"rows": rows, "total": f"${total:,.2f}" if odds["kind"] != "digits" else None,
            "total_pct": f"{total / price * 100:.0f}%" if odds["kind"] != "digits" else None, "price": money2(price),
            "excluded": [r["label"] for r in odds["rows"] if r.get("prize") and not r.get("value")]}


def weekday_breakdown(game: dict, cls: str | None) -> list[dict]:
    by: dict[int, list] = {}
    for d in game["drawings"]:
        by.setdefault(d["drawDate"].weekday(), []).append(d)
    rows = []
    for w in sorted(by):
        ds = by[w]
        freq = Counter(n for d in ds for n in d["mainNumbers"])
        top = freq.most_common()
        best = top[0][1] if top else 0
        sums = [sum(d["mainNumbers"]) for d in ds if d["mainNumbers"]]
        rows.append({"day": WEEKDAYS[w], "draws": len(ds), "leaders": ", ".join(str(n) for n, c in top if c == best)[:40] + (f" ({best}×)" if best else ""),
                     "avg_sum": num(mean(sums)) if sums and cls in ("lotto", "keno", "digits") else "—",
                     "last": date_text(ds[0]["drawDate"])})
    return rows


def digit_pairs(game: dict) -> dict | None:
    n = (game["pick"] or {}).get("mainCount") or 0
    draws = [d for d in game["drawings"] if len(d["mainNumbers"]) == n]
    if n < 3 or not draws:
        return None
    front = Counter("".join(map(str, d["mainNumbers"][:2])) for d in draws)
    back = Counter("".join(map(str, d["mainNumbers"][-2:])) for d in draws)
    boxes = Counter("".join(map(str, sorted(d["mainNumbers"]))) for d in draws)
    grid = lambda c: [{"first": a, "cells": [c.get(f"{a}{b}", 0) for b in range(10)]} for a in range(10)]
    return {"front_grid": grid(front), "back_grid": grid(back), "front": front.most_common(8), "back": back.most_common(8), "boxes": boxes.most_common(10),
            "pair_expected": num(len(draws) / 100, 2), "distinct_boxes": len(boxes), "total": len(draws)}


def multiplier_table(game: dict) -> dict | None:
    tiers = [t for t in game["payout"] if t.get("multiplierPrizes")]
    if not tiers:
        return None
    keys = sorted({k for t in tiers for k in t["multiplierPrizes"]}, key=lambda k: float(k))
    return {"name": (game["power_play"] or {}).get("name") or game.get("multiplier_label") or "Multiplier", "cols": keys,
            "rows": [{"label": t.get("label") or t.get("tierKey"), "base": format_money(Decimal(str(t["basePrize"]))) if t.get("basePrize") is not None else "—",
                      "cells": [format_money(Decimal(str(t["multiplierPrizes"][k]))) if t["multiplierPrizes"].get(k) is not None else "—" for k in keys]}
                     for t in tiers]}


# MARK: - Schedule

def schedule(game: dict, site, states_tz: dict) -> dict:
    up = game["upcoming"]
    tz = ZoneInfo(game["tz"])
    rows = []
    for d in up[:14]:
        local = d.astimezone(tz)
        rows.append({"date": local.strftime("%a, %b %-d, %Y"),
                     "zones": [d.astimezone(ZoneInfo(z)).strftime("%-I:%M %p") + ("" if d.astimezone(ZoneInfo(z)).date() == local.date()
                                                                                    else d.astimezone(ZoneInfo(z)).strftime(" (%a)"))
                               for _, z in MAIN_ZONES]})
    per_week = draws_per_week(game)
    weekdays = {d["drawDate"].weekday() for d in game["drawings"][:40]}
    latest = game["latest"]["drawDate"].astimezone(tz)
    start = (up[0].astimezone(tz) if up else latest).date()
    month = []
    day = start
    for _ in range(28):
        if day.weekday() in weekdays:
            t = datetime(day.year, day.month, day.day, latest.hour, latest.minute, tzinfo=tz)
            month.append({"date": t.strftime("%a, %b %-d, %Y"), "zones": [t.astimezone(ZoneInfo(z)).strftime("%-I:%M %p") for _, z in MAIN_ZONES]})
        day += timedelta(days=1)
    rows = month or rows
    state_rows = []
    ref = up[0] if up else game["latest"]["drawDate"]
    for st in game["states"]:
        stz = states_tz.get(st["code"])
        if not stz:
            continue
        t = ref.astimezone(ZoneInfo(stz))
        state_rows.append({"state": st, "time": t.strftime("%-I:%M %p"), "zone": ZONE_ABBR.get(stz, stz.split("/")[-1].replace("_", " "))})
    recent = [{"date": d["drawDate"].strftime("%A, %b %-d, %Y"), "time": d["drawDate"].strftime("%-I:%M %p"), "d": d}
              for d in game["drawings"][:10]]
    gaps = [(a["drawDate"] - b["drawDate"]).total_seconds() / 86400 for a, b in zip(game["drawings"], game["drawings"][1:])]
    weekday_counts = Counter(d["drawDate"].weekday() for d in game["drawings"])
    by_day = [{"day": WEEKDAYS[w], "count": weekday_counts[w]} for w in range(7) if weekday_counts.get(w)]
    same_state = []
    if game["home_state"] and not game["is_multistate"]:
        for g in site.state_games(game["home_state"]):
            if g["id"] != game["id"]:
                same_state.append(g)
    elif game["is_multistate"]:
        same_state = [g for g in site.multistate_games() if g["id"] != game["id"]]
    same_state.sort(key=lambda g: (g["latest"]["drawDate"].astimezone(ZoneInfo("America/New_York")).time(), g["name"]))
    return {"rows": rows, "zones": [z for z, _ in MAIN_ZONES], "per_week": per_week, "per_year": round(per_week * 52.18),
            "state_rows": state_rows, "recent": recent, "avg_gap": num(mean(gaps), 1) if gaps else None,
            "by_day": by_day, "others": same_state[:14]}


# MARK: - Related links

def related(game: dict, site, cls: str | None) -> dict:
    state_games = []
    if game["home_state"] and not game["is_multistate"]:
        state_games = [g for g in site.state_games(game["home_state"]) if g["id"] != game["id"]][:12]
    similar = []
    if cls:
        p = game["pick"]
        for g in site.games.values():
            if g["id"] == game["id"] or g.get("cls") != cls or (g["home_state"] and game["home_state"] and g["home_state"]["code"] == game["home_state"]["code"]):
                continue
            gp = g["pick"] or {}
            if gp.get("mainCount") == p.get("mainCount") and bool(gp.get("specialCount")) == bool(p.get("specialCount")) \
                    and (cls != "lotto" or gp.get("mainRangeUpper") == p.get("mainRangeUpper") or len(similar) < 3):
                similar.append(g)
        similar.sort(key=lambda g: (g["pick"].get("mainRangeUpper") != p.get("mainRangeUpper"), g["display_name"]))
    multistate = [g for g in site.multistate_games() if g["id"] != game["id"]][:4]
    tools = [("/check-numbers/", "Lottery number checker"), ("/quick-picks/", "Quick pick generator"), ("/draw-times/", "All drawing times"),
             ("/jackpots/", "Current jackpots")]
    if cls == "digits" and 2 <= game["pick"]["mainCount"] <= 5:
        tools.insert(0, ("/pick-3-pick-4-wheels/", "Pick 3 & Pick 4 wheels"))
    elif cls == "lotto" and 4 <= game["pick"]["mainCount"] <= 7:
        tools.insert(0, ("/lottery-wheels/", "Lottery wheel generator"))
        tools.insert(1, ("/budget-wheel-finder/", "Budget Wheel Finder"))
    elif cls == "keno":
        tools.insert(0, ("/keno-wheels/", "Keno wheels"))
    return {"state_games": state_games, "similar": similar[:8], "multistate": multistate, "tools": tools}


# MARK: - Entry point

def enrich(site) -> None:
    states_tz = {s["code"]: s.get("tz") for s in site.states}
    for g in site.games.values():
        g["cls"] = classify(g)
    for g in site.games.values():
        cls = g["cls"]
        x: dict = {"cls": cls}
        x["odds"] = odds_for(g, cls)
        x["an"] = analysis_for(g, cls)
        x["price"] = price_of(g)
        x["sched"] = schedule(g, site, states_tz)
        x["per_year"] = x["sched"]["per_year"]
        x["persp"] = perspective(x["odds"], x["per_year"], x["price"]) if x["odds"] else []
        x["hist_cols"] = history_columns(cls)
        ds = g["drawings"]
        x["rows"] = [draw_row_facts(g, cls, d, ds[i + 1] if i + 1 < len(ds) else None) for i, d in enumerate(ds)]
        x["months"] = monthly_summary(g, cls)
        x["jackpot"] = jackpot_story(g)
        x["rel"] = related(g, site, cls)
        x["prizes"] = prize_history(g)
        x["state_prizes"] = state_prize_tables(g, site)
        x["last_night"] = last_night(g, site.now)
        x["draw_prizes"] = [({"rows": draw_prize_rows(g, k), "winners": draw_winners_total(g, k)}
                             if (g.get("draw_prizes") or {}).get(k) else None)
                            for k in (d["drawDate"].strftime("%Y-%m-%d") for d in ds)]
        if x["prizes"] and x["odds"] and x["odds"]["kind"] in ("lotto", "keno"):
            avg = {r["key"]: r["value"] for r in x["prizes"]["rows"]}
            for r in x["odds"]["rows"]:
                key = f"{r['m']}+{r['s']}" if x["odds"].get("s_pool") else str(r["m"])
                if not r.get("value") and avg.get(key):
                    r["value"], r["avg_actual"] = avg[key], True
        x["returns"] = returns_table(x["odds"], x["price"])
        x["mult"] = multiplier_table(g)
        x["weekdays"] = weekday_breakdown(g, cls)
        x["dpairs"] = digit_pairs(g) if cls == "digits" else None
        if g["home_state"] and not g["is_multistate"]:
            peers = site.state_games(g["home_state"])
        else:
            peers = [h for h in site.multistate_games()]
        x["peers"] = peers
        x["years"] = archive_years(g)
        if x["odds"] and x["price"]:
            x["cover_cost"] = money2(x["odds"]["combos"] * x["price"])
        latest = g["latest"]
        if cls in ("lotto", "keno") and latest["mainNumbers"]:
            lo, hi = pool_range(g, cls)
            x["latest_facts"] = lotto_draw_facts(latest["mainNumbers"], lo, hi)
            if len(g["drawings"]) > 1:
                x["latest_repeats"] = sorted(set(latest["mainNumbers"]) & set(g["drawings"][1]["mainNumbers"]))
        elif cls == "digits" and latest["mainNumbers"]:
            x["latest_facts"] = draw_row_facts(g, cls, latest)
        g["x"] = x
    enrich_extra(site)


# MARK: - Multi-session Cash Pop hubs

def cashpop_hubs(site) -> list[dict]:
    """One page per state whose Cash Pop runs several daily sessions (each its own game in the data). The session
    pages stay up but point their canonical URL here, so the state's Cash Pop is one page with all the draws."""
    groups: dict[str, list] = {}
    for g in site.games.values():
        if g.get("cls") == "pop" and g["home_state"] and not g["is_multistate"]:
            groups.setdefault(g["home_state"]["code"], []).append(g)
    taken = {g["path"] for g in site.games.values()}
    hubs = []
    for code, sessions in groups.items():
        if len(sessions) < 2:
            continue
        state = sessions[0]["home_state"]
        path = f"/{state['slug']}/cash-pop/"
        if path in taken:
            continue
        sessions.sort(key=lambda g: (g["latest"]["drawDate"].astimezone(ZoneInfo(g["tz"])).time(), g["name"]))
        merged = sorted((dict(d, session=g) for g in sessions for d in g["drawings"]), key=lambda d: d["drawDate"], reverse=True)
        pseudo = {"drawings": merged, "pick": sessions[0]["pick"], "shape": "numeric"}
        an = pop_analysis(pseudo)
        odds = pop_odds(pseudo)
        per_session = {g["id"]: Counter(d["mainNumbers"][0] for d in g["drawings"] if d["mainNumbers"]) for g in sessions}
        for row in an["table"]:
            row["by_session"] = [per_session[g["id"]].get(row["n"], 0) for g in sessions]
        days = Counter(d["drawDate"].astimezone(ZoneInfo(sessions[0]["tz"])).date() for d in merged)
        hub = {"path": path, "state": state, "name": f"{state['name']} Cash Pop", "sessions": sessions, "draws": merged,
               "an": an, "odds": odds, "first": merged[-1]["drawDate"], "last": merged[0]["drawDate"],
               "per_day": num(mean(days.values()), 1) if days else "0", "price": price_of(sessions[0]),
               "payout_rows": next((g["payout_rows"] for g in sessions if g["payout_rows"]), []),
               "tz_abbr": sessions[0]["tz_abbr"]}
        for g in sessions:
            g["hub"] = hub
        hubs.append(hub)
    return hubs


def hub_faq(hub: dict) -> list[tuple[str, str]]:
    name, an, s = hub["name"], hub["an"], hub["sessions"]
    latest = hub["draws"][0]
    out = [(f"How many {name} drawings are there each day?",
            f"{len(s)} sessions: " + "; ".join(f"{g['name']} at {g['draw_time_local']} {g['tz_abbr']}" for g in s) + "."),
           (f"What was the latest {name} number?",
            f"{latest['mainNumbers'][0]} in the {latest['session']['name']} drawing on {latest['drawDate'].strftime('%A, %B %-d, %Y at %-I:%M %p')}."),
           (f"How do you play {name}?",
            f"Pick a number from {an['lo']} to {an['hi']} for the session(s) you want. One number is drawn per session; you win if it is yours."),
           (f"What are the odds of winning {name}?", f"1 in {an['n_pool']} for each number you play in a session."),
           (f"Which {name} numbers come up most?",
            ", ".join(f"{r['n']} ({r['count']} times)" for r in an["hot"]) + f" across all {an['total']} drawings on file."),
           (f"Which {name} numbers come up least?", ", ".join(f"{r['n']} ({r['count']} times)" for r in an["cold"]) + "."),
           (f"How often should each {name} number come up?",
            f"About {num(an['total'] / an['n_pool'])} times in {an['total']} drawings, since each draw picks 1 of {an['n_pool']}.")]
    if hub["price"]:
        out.append((f"How much does {name} cost?", f"{money2(hub['price'])} per number, per session."))
    out.append((f"Is every {name} session drawn separately?",
                "Yes. Each session has its own drawing and its own winning number; a ticket only counts for the sessions it was bought for."))
    return out


# MARK: - Year archive pages

from datetime import date as _date  # noqa: E402

# Matrix changes the range check can't catch on its own (the old draws fit the new field).
RULES_SINCE = {"powerball": _date(2015, 10, 7), "mega-millions": _date(2025, 4, 8)}
FIRST_YEAR = 2016
MIN_YEAR_DRAWS = 50


def _valid(game: dict, d: dict, drawn: int) -> bool:
    p = game["pick"] or {}
    nums = d["mainNumbers"]
    if len(nums) != drawn or any(n < p["mainRangeLower"] or n > p["mainRangeUpper"] for n in nums):
        return False
    if p.get("specialCount") and p.get("specialRangeLower") is not None:
        sp = d["specialNumbers"]
        if len(sp) != p["specialCount"] or any(n < p["specialRangeLower"] or n > p["specialRangeUpper"] for n in sp):
            return False
    return True


def archive_draws(game: dict, rules_since: bool = True, with_latest: bool = True) -> list[dict]:
    """Every archived draw of the game played under today's rules (newest first), merged with latest.json's draws:
    duplicates removed, and nothing from before the last draw that breaks today's number ranges or RULES_SINCE."""
    import json as _json
    from .interpreter import make_drawings
    folder = game.get("archive_dir")
    if not game["pick"] or game["pick"].get("mainCount") is None:
        return []
    entries = []
    if folder and folder.exists():
        for f in sorted(folder.glob("*.json"), reverse=True):
            try:
                entries += _json.loads(f.read_text())
            except ValueError:
                continue
    draws = make_drawings(entries, game["live_rule"])
    if with_latest:
        # latest.json and the archive give the same draw different clock times (schedule time vs the scraper's
        # anchor hour), so match them by day and numbers; latest.json's copy wins.
        recent = {(d["drawDate"].date(), tuple(d["mainNumbers"])) for d in game["drawings"]}
        draws = list(game["drawings"]) + [d for d in draws if (d["drawDate"].date(), tuple(d["mainNumbers"])) not in recent]
    drawn = drawn_count(game)
    seen, clean = set(), []
    for d in (sorted(draws, key=lambda d: d["drawDate"], reverse=True) if with_latest else draws):
        key = (d["drawDate"].isoformat(), tuple(d["mainNumbers"]))
        if key not in seen:
            seen.add(key)
            clean.append(d)
    invalid = [d["drawDate"].date() for d in clean if not _valid(game, d, drawn)]
    since = max([RULES_SINCE.get(game["id"], _date(1900, 1, 1)) if rules_since else _date(1900, 1, 1)] +
                [x + timedelta(days=1) for x in invalid])
    return [d for d in clean if d["drawDate"].date() >= since and _valid(game, d, drawn)]


def archive_years(game: dict) -> list[dict]:
    """Past draws by year from the game's archive, limited to draws played under today's rules. Only games whose
    archive reaches well past the current history page get year pages (otherwise a year page would repeat it)."""
    if game.get("cls") is None or not game.get("archive_dir") or not game["archive_dir"].exists():
        return []
    clean = archive_draws(game, with_latest=False)
    if len(clean) < len(game["drawings"]) + 50:
        return []
    years: dict[int, list] = {}
    for d in clean:
        years.setdefault(d["drawDate"].year, []).append(d)
    return [{"year": y, "drawings": ds} for y, ds in sorted(years.items(), reverse=True)
            if y >= FIRST_YEAR and len(ds) >= MIN_YEAR_DRAWS]


def year_page(game: dict, entry: dict) -> dict:
    """Everything a /<game>/<year>/ page shows, computed only from that year's draws."""
    cls = game["cls"]
    ds = entry["drawings"]
    view = dict(game, drawings=ds)
    an = analysis_for(view, cls)
    rows = [draw_row_facts(view, cls, d, ds[i + 1] if i + 1 < len(ds) else None) for i, d in enumerate(ds)]
    return {"year": entry["year"], "drawings": ds, "an": an, "rows": rows, "months": monthly_summary(view, cls),
            "weekdays": weekday_breakdown(view, cls), "dpairs": digit_pairs(view) if cls == "digits" else None,
            "first": ds[-1]["drawDate"], "last": ds[0]["drawDate"],
            "prizes": [({"rows": draw_prize_rows(game, k), "winners": draw_winners_total(game, k)}
                        if (game.get("draw_prizes") or {}).get(k) else None)
                       for k in (d["drawDate"].strftime("%Y-%m-%d") for d in ds)]}


def year_faq(game: dict, yp: dict) -> list[tuple[str, str]]:
    from .faq import numbers_text
    name, y, ds, an = game["display_name"], yp["year"], yp["drawings"], yp["an"]
    out = [(f"How many {name} drawings were there in {y}?",
            f"{len(ds)} drawings on file, from {ds[-1]['drawDate'].strftime('%B %-d')} to {ds[0]['drawDate'].strftime('%B %-d, %Y')}."),
           (f"What were the first {name} numbers of {y}?", f"{ds[-1]['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(game, ds[-1])}."),
           (f"What were the last {name} numbers of {y}?", f"{ds[0]['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(game, ds[0])}.")]
    if an and an["cls"] in ("lotto", "keno"):
        out.append((f"Which {name} numbers were drawn most in {y}?", ", ".join(f"{r['n']} ({r['count']} times)" for r in an["hot"]) + "."))
        out.append((f"Which {name} numbers were drawn least in {y}?", ", ".join(f"{r['n']} ({r['count']} times)" for r in an["cold"]) + "."))
        out.append((f"What was the average sum of the {name} numbers in {y}?",
                    f"{an['avg_sum']} (lowest {an['min_sum']}, highest {an['max_sum']}); the average over all combinations is {an['sum_mean_theory']}."))
        if an["special"]:
            sp = an["special"]
            out.append((f"Which {sp['name']} ball numbers came up most in {y}?", ", ".join(f"{r['n']} ({r['count']} times)" for r in sp["top"]) + "."))
        if an["never"]:
            out.append((f"Were any {name} numbers not drawn at all in {y}?", f"Yes: {', '.join(map(str, an['never']))}."))
        else:
            out.append((f"Were any {name} numbers not drawn at all in {y}?", f"No. Every number from {an['lo']} to {an['hi']} came up at least once."))
    elif an and an["cls"] == "digits":
        top = sorted(an["digit_rows"], key=lambda r: -r["count"])
        out.append((f"Which digits came up most in {name} in {y}?", ", ".join(f"{r['digit']} ({r['count']} times)" for r in top[:3]) + "."))
        out.append((f"Which digits came up least in {name} in {y}?", ", ".join(f"{r['digit']} ({r['count']} times)" for r in top[::-1][:3]) + "."))
        if an["repeat_straights"]:
            out.append((f"Which {name} results repeated in {y}?", "; ".join(f"{s} ({c} times)" for s, c in an["repeat_straights"]) + "."))
        common = max(an["pattern_rows"], key=lambda r: r["observed"])
        out.append((f"What type of {name} result was most common in {y}?", f"{common['name']}: {common['observed']} of {an['total']} draws."))
    best = max(yp["months"], key=lambda m: m["draws"]) if yp["months"] else None
    if best:
        out.append((f"Which month of {y} had the most {name} drawings?", f"{best['month']}, with {best['draws']}."))
    out.append((f"Where do these {name} {y} results come from?",
                "From official results: the lottery's own published numbers, collected after each drawing, and for past years the "
                "lottery's official historical data downloads."))
    return out


# MARK: - Extra per-game data blocks (replace the repeated sections removed 2026-12-22)

def latest_number_history(game: dict, cls: str | None) -> dict | None:
    """For each number in the latest draw: how often it came up before in the window and when it was last seen."""
    ds = game["drawings"]
    if cls not in ("lotto", "keno", "pop", "digits") or len(ds) < 10 or not ds[0]["mainNumbers"]:
        return None
    latest, older = ds[0], ds[1:]
    rows = []
    if cls == "digits":
        for pos, dg in enumerate(latest["mainNumbers"]):
            prev = next((i for i, d in enumerate(older) if len(d["mainNumbers"]) > pos and d["mainNumbers"][pos] == dg), None)
            count = sum(1 for d in older if len(d["mainNumbers"]) > pos and d["mainNumbers"][pos] == dg)
            rows.append({"n": f"{dg} ({['1st', '2nd', '3rd', '4th', '5th'][pos]} digit)", "count": count, "expected": num(len(older) / 10),
                         "prev": date_text(older[prev]["drawDate"]) if prev is not None else f"Not in the previous {len(older)}",
                         "gap": prev + 1 if prev is not None else None})
        same = [d for d in older if d["mainNumbers"] == latest["mainNumbers"]]
        box = sorted(latest["mainNumbers"])
        same_box = [d for d in older if sorted(d["mainNumbers"]) == box]
    else:
        lo, hi = pool_range(game, cls)
        n_pool, drawn = hi - lo + 1, len(latest["mainNumbers"])
        for n in sorted(latest["mainNumbers"][:20]):
            prev = next((i for i, d in enumerate(older) if n in d["mainNumbers"]), None)
            rows.append({"n": str(n), "count": sum(1 for d in older if n in d["mainNumbers"]), "expected": num(len(older) * drawn / n_pool),
                         "prev": date_text(older[prev]["drawDate"]) if prev is not None else f"Not in the previous {len(older)}",
                         "gap": prev + 1 if prev is not None else None})
        same = [d for d in older if sorted(d["mainNumbers"]) == sorted(latest["mainNumbers"])]
        same_box = []
    return {"date": latest["drawDate"], "rows": rows, "window": len(older),
            "same": [date_text(d["drawDate"]) for d in same][:5], "same_box": [date_text(d["drawDate"]) for d in same_box][:5]}


def companions(game: dict, cls: str | None) -> list[dict]:
    """Numbers most often drawn in the same draw as each number of the latest draw."""
    ds = game["drawings"]
    if cls not in ("lotto", "keno") or len(ds) < 20:
        return []
    out = []
    for n in sorted(ds[0]["mainNumbers"][:10]):
        with_n = [d for d in ds if n in d["mainNumbers"]]
        c = Counter(m for d in with_n for m in d["mainNumbers"] if m != n)
        top = [(m, k) for m, k in c.most_common(4) if k > 1]
        out.append({"n": n, "draws": len(with_n), "top": top})
    return out


def notable_draws(game: dict, cls: str | None) -> list[dict]:
    ds = [d for d in game["drawings"] if d["mainNumbers"]]
    if len(ds) < 10:
        return []
    fmt = lambda d: " ".join(map(str, d["mainNumbers"])) + (f" + {' '.join(map(str, d['specialNumbers']))}" if d["specialNumbers"] else "")
    rows = []
    if cls in ("lotto", "keno"):
        lo, hi = pool_range(game, cls)
        f = [(d, lotto_draw_facts(d["mainNumbers"], lo, hi)) for d in ds]
        pick = lambda key, best: best(f, key=lambda x: x[1][key])
        for label, key, best in (("Highest sum", "sum", max), ("Lowest sum", "sum", min), ("Widest spread", "spread", max),
                                 ("Narrowest spread", "spread", min), ("Most consecutive pairs", "consec", max)):
            d, v = pick(key, best)
            if key == "consec" and v[key] == 0:
                continue
            rows.append({"label": label, "date": date_text(d["drawDate"]), "numbers": fmt(d), "value": str(v[key])})
        for label, cond in (("All odd", lambda v: v["even"] == 0), ("All even", lambda v: v["odd"] == 0),
                            ("All low", lambda v: v["high"] == 0), ("All high", lambda v: v["low"] == 0)):
            hits = [d for d, v in f if cond(v)]
            if hits:
                rows.append({"label": label, "date": date_text(hits[0]["drawDate"]), "numbers": fmt(hits[0]), "value": f"{len(hits)} draw{'s' if len(hits) > 1 else ''}"})
        reps = [(a, len(set(a["mainNumbers"]) & set(b["mainNumbers"]))) for a, b in zip(ds, ds[1:])]
        if reps:
            d, r = max(reps, key=lambda x: x[1])
            if r:
                rows.append({"label": "Most numbers repeated from the draw before", "date": date_text(d["drawDate"]), "numbers": fmt(d), "value": str(r)})
    elif cls == "digits":
        sums = sorted(ds, key=lambda d: sum(d["mainNumbers"]))
        rows.append({"label": "Highest digit sum", "date": date_text(sums[-1]["drawDate"]), "numbers": fmt(sums[-1]), "value": str(sum(sums[-1]["mainNumbers"]))})
        rows.append({"label": "Lowest digit sum", "date": date_text(sums[0]["drawDate"]), "numbers": fmt(sums[0]), "value": str(sum(sums[0]["mainNumbers"]))})
        for label, cond in (("All digits the same", lambda n: len(set(n)) == 1), ("All digits different", lambda n: len(set(n)) == len(n)),
                            ("Digits in rising order", lambda n: all(a < b for a, b in zip(n, n[1:]))),
                            ("Digits in falling order", lambda n: all(a > b for a, b in zip(n, n[1:])))):
            hits = [d for d in ds if cond(d["mainNumbers"])]
            if hits:
                rows.append({"label": label, "date": date_text(hits[0]["drawDate"]), "numbers": fmt(hits[0]),
                             "value": f"{len(hits)} draw{'s' if len(hits) > 1 else ''} (latest shown)"})
        same = [(a, b) for a, b in zip(ds, ds[1:]) if a["mainNumbers"] == b["mainNumbers"]]
        if same:
            rows.append({"label": "Same result twice in a row", "date": date_text(same[0][0]["drawDate"]), "numbers": fmt(same[0][0]), "value": str(len(same))})
    return rows


def addon_stats(game: dict) -> dict | None:
    ds = [d for d in game["drawings"] if d.get("addOnDigit") is not None]
    if len(ds) < 10:
        return None
    c = Counter(d["addOnDigit"] for d in ds)
    c10 = Counter(d["addOnDigit"] for d in ds[:10])
    matched = sum(1 for d in ds if d["addOnDigit"] in d["mainNumbers"])
    n = len(ds[0]["mainNumbers"]) or 3
    p_match = 1 - 0.9 ** n
    field = (game.get("live_rule") or {}).get("addOnDigitField") or ""
    name = {"fireball": "Fireball", "wild_ball": "Wild Ball", "superball": "Superball"}.get(field) or (field.replace("_", " ").title() or "Add-on digit")
    return {"name": name, "total": len(ds), "rows": [{"d": dg, "count": c.get(dg, 0), "c10": c10.get(dg, 0),
            "share": pct(c.get(dg, 0) / len(ds))} for dg in range(10)], "expected": num(len(ds) / 10), "matched": matched,
            "matched_expected": num(len(ds) * p_match), "p_match": pct(p_match), "latest": ds[0]["addOnDigit"]}


def multiplier_stats(game: dict) -> dict | None:
    ds = [d for d in game["drawings"] if d.get("multiplier")]
    if len(ds) < 10:
        return None
    c = Counter(d["multiplier"] for d in ds)
    return {"name": (game["power_play"] or {}).get("name") or game.get("multiplier_label") or "Multiplier", "total": len(ds),
            "rows": [{"x": k, "count": v, "share": pct(v / len(ds))} for k, v in sorted(c.items())],
            "avg": num(mean(d["multiplier"] for d in ds), 2), "latest": ds[0]["multiplier"]}


def winners_summary(game: dict) -> dict | None:
    ds = [d for d in game["drawings"] if d.get("winnersByTier")]
    if len(ds) < 5:
        return None
    labels = {str(t.get("tierKey")): t.get("label") or t.get("tierKey") for t in game["payout"]}
    tot, hit = Counter(), Counter()
    for d in ds:
        for w in d["winnersByTier"]:
            k = str(w.get("tierKey"))
            n = w.get("winnerCount") or 0
            tot[k] += n
            hit[k] += 1 if n else 0
    rows = [{"tier": labels.get(k, k), "winners": tot[k], "draws": hit[k], "avg": num(tot[k] / len(ds), 1)} for k in tot if k in labels]
    if len(rows) < 3:  # only worth a table when the scraped tiers line up with the prize table
        return None
    return {"draws": len(ds), "rows": rows, "first": date_text(ds[-1]["drawDate"]), "last": date_text(ds[0]["drawDate"])}


def enrich_extra(site) -> None:
    for g in site.games.values():
        x, cls = g["x"], g["cls"]
        x["latest_hist"] = latest_number_history(g, cls)
        x["companions"] = companions(g, cls)
        x["notable"] = notable_draws(g, cls)
        x["addon"] = addon_stats(g)
        x["mult_stats"] = multiplier_stats(g)
        x["winners"] = winners_summary(g)
        x["dpat"] = digit_patterns_by_position(g) if cls == "digits" else None
        x["dsums"] = digit_exact_sums(g) if cls == "digits" else []
        x["boxes"] = box_combinations(g) if cls == "digits" else None
        x["sessions"] = sibling_sessions(g, site)
        x["single"] = single_number_odds(g, x["odds"])


def digit_patterns_by_position(game: dict) -> dict | None:
    """Odd/even and low(0-4)/high(5-9) pattern of each draw, position by position, against the 1/2^n expected share."""
    n = (game["pick"] or {}).get("mainCount") or 0
    ds = [d for d in game["drawings"] if len(d["mainNumbers"]) == n]
    if not ds or n < 2 or n > 4:
        return None
    oe = Counter("".join("O" if dg % 2 else "E" for dg in d["mainNumbers"]) for d in ds)
    lh = Counter("".join("H" if dg >= 5 else "L" for dg in d["mainNumbers"]) for d in ds)
    keys = ["".join(p) for p in product("OE", repeat=n)]
    keys_lh = ["".join(p) for p in product("LH", repeat=n)]
    exp = num(len(ds) / 2 ** n)
    return {"total": len(ds), "expected": exp, "share": pct(1 / 2 ** n),
            "oe": [{"p": "-".join(k), "count": oe.get(k, 0)} for k in keys],
            "lh": [{"p": "-".join(k), "count": lh.get(k, 0)} for k in keys_lh]}


def digit_exact_sums(game: dict) -> list[dict]:
    n = (game["pick"] or {}).get("mainCount") or 0
    ds = [d for d in game["drawings"] if len(d["mainNumbers"]) == n]
    if not ds or n not in (2, 3, 4):
        return []
    dist = digit_sum_distribution(n)
    obs = Counter(sum(d["mainNumbers"]) for d in ds)
    space = 10 ** n
    last = {}
    for i, d in enumerate(ds):
        last.setdefault(sum(d["mainNumbers"]), d["drawDate"])
    return [{"sum": s, "ways": dist[s], "odds": one_in(dist[s] / space), "expected": num(dist[s] / space * len(ds), 2), "drawn": obs.get(s, 0),
             "last": date_text(last[s]) if s in last else "—"} for s in sorted(dist)]


def box_combinations(game: dict) -> list[dict] | None:
    """Every box number of a Pick 2-4 game, grouped by type, with its odds and how often it was drawn (any order)."""
    n = (game["pick"] or {}).get("mainCount") or 0
    if n not in (2, 3, 4):
        return None
    ds = [d for d in game["drawings"] if len(d["mainNumbers"]) == n]
    drawn = Counter("".join(map(str, sorted(d["mainNumbers"]))) for d in ds)
    groups: dict[int, list] = {}
    for combo in combinations_with_replacement(range(10), n):
        sig = tuple(sorted(Counter(combo).values(), reverse=True))
        ways = factorial(n) // _prod_fact(sig)
        key = "".join(map(str, combo))
        groups.setdefault(ways, []).append((key, drawn.get(key, 0)))
    space = 10 ** n
    return [{"ways": w, "name": pattern_name(tuple(sorted(Counter(items[0][0]).values(), reverse=True)), n), "odds": one_in(w / space),
             "count": len(items), "combos": items} for w, items in sorted(groups.items(), reverse=True)]


SESSION_WORDS = re.compile(r"\s*[\(\-]?\s*\b(midday|mid-day|evening|night|day|morning|noche|d[ií]a|sunset)\b\s*\)?\s*$", re.I)


def sibling_sessions(game: dict, site) -> list[dict] | None:
    """Same-day results of a game's other daily sessions (Midday / Evening ...) side by side."""
    if not game["home_state"] or game["is_multistate"] or not SESSION_WORDS.search(game["name"]):
        return None
    base = SESSION_WORDS.sub("", game["name"]).strip()
    sibs = [g for g in site.state_games(game["home_state"]) if SESSION_WORDS.search(g["name"]) and SESSION_WORDS.sub("", g["name"]).strip() == base
            and g["pick"] == game["pick"]]
    if len(sibs) < 2:
        return None
    sibs.sort(key=lambda g: g["latest"]["drawDate"].astimezone(ZoneInfo(g["tz"])).time())
    by_day: dict = {}
    for g in sibs:
        for d in g["drawings"]:
            by_day.setdefault(d["drawDate"].date(), {})[g["id"]] = " ".join(map(str, d["mainNumbers"]))
    days = sorted(by_day, reverse=True)[:30]
    return {"base": base, "games": sibs, "rows": [{"date": day.strftime("%a, %b %-d, %Y"), "cells": [by_day[day].get(g["id"], "—") for g in sibs]}
                                                  for day in days]}


def single_number_odds(game: dict, odds: dict | None) -> dict | None:
    """Chance that one chosen number (and one chosen pair) is drawn, per draw and over several draws."""
    if not odds or odds["kind"] not in ("lotto", "keno"):
        return None
    n_pool, drawn = odds["n_pool"], odds["drawn"]
    p1 = drawn / n_pool
    p2 = drawn * (drawn - 1) / (n_pool * (n_pool - 1))
    rows = [{"draws": k, "one": pct(1 - (1 - p1) ** k), "miss": pct((1 - p1) ** k), "pair": pct(1 - (1 - p2) ** k)} for k in (1, 5, 10, 25, 50, 100)]
    sp = None
    if odds.get("s_pool") and odds.get("s_k") == 1:
        ps = 1 / odds["s_pool"]
        sp = {"name": odds["special_name"] or "bonus", "p": one_in(ps), "rows": [{"draws": k, "one": pct(1 - (1 - ps) ** k)} for k in (1, 10, 25, 50, 100)]}
    return {"p1": one_in(p1), "p2": one_in(p2), "rows": rows, "sp": sp, "n_pool": n_pool, "drawn": drawn,
            "avg_gap": num(n_pool / drawn, 1)}


# MARK: - State and home page blocks

def nums_text(game: dict, d: dict) -> str:
    if game["shape"] == "teamPick":
        return ", ".join(d.get("winningTeams") or [])
    if game["shape"] == "cardDraw":
        return ", ".join(d.get("pokerCards") or [])
    if game["shape"] == "horseRace":
        return "-".join(map(str, d.get("derbyPositions") or []))
    t = " ".join(map(str, d["mainNumbers"]))
    if d["specialNumbers"]:
        t += f" + {' '.join(map(str, d['specialNumbers']))}"
    if d.get("addOnDigit") is not None:
        t += f" (+{d['addOnDigit']})"
    return t


SPECIAL_SHORT = {"Powerball": "PB", "Mega Ball": "MB", "Megaball": "MB", "Mega": "MB", "Cash Ball": "Cash Ball",
                 "Millionaire Ball": "MB", "Star Ball": "Star Ball", "Bonus Ball": "Bonus", "Bonus Number": "Bonus",
                 "Bonus": "Bonus", "Plus": "Plus", "Red Ball": "Red Ball", "Extra Shot": "Extra Shot",
                 "Extra Ball": "Extra", "Super Ball": "Super Ball"}
ADDON_NAMES = {"fireball": "Fireball", "wild_ball": "Wild Ball", "superball": "Superball"}


def title_numbers(game: dict, d: dict) -> str:
    """Winning numbers written for a page title or search snippet: "4-1-3, Fireball 2", "31-41-46-55-64 PB 19"."""
    if game["shape"] in ("teamPick", "cardDraw", "horseRace"):
        return nums_text(game, d)
    if len(d["mainNumbers"]) > 8:  # Keno / Quick Draw / Pick 10: the list would fill the title
        return f"{len(d['mainNumbers'])} numbers drawn"
    t = "-".join(map(str, d["mainNumbers"]))
    if d["specialNumbers"]:
        name = (game.get("pick") or {}).get("specialName") or "Bonus"
        t += f" {SPECIAL_SHORT.get(name, name)} {'-'.join(map(str, d['specialNumbers']))}"
    if d.get("addOnDigit") is not None:
        field = (game.get("live_rule") or {}).get("addOnDigitField")
        t += f", {ADDON_NAMES.get(field, 'add-on')} {d['addOnDigit']}"
    return t


def recent_results(games: list[dict], days: int = 7) -> dict:
    """Every draw of these games in the last `days` days before the newest one, newest first. days=0 picks 7, 14 or
    30 days: the shortest window with at least 25 draws, so states with few games still show a useful list."""
    if days == 0:
        for days in (7, 14, 30):
            if len(recent_results(games, days)["rows"]) >= 25:
                break
    newest = max(g["latest"]["drawDate"] for g in games)
    cutoff = newest - timedelta(days=days)
    rows = []
    for g in games:
        for d in g["drawings"]:
            if d["drawDate"] <= cutoff:
                break
            rows.append({"when": d["drawDate"], "game": g, "numbers": nums_text(g, d)})
    rows.sort(key=lambda r: (r["when"].date(), r["when"].astimezone(ZoneInfo("America/New_York")).time()), reverse=True)
    return {"rows": rows, "days": days, "from": date_text(cutoff + timedelta(days=1)), "to": date_text(newest)}


def next_draws(games: list[dict], count: int = 12) -> list[dict]:
    rows = [{"when": d, "game": g} for g in games for d in g["upcoming"][:4]]
    rows.sort(key=lambda r: r["when"])
    return rows[:count]


def latest_by_state(site) -> list[dict]:
    out = []
    for st in site.states:
        games = [g for g in site.state_games(st) if not g["is_multistate"]] or site.state_games(st)
        if not games:
            continue
        g = max(games, key=lambda g: g["latest"]["drawDate"])
        out.append({"state": st, "game": g, "date": g["latest"]["drawDate"], "numbers": nums_text(g, g["latest"]), "count": len(site.state_games(st))})
    return out


def state_extra_faq(state: dict, games: list[dict]) -> list[tuple[str, str]]:
    name, out = state["name"], []
    rr = recent_results(games, 1)
    if rr["rows"]:
        day = rr["rows"][0]["when"]
        same = [r for r in rr["rows"] if r["when"].date() == day.date()]
        out.append((f"What were the {name} lottery numbers on {day.strftime('%B %-d, %Y')}?",
                    "; ".join(f"{r['game']['name']}: {r['numbers']}" for r in same[:8]) + "."))
    nd = next_draws(games, 6)
    if nd:
        first = nd[0]
        out.append((f"When is the next {name} lottery drawing?",
                    f"{first['game']['name']} on {first['when'].astimezone(ZoneInfo(first['game']['tz'])).strftime('%A, %B %-d at %-I:%M %p')} {first['game']['tz_abbr']}."))
        day = first["when"].astimezone(ZoneInfo(first["game"]["tz"])).date()
        same_day = sorted({r["game"]["name"] for r in next_draws(games, 60) if r["when"].astimezone(ZoneInfo(r["game"]["tz"])).date() == day})
        out.append((f"Which {name} lottery games are drawn on {day.strftime('%A, %B %-d')}?", join_words(same_day) + "."))
    per_week = sum(g["x"]["sched"]["per_week"] for g in games)
    out.append((f"How many {name} lottery drawings are there each week?", f"About {per_week}, across {len(games)} draw games."))
    c = claim_for(state)
    if c:
        out.append((f"How long do I have to claim a {name} lottery prize?",
                    f"Draw-game prizes in {name}: {c['summary']} from the drawing date." + (f" {c['note']}" if c["note"] else "")
                    + " Confirm the exact last day with the lottery before the deadline."))
    return out


# MARK: - Shared box-combination pages (one per digit count instead of the same list on every Pick game's odds page)

def box_hub(site, n: int) -> dict | None:
    games = [g for g in site.games.values() if g.get("cls") == "digits" and (g["pick"] or {}).get("mainCount") == n]
    if not games:
        return None
    draws = [(g, d) for g in games for d in g["drawings"] if len(d["mainNumbers"]) == n]
    drawn = Counter("".join(map(str, sorted(d["mainNumbers"]))) for _, d in draws)
    last = {}
    for g, d in sorted(draws, key=lambda x: x[1]["drawDate"], reverse=True):
        last.setdefault("".join(map(str, sorted(d["mainNumbers"]))), (g, d["drawDate"]))
    space = 10 ** n
    groups: dict[int, list] = {}
    for combo in combinations_with_replacement(range(10), n):
        key = "".join(map(str, combo))
        sig = tuple(sorted(Counter(combo).values(), reverse=True))
        ways = factorial(n) // _prod_fact(sig)
        perms = sorted({"".join(map(str, p)) for p in __import__("itertools").permutations(combo)}) if n <= 3 else []
        lg = last.get(key)
        groups.setdefault(ways, []).append({"key": key, "perms": perms, "drawn": drawn.get(key, 0),
                                            "last": date_text(lg[1]) if lg else None, "last_game": lg[0] if lg else None})
    total = len(draws)
    out = []
    for ways, items in sorted(groups.items(), reverse=True):
        sig = tuple(sorted(Counter(items[0]["key"]).values(), reverse=True))
        p = ways / space
        out.append({"ways": ways, "name": pattern_name(sig, n), "odds": one_in(p), "count": len(items), "results": len(items) * ways,
                    "share": pct(len(items) * ways / space), "expected_each": num(total * p, 1), "items": items,
                    "drawn": sum(i["drawn"] for i in items), "expected": num(total * len(items) * p, 0)})
    ranked = sorted((i for grp in out for i in grp["items"]), key=lambda i: (-i["drawn"], i["key"]))
    names = {2: "Pick 2", 3: "Pick 3", 4: "Pick 4"}
    by_state = sorted(games, key=lambda g: ((g["home_state"] or {}).get("name", ""), g["name"]))
    return {"n": n, "name": names[n], "path": f"/{names[n].lower().replace(' ', '-')}-box-combinations/", "groups": out,
            "combos": sum(g["count"] for g in out), "space": space, "games": by_state, "draws": total, "top": ranked[:15],
            "newest": max(d["drawDate"] for _, d in draws) if draws else None,
            "first": min(d["drawDate"] for _, d in draws) if draws else None}


def box_hub_faq(h: dict) -> list[tuple[str, str]]:
    name, n = h["name"], h["n"]
    out = [(f"How many {name} box combinations are there?",
            f"{h['combos']:,} sets of {n} digits (order ignored), covering all {h['space']:,} possible results: " +
            "; ".join(f"{g['count']} {g['name'].lower()} ({g['ways']}-way)" for g in h["groups"]) + ".")]
    for g in h["groups"]:
        if g["ways"] > 1:
            out.append((f"What are the odds of a {g['ways']}-way {name} box?", f"{g['odds']}: the {g['ways']} orders of your digits out of {h['space']:,} results."))
    if h["top"]:
        out.append((f"Which {name} box numbers come up most often?",
                    ", ".join(f"{i['key']} ({i['drawn']} times)" for i in h["top"][:5]) + f", across {h['draws']:,} draws of {len(h['games'])} {name}-style games."))
    if n == 3:
        out.append((f"What numbers does a {name} 6-way box cover?", "All six orders of three different digits: for 123 they are 123, 132, 213, 231, 312 and 321."))
        out.append((f"What numbers does a {name} 3-way box cover?", "The three orders of a pair plus one digit: for 112 they are 112, 121 and 211."))
    out.append((f"Can you play a {name} triple or double as a box?",
                "A number with all digits the same has only one order, so a box play on it is the same as a straight play; most lotteries do not sell it as a box."
                if n > 1 else ""))
    return out



# MARK: - Actual per-draw prizes (games whose prizes change every draw)

def draw_prize_rows(game: dict, date_key: str) -> list[dict]:
    """One drawing's actual prize per winning play and winner count, tier by tier, in prize-chart order."""
    prizes = (game.get("draw_prizes") or {}).get(date_key)
    if not prizes:
        return []
    pm = {str(t.get("tierKey")) for t in game["payout"] if t.get("pariMutuel")}
    out = []
    for t in game["payout"]:
        key = str(t.get("tierKey"))
        v = prizes.get(key)
        if v:
            no_winner = (t.get("isJackpotTier") or key in pm) and v.get("winners") == 0 and not v.get("prize")
            out.append({"label": t.get("label") or key,
                        "prize": "No winner" if no_winner else (money2(round(v["prize"], 2)) if v.get("prize") is not None else "—"),
                        "winners": f"{v['winners']:,}" if v.get("winners") is not None else "—", "varies": key in pm})
    return out


def draw_winners_total(game: dict, date_key: str) -> int | None:
    prizes = (game.get("draw_prizes") or {}).get(date_key) or {}
    w = [v.get("winners") for v in prizes.values() if v.get("winners") is not None]
    return sum(w) if w else None


def when_label(d: datetime, now: datetime) -> str | None:
    """"Tonight's" / "Today's" / "Last night's" / "Yesterday's" for a draw, judged in the draw's own time zone at build
    time (the site rebuilds every 30 minutes). Draws at 5 PM or later are night draws. None for anything older."""
    local_now = now.astimezone(d.tzinfo) if d.tzinfo else now
    days = (local_now.date() - d.date()).days
    night = d.hour >= 17
    if days == 0:
        return "Tonight's" if night else "Today's"
    if days == 1:
        return "Last night's" if night else "Yesterday's"
    return None


def last_night(game: dict, now: datetime) -> list[dict]:
    """The game's draws from today and yesterday (local time), newest first, with labels and that draw's prizes."""
    out = []
    for d in game["drawings"][:4]:
        label = when_label(d["drawDate"], now)
        if not label:
            break
        key = d["drawDate"].strftime("%Y-%m-%d")
        out.append({"label": label, "draw": d, "numbers": nums_text(game, d),
                    "prizes": draw_prize_rows(game, key), "winners": draw_winners_total(game, key)})
    return out

def prize_history(game: dict) -> dict | None:
    """Latest draw's actual prizes and, per tier, the last 10 draws' latest / average / low / high."""
    from .model import Site
    if not game.get("draw_prizes"):
        return None
    labels = {str(t.get("tierKey")): t.get("label") or t.get("tierKey") for t in game["payout"]}
    pm = {str(t.get("tierKey")) for t in game["payout"] if t.get("pariMutuel")}
    dp = game["draw_prizes"]
    last_date = max(dp)
    from datetime import datetime as _dt
    latest = {"drawDate": _dt.strptime(last_date, "%Y-%m-%d"), "prizes": dp[last_date]}
    rows = []
    for t in game["payout"]:
        key = str(t.get("tierKey"))
        r = Site._recent_prize(game, key)
        if r and not t.get("isJackpotTier") and (key in pm or t.get("basePrize") is None):
            winners = [dp[d][key].get("winners") for d in sorted(dp, reverse=True) if key in dp[d]][:10]
            winners = [w for w in winners if w is not None]
            rows.append({"label": labels[key], "latest": money2(round(r["latest"], 2)), "avg": money2(round(r["avg"], 2)),
                         "min": money2(round(r["min"], 2)), "max": money2(round(r["max"], 2)), "n": r["n"],
                         "winners": num(sum(winners) / len(winners), 1) if winners else "—", "key": key, "value": r["avg"]})
    latest_rows = draw_prize_rows(game, last_date)
    return {"rows": rows, "latest": latest, "latest_rows": latest_rows, "draws": len(game["draw_prizes"])} if (rows or latest_rows) else None


# MARK: - One drawing-time page per multi-session game

def time_hubs(site) -> list[dict]:
    """A state game drawn in several daily sessions (Midday / Evening ...) is several games in the data, and each had its
    own, nearly identical drawing-time page. One page per game now lists every session; the session pages stay up but
    point their canonical URL here and leave the sitemap. Cash Pop sessions already share a hub and are skipped."""
    groups: dict[tuple, list] = {}
    for g in site.games.values():
        if g["is_multistate"] or not g["home_state"] or g.get("hub") or not SESSION_WORDS.search(g["name"]) or not g["upcoming"]:
            continue
        base = SESSION_WORDS.sub("", g["name"]).strip()
        groups.setdefault((g["home_state"]["code"], base, str(g["pick"])), []).append(g)
    taken = {g["path"] for g in site.games.values()}
    hubs = []
    for (_, base, _), sessions in sorted(groups.items()):
        if len(sessions) < 2:
            continue
        state = sessions[0]["home_state"]
        slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")
        if f"/{state['slug']}/{slug}/" in taken:
            continue
        tz = sessions[0]["tz"]
        sessions.sort(key=lambda g: (g["upcoming"][0].astimezone(ZoneInfo(g["tz"])).time(), g["name"]))
        upcoming = sorted(((d, g) for g in sessions for d in g["upcoming"][:10]), key=lambda r: r[0])
        recent = sorted(((d, g) for g in sessions for d in g["drawings"][:20]), key=lambda r: r[0]["drawDate"], reverse=True)[:30]
        hub = {"path": f"/{state['slug']}/{slug}/drawing-time/", "name": base, "display_name": f"{state['name']} {base}",
               "state": state, "sessions": sessions, "tz": tz, "tz_abbr": sessions[0]["tz_abbr"],
               "clock": {"tz": tz, "tz_abbr": sessions[0]["tz_abbr"], "upcoming": [d for d, _ in upcoming]},
               "upcoming": upcoming[:12], "recent": recent,
               "per_week": sum(g["x"]["sched"]["per_week"] for g in sessions),
               "last": max(g["latest"]["drawDate"] for g in sessions)}
        for g in sessions:
            g["time_hub"] = hub
        # Same prize table in every session (most Pick N games): the odds pages are near-copies, so one session's odds
        # page (the latest one in the day) is the one Google is asked to index and the others point their canonical
        # to it. Sessions whose prizes differ (pari-mutuel amounts per drawing) keep their own pages.
        priced = [g for g in sessions if g["payout_rows"]]
        sig = lambda g: [(r["label"], r["prize"], r["kind"], r.get("odds")) for r in g["payout_rows"]]
        if len(priced) > 1 and all(sig(g) == sig(priced[0]) for g in priced):
            hub["odds"] = {"primary": priced[-1], "sessions": priced, "path": priced[-1]["path"] + "odds/"}
        hubs.append(hub)
    return hubs


# U.S. Virgin Islands Caribbean Numbers: one drawing per time slot, sold as three bet types (Quiniela, Pale, Tripleta)
# that were three games with the same numbers. Quiniela's pages are the canonical ones; Pale and Tripleta keep their own
# prizes & odds page (different prize tables) and point every other page at the matching Quiniela page.
CARIBBEAN_BETS = re.compile(r"^(vi-numbers-)(pale|tripleta)(-.+)$")


def bet_type_canonicals(site) -> None:
    by_id = {g["id"]: g for g in site.games.values()}
    for g in site.games.values():
        m = CARIBBEAN_BETS.match(g["id"])
        main = by_id.get(f"{m.group(1)}quiniela{m.group(3)}") if m else None
        if main:
            g["bet_main"] = main
            main.setdefault("bet_variants", []).append(g)


def time_hub_faq(hub: dict) -> list[tuple[str, str]]:
    name, s, tz = hub["display_name"], hub["sessions"], hub["tz_abbr"]
    times = "; ".join(f"{g['name']} at {g['draw_time_local']} {tz}" for g in s)
    nxt, ng = hub["upcoming"][0] if hub["upcoming"] else (None, None)
    out = [(f"How many {name} drawings are there each day?", f"{len(s)} drawings: {times}."),
           (f"What time is the {name} drawing?", f"{times}. Each session is a separate drawing with its own winning numbers.")]
    if nxt:
        out.append((f"When is the next {name} drawing?",
                    f"The {ng['name']} drawing on {nxt.astimezone(ZoneInfo(ng['tz'])).strftime('%A, %B %-d at %-I:%M %p')} {tz}."))
    out.append((f"Which days is {name} drawn?",
                "; ".join(f"{g['name']}: {', '.join(g['draw_days'])}" for g in s) + "."))
    out.append((f"How many {name} drawings are there in a week?", f"{hub['per_week']} across all sessions."))
    latest = "; ".join(f"{g['name']} ({g['latest']['drawDate'].astimezone(ZoneInfo(g['tz'])).strftime('%b %-d')}): {nums_text(g, g['latest'])}" for g in s)
    out.append((f"What were the latest {name} numbers?", latest + "."))
    out.append((f"Does a {name} ticket cover every session?",
                "No. A ticket is for the session(s) you choose when you buy it; each session is drawn and paid separately."))
    return out


# MARK: - A state that pays a shared game differently (California: Powerball / Mega Millions pari-mutuel)

def _state_cell(v: dict) -> str:
    if v.get("prize") is None:
        return "—"
    if not v["prize"] and v.get("winners") == 0:
        return "No winner"
    return money2(round(v["prize"], 2))


def state_prize_tables(game: dict, site) -> list[dict]:
    out = []
    national = {str(t.get("tierKey")): t.get("basePrize") for t in game["payout"]}
    for v in game.get("state_prizes") or []:
        ph = prize_history({"payout": v["payout"], "draw_prizes": v["draw_prizes"]})
        if not ph:
            continue
        dp = v["draw_prizes"]
        keys = [str(t.get("tierKey")) for t in v["payout"] if not t.get("isJackpotTier")]
        labels = {str(t.get("tierKey")): t.get("label") or t.get("tierKey") for t in v["payout"]}
        dates = sorted(dp, reverse=True)[:8]
        from datetime import datetime as _dt
        grid = [{"label": labels[k], "national": money2(national[k]) if national.get(k) is not None else "—",
                 "cells": [_state_cell(dp[d].get(k) or {}) for d in dates]}
                for k in keys]
        st = site.state_by_code.get(v["state_code"])
        out.append({"state": st, "name": st["name"] if st else v["state_code"], "note": v["note"], "ph": ph, "grid": grid,
                    "dates": [_dt.strptime(d, "%Y-%m-%d").strftime("%b %-d") for d in dates]})
    return out


# MARK: - Prize claim deadlines (data/claim_deadlines.json, checked against each lottery's rules)

def _period_text(p: dict) -> str:
    if p.get("years"):
        return "1 year" if p["years"] == 1 else f"{p['years']} years"
    if p.get("months"):
        return f"{p['months']} months"
    return f"{p['days']} days"


CLAIM_DATA = __import__("json").loads((__import__("pathlib").Path(__file__).resolve().parent.parent / "data" / "claim_deadlines.json").read_text())


def claim_for(state: dict) -> dict | None:
    rows = claim_rows([state])
    return rows[0] if rows else None


def claim_rows(states: list[dict]) -> list[dict]:
    rows = []
    for st in states:
        c = CLAIM_DATA["states"].get(st["code"])
        if not c:
            continue
        periods = [{"text": _period_text(p), "label": p.get("label"), **{k: p[k] for k in ("days", "months", "years") if k in p}}
                   for p in c["periods"]]
        rows.append({"state": st, "periods": periods, "note": c.get("note"), "source": c.get("source"),
                     "summary": "; ".join((f"{p['text']} ({p['label']})" if p["label"] else p["text"]) for p in periods)})
    return rows


# MARK: - Cross-state game-type hubs (/pick-3/, /pick-4/ ...)
# Searches like "pick 3" or "pick 3 past winning numbers" name no state; Google sent them to one state's page
# (2026-12-24: ~4,600 impressions a month, almost no clicks). One page per game type lists every state's draws.

TYPE_HUBS = [
    {"slug": "pick-3", "name": "Pick 3", "aka": "Pick 3, Daily 3, Cash 3, Play 3, Numbers and DC-3",
     "match": lambda g: g["cls"] == "digits" and (g["pick"] or {}).get("mainCount") == 3},
    {"slug": "pick-4", "name": "Pick 4", "aka": "Pick 4, Daily 4, Cash 4, Play 4, Win 4 and DC-4",
     "match": lambda g: g["cls"] == "digits" and (g["pick"] or {}).get("mainCount") == 4},
    {"slug": "pick-5", "name": "Pick 5", "aka": "Pick 5, Play 5, Georgia Five and DC-5",
     "match": lambda g: g["cls"] == "digits" and (g["pick"] or {}).get("mainCount") == 5},
    {"slug": "cash-5", "name": "Cash 5", "aka": "Cash 5, Cash Five, CA$H 5, Jersey Cash 5, Palmetto Cash 5, Rolling Cash 5 and Mass Cash",
     "match": lambda g: g["cls"] == "lotto" and not g["is_multistate"]
     and re.search(r"cash ?5|cash five|ca\$h 5|mass cash", g["name"], re.I) is not None},
    {"slug": "fantasy-5", "name": "Fantasy 5", "aka": "Fantasy 5",
     "match": lambda g: g["cls"] == "lotto" and not g["is_multistate"] and "fantasy 5" in g["name"].lower()},
    {"slug": "cash-pop", "name": "Cash Pop", "aka": "Cash Pop",
     "match": lambda g: g["cls"] == "pop" and not g["is_multistate"]},
]


def _et_time(d: datetime) -> str:
    return d.astimezone(ZoneInfo("America/New_York")).strftime("%-I:%M %p")


def type_hubs(site) -> list[dict]:
    taken = {g["path"] for g in site.games.values()}
    hubs = []
    for spec in TYPE_HUBS:
        games = [g for g in site.games.values() if g.get("home_state") and spec["match"](g)]
        path = f"/{spec['slug']}/"
        if len(games) < 3 or path in taken:
            continue
        games.sort(key=lambda g: (g["home_state"]["name"], g["latest"]["drawDate"].astimezone(ZoneInfo(g["tz"])).time(), g["name"]))
        by_state: dict[str, list] = {}
        for g in games:
            by_state.setdefault(g["home_state"]["code"], []).append(g)
        states = [{"state": gs[0]["home_state"], "games": gs} for gs in by_state.values()]
        recent = sorted(({"g": g, "r": r} for g in games for r in g["x"]["last_night"]),
                        key=lambda i: i["r"]["draw"]["drawDate"], reverse=True)
        times = sorted(({"g": g, "et": _et_time(g["upcoming"][0] if g["upcoming"] else g["latest"]["drawDate"]),
                         "sort": (g["upcoming"][0] if g["upcoming"] else g["latest"]["drawDate"]).astimezone(ZoneInfo("America/New_York")).time()}
                        for g in games), key=lambda t: (t["sort"], t["g"]["home_state"]["name"]))
        prices = sorted({g["x"]["price"] for g in games if g["x"].get("price")})
        addons = sorted({a.get("name") for g in games for a in ((g["pick"] or {}).get("addOns") or []) if a.get("name")})
        per_day = sum(g["x"]["sched"]["per_week"] for g in games) / 7
        hubs.append({**{k: v for k, v in spec.items() if k != "match"}, "path": path, "games": games, "states": states,
                     "recent": recent, "times": times, "prices": prices, "addons": addons,
                     "per_day": round(per_day), "last": max(g["latest"]["drawDate"] for g in games),
                     "odds": next((g["x"]["odds"] for g in games if g["x"].get("odds")), None),
                     "first_time": times[0] if times else None, "last_time": times[-1] if times else None})
        for g in games:
            g["type_hub"] = {"path": path, "name": spec["name"], "states": len(states)}
    return hubs


def type_hub_faq(h: dict) -> list[tuple[str, str]]:
    name, out = h["name"], []
    if h["recent"]:
        rows = h["recent"][:6]
        out.append((f"What were last night's {name} numbers?",
                    "; ".join(f"{i['g']['home_state']['name']} {i['g']['name']}: {i['r']['numbers']}" for i in rows)
                    + f". Every state's draws from yesterday and today are listed at the top of this page."))
    out.append((f"Which states have {name}?",
                f"{len(h['states'])} lotteries run a {name}" + (f"-style game ({h['aka']}): " if h["aka"] != name else " game: ")
                + join_words([s["state"]["name"] for s in h["states"]]) + "."))
    if h["first_time"] and h["last_time"]:
        out.append((f"What time is the {name} drawing?",
                    f"It depends on the state and session. The earliest drawing is {h['first_time']['g']['home_state']['name']} "
                    f"{h['first_time']['g']['name']} at {h['first_time']['et']} ET and the latest is "
                    f"{h['last_time']['g']['home_state']['name']} {h['last_time']['g']['name']} at {h['last_time']['et']} ET. "
                    f"About {h['per_day']} {name} drawings take place across the US each day."))
    if h["prices"]:
        lo, hi = h["prices"][0], h["prices"][-1]
        out.append((f"How much does a {name} ticket cost?",
                    f"{money2(lo)} per play" + ("" if lo == hi else f" in some states and up to {money2(hi)} in others") + ", before add-ons."))
    out.append((f"Where can I see past {name} winning numbers?",
                f"Each state's {name} game has its own history page with the last 100 drawings, linked in the table on this page, "
                "and most also have yearly archives."))
    return out



def state_head(state: dict, games: list[dict], limit: int = 155) -> dict:
    """Title date and search snippet for a state page: the newest drawing day, then that day's own-state results
    (latest first) as far as they fit in `limit` characters, instead of a list of every game's name."""
    newest = max(g["latest"]["drawDate"] for g in games)
    day = newest.date()
    drawn = [g for g in games if g["latest"]["drawDate"].date() == day]
    drawn.sort(key=lambda g: (g["is_multistate"], -g["latest"]["drawDate"].timestamp()))
    short = state_short(state)
    text = f"{state['name']}{f' ({short})' if short else ''} lottery results for {newest.strftime('%A, %B %-d, %Y')}:"
    tail = f" Winning numbers, jackpots and drawing times for all {len(games)} games."
    parts = []
    for g in drawn:
        name = g.get("display_name") or g["name"]
        if name.startswith(state["name"] + " "):  # "Illinois Pick 3 (Evening)" on the Illinois page: "Pick 3 (Evening)"
            name = name[len(state["name"]) + 1:]
        part = f"{name} {title_numbers(g, g['latest'])}"
        if len(text) + len(" " + "; ".join(parts + [part]) + ".") > limit:
            break
        parts.append(part)
    text += (" " + "; ".join(parts) + ".") if parts else " winning numbers."
    if len(text + tail) <= limit:
        text += tail
    elif len(text + " Jackpots and drawing times.") <= limit:
        text += " Jackpots and drawing times."
    return {"date": newest.strftime("%b %-d"), "description": text}


def pick_alias(game: dict) -> str | None:
    """"Pick 3" for a 3-digit game sold under another name (Daily 3, Cash 3, Play 3, Win 4, Numbers, Pega 3 ...):
    Search Console shows people search the generic name ("pick 3 past winning numbers"), not the state's brand."""
    n = (game.get("pick") or {}).get("mainCount")
    if game.get("cls") != "digits" or n not in (2, 3, 4, 5):
        return None
    if re.search(rf"\bpick[ -]?{n}\b", game.get("display_name") or game["name"], re.I):
        return None
    return f"Pick {n}"


def fit_title(*candidates: str, limit: int = 65) -> str:
    """The first candidate that fits a search-result title (about 65 characters); the last one otherwise."""
    for c in candidates:
        if c and len(c) <= limit:
            return c
    return candidates[-1]


def alias_name(game: dict) -> str:
    """Display name with the generic Pick N name worked in: "California Daily 3 (Evening, Pick 3)",
    "Texas Daily 4 Night (Pick 4)"; the plain display name when the game is already called Pick N."""
    name, alias = game.get("display_name") or game["name"], pick_alias(game)
    if not alias:
        return name
    return f"{name[:-1]}, {alias})" if name.endswith(")") else f"{name} ({alias})"


# Short state names people type into Google (Search Console: "ga lottery", "pa lottery", "cash 5 sc", "pick 3 va
# lottery", "mass daily lottery number"). Massachusetts searchers use the lottery's own name, "Mass".
STATE_SHORT_OVERRIDE = {"MA": "Mass"}


def state_short(state: dict | None) -> str | None:
    if not state or not state.get("code"):
        return None
    return STATE_SHORT_OVERRIDE.get(state["code"], state["code"])


def desc_name(game: dict) -> str:
    """The game's name for a search snippet, with the terms people search for worked in: the state's short name after
    the state ("South Carolina (SC) Palmetto Cash 5") and, for digit games, "N-digit" plus the generic Pick N name
    ("California (CA) Daily 3 (Evening, 3-digit Pick 3)")."""
    name = game.get("display_name") or game["name"]
    state = game.get("home_state")
    short = None if game.get("is_multistate") else state_short(state)
    n = (game.get("pick") or {}).get("mainCount")
    if game.get("cls") == "digits" and n in (2, 3, 4, 5):
        extra = f"{n}-digit" + (f" {pick_alias(game)}" if pick_alias(game) else "")
        name = f"{name[:-1]}, {extra})" if name.endswith(")") else f"{name} ({extra})"
    if short and state and name.startswith(state["name"] + " "):
        name = f"{state['name']} ({short}){name[len(state['name']):]}"
    return name
