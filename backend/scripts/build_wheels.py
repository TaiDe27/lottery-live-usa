#!/usr/bin/env python3
"""Precomputes abbreviated lottery wheels (covering designs) for the Platinum wheel generator.

A wheel C(v, k, t, m) is a set of k-number lines drawn from v pool positions such that every m-subset
of the pool shares at least t numbers with some line ("t if m"). Lines are found greedily, redundant
lines are pruned, then the cover is shrunk by simulated annealing (cover_sa.c, compiled on the fly
with the system C compiler; skipped with a warning if none is available). The previous
wheels-data.json table is also used as a starting point, so a rebuild never makes a table bigger.
Every table is exhaustively re-verified in Python before it is written, so each guarantee printed on
the site is proven. Tables are not guaranteed to be minimal.

Usage: python3 backend/scripts/build_wheels.py [--sa-scale X] [--only K,K,...]
  (writes backend/src/api/wheels-data.json)
  --sa-scale  multiplies each table's annealing time budget (default 1.0; 0 skips annealing)
  --only      rebuild only these line sizes (k); every other table in the file is kept unchanged

Line sizes 4-7 are lotto games (Pick 7 = Lotto Max and other 7-number games); 8-10 are Keno spots.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import time
from multiprocessing import Pool
from itertools import combinations
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[0] / "src" / "api" / "wheels-data.json"
SA_SRC = HERE / "cover_sa.c"

# (k, v range, [(t, m), ...]). Pools up to 20; bigger "weak" pools come from build_weak_wheels.py.
PLAN = [
    (4, range(5, 21), [(2, 2), (2, 3), (2, 4), (3, 3), (3, 4)]),
    (5, range(6, 21), [(2, 2), (3, 3), (3, 4), (3, 5), (4, 4), (4, 5)]),
    (6, range(7, 21), [(3, 3), (3, 4), (3, 5), (3, 6), (4, 4), (4, 5), (4, 6), (5, 6)]),
    (7, range(8, 21), [(3, 7), (4, 7), (5, 7), (6, 7)]),
    # Keno 8/9/10-spot (80 numbers, 20 drawn): three tiers per spot size, pools of 12/15/20.
    (8, (12, 15, 20), [(5, 6), (6, 7), (7, 8)]),
    (9, (12, 15, 20), [(5, 7), (6, 8), (7, 9)]),
    (10, (12, 15, 20), [(5, 8), (6, 9), (8, 10)]),
]
MAX_WORK = 6e7  # above this the exhaustive Python greedy is too slow; cover_sa builds its own start
MAX_LINES = 5000  # the API returns at most 5,000 lines (PAID_MAX_LINES), so bigger tables are skipped


def cover_masks(v, k, t, m):
    tickets = list(combinations(range(v), k))
    msets = list(combinations(range(v), m))
    index = {s: i for i, s in enumerate(msets)}
    masks = []
    for ticket in tickets:
        tset, rest = set(ticket), [x for x in range(v) if x not in ticket]
        mask = 0
        for j in range(t, min(k, m) + 1):
            for inside in combinations(ticket, j):
                for outside in combinations(rest, m - j):
                    mask |= 1 << index[tuple(sorted(inside + outside))]
        masks.append(mask)
    return tickets, masks, len(msets)


def greedy(tickets, masks, total, seed):
    rng = random.Random(seed)
    order = list(range(len(tickets)))
    uncovered = (1 << total) - 1
    chosen = []
    while uncovered:
        rng.shuffle(order)
        best = max(order, key=lambda i: (masks[i] & uncovered).bit_count())
        chosen.append(best)
        uncovered &= ~masks[best]
    # Prune lines whose coverage is fully provided by the others.
    full = (1 << total) - 1
    for i in sorted(chosen, key=lambda i: masks[i].bit_count()):
        others = 0
        for j in chosen:
            if j != i:
                others |= masks[j]
        if others == full:
            chosen.remove(i)
    return chosen


def verify(lines, v, t, m):
    sets = [set(l) for l in lines]
    return all(any(len(s.intersection(ms)) >= t for s in sets) for ms in combinations(range(v), m))


def compile_sa():
    try:
        exe = Path(tempfile.mkdtemp(prefix="cover_sa_")) / "cover_sa"
        subprocess.run(["cc", "-O2", "-o", str(exe), str(SA_SRC), "-lm"], check=True)
        return str(exe)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"warning: could not compile {SA_SRC.name} ({e}); tables will be greedy only", flush=True)
        return None


def to_mask(line):
    return sum(1 << x for x in line)


def from_mask(mask, v):
    return tuple(x for x in range(v) if mask >> x & 1)


def anneal(exe, v, k, t, m, start, seconds, seed):
    """Runs cover_sa; returns its lines, or None if it failed."""
    stdin = "".join(f"{to_mask(l)}\n" for l in start)
    try:
        out = subprocess.run([exe, str(v), str(k), str(t), str(m), str(seconds), str(seed)],
                             input=stdin, capture_output=True, text=True, check=True, timeout=seconds * 3 + 120).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    return sorted(set(from_mask(int(x), v) for x in out.split()))


def build_table(job):
    k, v, t, m, old, exe, sa_scale = job
    started = time.time()
    work = comb(v, k) * sum(comb(k, j) * comb(v - k, m - j) for j in range(t, min(k, m) + 1))
    candidates = []
    if old and verify(old, v, t, m):
        candidates.append(sorted(old))
    # The Python greedy is too slow for 7+-number lines (bigint masks over 10^5 m-subsets); cover_sa
    # builds its own sampled greedy start for those.
    if work <= MAX_WORK and (k <= 6 or not exe):
        tickets, masks, total = cover_masks(v, k, t, m)
        best = None
        for seed in range(4 if work < 5e6 else 1):
            chosen = greedy(tickets, masks, total, seed)
            if best is None or len(chosen) < len(best):
                best = chosen
        candidates.append(sorted(tickets[i] for i in best))
    if not candidates and not exe:
        return k, v, t, m, None, "too large without cover_sa", time.time() - started
    start = min(candidates, key=len) if candidates else []
    lines = start
    if exe and sa_scale > 0:
        seconds = max(5, min(240, int((10 + 1.0 * (len(start) or 200)) * sa_scale)))
        improved = anneal(exe, v, k, t, m, start, seconds, seed=v * 1000 + k * 100 + t * 10 + m)
        if improved and (not lines or len(improved) < len(lines)) and verify(improved, v, t, m):
            lines = improved
    if not lines or not verify(lines, v, t, m):
        return k, v, t, m, None, "no verified cover", time.time() - started
    if len(lines) >= comb(v, k):
        return k, v, t, m, None, "no saving over the full wheel", time.time() - started
    if len(lines) > MAX_LINES:
        return k, v, t, m, None, f"{len(lines)} lines, over MAX_LINES", time.time() - started
    return k, v, t, m, lines, None, time.time() - started


def main():
    sa_scale = float(sys.argv[sys.argv.index("--sa-scale") + 1]) if "--sa-scale" in sys.argv else 1.0
    started = time.time()
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    only = {int(x) for x in sys.argv[sys.argv.index("--only") + 1].split(",")} if "--only" in sys.argv else None
    exe = compile_sa() if sa_scale > 0 else None
    jobs = []
    for k, vs, guarantees in PLAN:
        if only is not None and k not in only:
            continue
        for v in vs:
            for t, m in guarantees:
                if m > v or t > m or comb(v, k) <= 1:
                    continue
                codes = previous.get(str(k), {}).get(str(v), {}).get(f"{t}-{m}")
                old = [tuple(ord(c) - 65 for c in code) for code in codes] if codes else None
                jobs.append((k, v, t, m, old, exe, sa_scale))
    # Biggest tables first so the slow ones don't end up running alone at the end.
    jobs.sort(key=lambda j: -comb(j[1], j[0]) * comb(j[1], j[3]))
    # With --only, every table of the other line sizes is carried over untouched.
    data = {k: {v: dict(g) for v, g in vs.items()} for k, vs in previous.items() if only is not None and int(k) not in only}
    skipped = []
    with Pool(os.cpu_count() or 2) as pool:
        for k, v, t, m, lines, why, secs in pool.imap_unordered(build_table, jobs):
            if lines is None:
                skipped.append((k, v, t, m, why))
                print(f"k={k} v={v} {t} if {m}: skipped ({why})", flush=True)
                continue
            data.setdefault(str(k), {}).setdefault(str(v), {})[f"{t}-{m}"] = ["".join(chr(65 + x) for x in l) for l in lines]
            print(f"k={k} v={v} {t} if {m}: {len(lines)} lines (full {comb(v, k)}) in {secs:.0f}s  [{time.time() - started:.0f}s]", flush=True)
    # Stable key order (k, then v, then guarantee) so diffs of the JSON stay readable.
    data = {k: {v: dict(sorted(g.items())) for v, g in sorted(vs.items(), key=lambda x: int(x[0]))}
            for k, vs in sorted(data.items(), key=lambda x: int(x[0]))}
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB); skipped {len(skipped)} tables")


if __name__ == "__main__":
    sys.exit(main())
