#!/usr/bin/env python3
"""Builds the big "weak guarantee" wheel tables: pools from 25 numbers up to a game's whole field.

These pools are far too big for build_wheels.py's search (C(70, 5) is 12 million 5-subsets), so a
table is built by partition: split the pool into p groups; whenever m winning numbers are in the
pool, some group holds at least ceil(m / p) of them, so covering each group for "t if ceil(m / p)"
covers the whole pool for "t if m". Groups are solved the same way (recursively), from the existing
small tables in wheels-data.json, or with cover_sa (simulated annealing); when a pool is small enough
cover_sa then also tries to shrink the assembled table. Every finished table is proven by
weak_verify.c, which searches all m-subsets of the pool for a counterexample. Tables are correct but
usually far from the smallest possible.

Usage:
  build_weak_wheels.py --list                 JSON list of the planned tables, for the CI matrix
  build_weak_wheels.py --one K V T M OUT.json build and verify one table, write it to OUT.json
  build_weak_wheels.py --merge FILE...        add finished tables to wheels-data.json (never replaces
                                              an existing table with a bigger one)
Options: --sa-seconds N (annealing budget per call, default 600), --sa-max-work N (largest
v * C(v, m) handed to cover_sa, default 6e7: its memory grows with it).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from math import ceil, comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[0] / "src" / "api" / "wheels-data.json"
MAX_LINES = 5000  # the API returns at most 5,000 lines

# (k, pools, [(t, m), ...]): pools step by 5 from 25 and end at each game's whole field.
PLAN = [
    (4, [25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 77], [(2, 4)]),          # Pick 4 (35), Oregon Win for Life (77)
    (5, [25, 30, 35, 40, 45, 50, 55, 60, 65, 69, 70], [(2, 5), (3, 5)]),      # Powerball 69, Mega Millions 70
    (6, [25, 30, 35, 40, 45, 49], [(3, 6)]),
    (7, [25, 30, 35, 40, 45, 50, 52], [(3, 7), (4, 7)]),                       # Lotto Max 7/52
    (8, [25, 30], [(5, 6)]),                                                   # Keno 8-spot
    (9, [25, 30], [(5, 7)]),                                                   # Keno 9-spot
    (10, [25, 30], [(5, 8)]),                                                  # Keno 10-spot
]

SA_SECONDS = 600
SA_MAX_WORK = 6e7


def arg(name, default, cast):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def compile_c(name):
    exe = Path(tempfile.mkdtemp(prefix=name + "_")) / name
    subprocess.run(["cc", "-O2", "-o", str(exe), str(HERE / f"{name}.c"), "-lm"], check=True)
    return str(exe)


def existing_tables():
    return json.loads(DATA.read_text()) if DATA.exists() else {}


def decode(codes):
    return [tuple(ord(c) - 65 for c in code) for code in codes]


def encode(lines):
    return ["".join(chr(65 + x) for x in sorted(l)) for l in lines]


class Builder:
    def __init__(self, sa_seconds, sa_max_work):
        self.sa = compile_c("cover_sa")
        self.verifier = compile_c("weak_verify")
        self.sa_seconds, self.sa_max_work = sa_seconds, sa_max_work
        self.tables = existing_tables()
        self.solve = lru_cache(maxsize=None)(self._solve)

    def verify(self, lines, v, k, t, m):
        text = "\n".join(" ".join(map(str, l)) for l in lines)
        out = subprocess.run([self.verifier, str(v), str(k), str(t), str(m)], input=text, capture_output=True, text=True)
        return out.returncode == 0

    def anneal(self, v, k, t, m, start):
        if v > 63 or v * comb(v, m) > self.sa_max_work:
            return None
        stdin = "".join(f"{sum(1 << x for x in l)}\n" for l in start)
        try:
            out = subprocess.run([self.sa, str(v), str(k), str(t), str(m), str(self.sa_seconds), str(v * 1000 + k * 100 + t * 10 + m)],
                                 input=stdin, capture_output=True, text=True, check=True, timeout=self.sa_seconds * 3 + 600).stdout
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return None
        lines = sorted({tuple(x for x in range(v) if int(n) >> x & 1) for n in out.split()})
        return lines or None

    def _solve(self, v, k, t, m):
        """Lines over pool positions 0..v-1 (each with min(v, k) numbers) guaranteeing t if m."""
        if v <= k:
            return (tuple(range(v)),)
        candidates = []
        codes = self.tables.get(str(k), {}).get(str(v), {}).get(f"{t}-{m}")
        if codes:
            candidates.append(decode(codes))
        for p in range(2, m + 1):
            sub_m = ceil(m / p)
            if sub_m < t:
                break
            sizes = [v // p + (1 if i < v % p else 0) for i in range(p)]
            lines, offset = [], 0
            for size in sizes:
                if size >= sub_m:  # a group too small to hold sub_m winners needs no lines
                    lines += [tuple(offset + x for x in l) for l in self.solve(size, k, t, sub_m)]
                offset += size
            candidates.append(pad(lines, v, k))
        best = min(candidates, key=len) if candidates else None
        improved = self.anneal(v, k, t, m, best or [])
        if improved and (best is None or len(improved) < len(best)) and self.verify(improved, v, k, t, m):
            best = improved
        if best is None:
            raise RuntimeError(f"no construction for k={k} v={v} {t} if {m}")
        return tuple(tuple(l) for l in best)


def pad(lines, v, k):
    """Fills lines that come from a group smaller than k with other pool numbers (never fewer matches)."""
    out = []
    for l in lines:
        l = list(l)
        x = 0
        while len(l) < min(k, v):
            if x not in l:
                l.append(x)
            x += 1
        out.append(tuple(sorted(l)))
    return sorted(set(out))


def plan():
    return [{"k": k, "v": v, "t": t, "m": m} for k, pools, gs in PLAN for v in pools for t, m in gs]


def build_one(k, v, t, m, out_path):
    started = time.time()
    b = Builder(arg("--sa-seconds", SA_SECONDS, int), arg("--sa-max-work", SA_MAX_WORK, float))
    lines = list(b.solve(v, k, t, m))
    ok = all(len(set(l)) == k for l in lines) and b.verify(lines, v, k, t, m)
    result = {"k": k, "v": v, "g": f"{t}-{m}", "lines": encode(lines) if ok else None, "count": len(lines),
              "seconds": round(time.time() - started), "verified": ok,
              "skipped": None if ok and len(lines) <= MAX_LINES else ("failed verification" if not ok else f"{len(lines)} lines, over {MAX_LINES}")}
    Path(out_path).write_text(json.dumps(result))
    print(f"k={k} v={v} {t} if {m}: {len(lines)} lines, verified={ok}, {result['seconds']}s" + (f" SKIPPED ({result['skipped']})" if result["skipped"] else ""))
    return 0 if ok else 1


def merge(paths):
    data = existing_tables()
    for p in paths:
        r = json.loads(Path(p).read_text())
        if r.get("skipped") or not r.get("lines"):
            print(f"{p}: skipped ({r.get('skipped')})")
            continue
        byg = data.setdefault(str(r["k"]), {}).setdefault(str(r["v"]), {})
        old = byg.get(r["g"])
        if old and len(old) <= len(r["lines"]):
            print(f"k={r['k']} v={r['v']} {r['g']}: kept existing {len(old)} lines")
            continue
        byg[r["g"]] = r["lines"]
        print(f"k={r['k']} v={r['v']} {r['g']}: added {len(r['lines'])} lines")
    data = {k: {v: dict(sorted(g.items())) for v, g in sorted(vs.items(), key=lambda x: int(x[0]))}
            for k, vs in sorted(data.items(), key=lambda x: int(x[0]))}
    DATA.write_text(json.dumps(data, separators=(",", ":")))


def main():
    if "--list" in sys.argv:
        print(json.dumps(plan()))
        return 0
    if "--one" in sys.argv:
        i = sys.argv.index("--one")
        k, v, t, m = (int(x) for x in sys.argv[i + 1:i + 5])
        return build_one(k, v, t, m, sys.argv[i + 5])
    if "--merge" in sys.argv:
        merge([p for p in sys.argv[sys.argv.index("--merge") + 1:] if not p.startswith("--")])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
