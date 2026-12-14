#!/usr/bin/env python3
"""Precomputes abbreviated lottery wheels (covering designs) for the Platinum wheel generator.

A wheel C(v, k, t, m) is a set of k-number lines drawn from v pool positions such that every m-subset
of the pool shares at least t numbers with some line ("t if m"). Lines are found greedily, redundant
lines are pruned, and every table is then exhaustively re-verified before it is written, so each
guarantee printed on the site is proven. Tables are not guaranteed to be minimal.

Usage: python3 backend/scripts/build_wheels.py  (writes backend/src/api/wheels-data.json)
"""
from __future__ import annotations

import json
import random
import sys
import time
from itertools import combinations
from math import comb
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "api" / "wheels-data.json"

# (k, v range, [(t, m), ...]) — guarantees that pay a prize in real 4/5/6-number lotto games.
PLAN = [
    (4, range(5, 17), [(2, 2), (2, 3), (2, 4), (3, 3), (3, 4)]),
    (5, range(6, 19), [(2, 2), (3, 3), (3, 4), (3, 5), (4, 4), (4, 5)]),
    (6, range(7, 19), [(3, 3), (3, 4), (3, 5), (3, 6), (4, 4), (4, 5), (4, 6), (5, 6)]),
]
MAX_WORK = 6e7  # skip tables whose cover matrix would be too large to build quickly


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


def main():
    data, started = {}, time.time()
    for k, vs, guarantees in PLAN:
        for v in vs:
            for t, m in guarantees:
                if m > v or t > m:
                    continue
                work = comb(v, k) * sum(comb(k, j) * comb(v - k, m - j) for j in range(t, min(k, m) + 1))
                if work > MAX_WORK:
                    continue
                if comb(v, k) <= 1:
                    continue
                tickets, masks, total = cover_masks(v, k, t, m)
                best = None
                for seed in range(4 if work < 5e6 else 1):
                    chosen = greedy(tickets, masks, total, seed)
                    if best is None or len(chosen) < len(best):
                        best = chosen
                lines = sorted(tickets[i] for i in best)
                if len(lines) >= comb(v, k):
                    continue  # no saving over the full wheel
                assert verify(lines, v, t, m), (k, v, t, m)
                data.setdefault(str(k), {}).setdefault(str(v), {})[f"{t}-{m}"] = ["".join(chr(65 + x) for x in l) for l in lines]
                print(f"k={k} v={v} {t} if {m}: {len(lines)} lines (full {comb(v, k)})  [{time.time() - started:.0f}s]", flush=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    sys.exit(main())
