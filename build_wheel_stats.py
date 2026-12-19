"""Minimum / maximum prize data for every abbreviated wheel table, for the Budget Wheel Finder.

For each table (k numbers per line, pool v, guarantee "t if m") wheel_stats.c lists every distinct
cumulative match vector C_1..C_k over all draws with exactly m drawn numbers in the pool. With prizes that
never fall as more numbers match, a draw's total prize is a non-negative combination of C_t, so the
minimum lies on the vectors no other vector is below everywhere, and the maximum on those no other is
above everywhere. Only those two fronts are kept: data/wheel-stats.json, {k: {v: {"t-m": {"min": [[C_1..C_k], ...],
"max": [...], "avg": [mean C_1..C_k without a full match], "top": share of draws with one}}}}. The browser
applies each game's prize table (static/js/wheel-rules.js).

Tables a member can't use (pools over 56 that aren't a game's whole field) are skipped.
Run: python3 build_wheel_stats.py [-j 8]   (rebuilds wheel_stats if needed; takes a few minutes)
"""
import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TABLES = ROOT / "backend" / "src" / "api" / "wheels-data.json"
OUT = ROOT / "data" / "wheel-stats.json"
BIN = ROOT / ".cache" / "wheel_stats"
FULL_FIELDS = {"4": {77}, "5": {69, 70}}  # whole fields above 56 that a game uses


def front(vecs, lower):
    """Vectors not dominated: for lower, none other is <= everywhere (and different); for upper, >=."""
    vecs = sorted(set(map(tuple, vecs)), reverse=not lower)
    out = []
    for x in vecs:
        if lower:
            dominated = any(all(a <= b for a, b in zip(y, x)) for y in out)
        else:
            dominated = any(all(a >= b for a, b in zip(y, x)) for y in out)
        if not dominated:
            out.append(x)
    return [list(x) for x in out]


def run(k, v, g, lines):
    t, m = map(int, g.split("-"))
    # Lines are stored as letters: pool index = character code - 65 (backend/src/api/wheel.js).
    payload = f"{k} {v} {m} {len(lines)}\n" + "\n".join(" ".join(str(ord(c) - 65) for c in l) for l in lines) + "\n"
    res = subprocess.run([str(BIN)], input=payload, capture_output=True, text=True, check=True)
    rows = [row.split() for row in res.stdout.split("\n") if row.strip()]
    agg = next(r for r in rows if r[0] == "A")
    lower = [list(map(int, r[1:])) for r in rows if r[0] == "L"]
    upper = [list(map(int, r[1:])) for r in rows if r[0] == "U"]
    total, n0, sums = int(agg[1]), int(agg[2]), [int(x) for x in agg[3:]]
    # "avg": mean C_t over the draws where no line matches all k numbers; "top": share of draws where one does.
    return k, v, g, {"min": lower, "max": upper,
                     "avg": [round(x / n0, 6) for x in sums] if n0 else None, "top": round(1 - n0 / total, 8)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=8)
    ap.add_argument("--max-work", type=float, default=5e10,
                    help="skip tables needing more line checks than this (C(v,m) x lines); they show the minimum prize instead")
    args = ap.parse_args()
    BIN.parent.mkdir(exist_ok=True)
    subprocess.run(["cc", "-O3", "-march=native", "-o", str(BIN), str(ROOT / "wheel_stats.c")], check=True)
    tables = json.loads(TABLES.read_text())
    jobs = []
    for k, vs in tables.items():
        for v, gs in vs.items():
            if int(v) > 56 and int(v) not in FULL_FIELDS.get(k, set()):
                continue
            if int(k) > 7:  # Keno: prizes differ by state, so the finder shows no prize spread for it
                continue
            for g, lines in gs.items():
                jobs.append((int(k), int(v), g, lines))
    # Biggest first so the long ones overlap.
    from math import comb
    work = lambda j: comb(j[1], int(j[2].split("-")[1])) * len(j[3])
    skipped = [f"{j[0]}/{j[1]}/{j[2]}" for j in jobs if work(j) > args.max_work]
    jobs = sorted((j for j in jobs if work(j) <= args.max_work), key=lambda j: -work(j))
    if skipped:
        print("skipped (too slow):", ", ".join(skipped))
    out = {}
    with ThreadPoolExecutor(args.j) as ex:
        for k, v, g, r in ex.map(lambda j: run(*j), jobs):
            out.setdefault(str(k), {}).setdefault(str(v), {})[g] = r
    OUT.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"{len(jobs)} tables -> {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
