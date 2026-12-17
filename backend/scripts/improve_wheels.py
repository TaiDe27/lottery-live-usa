#!/usr/bin/env python3
"""Shrinks the existing abbreviated wheel tables (pools up to 20) in wheels-data.json.

Two sources of smaller tables, each proven by weak_verify.c before it can be used:
  * "t if t" tables: the best-known covering design C(v, k, t) from the La Jolla Covering Repository
    (ljcr.dmgordon.org), downloaded on a GitHub Actions runner.
  * "t if m" tables (m > t): a long simulated-annealing run (cover_sa.c) started from the current table,
    in several rounds with different seeds, each round starting from the best cover so far.
A table is replaced only when the new one is verified and has strictly fewer lines; nothing else in
wheels-data.json is touched. Where a La Jolla design is used, backend/wheels-provenance.json records it
(that file is not part of the API's code, and wheels-data.json keeps its format).

Usage:
  improve_wheels.py --list [--sa|--ljcr]       JSON list of tables, for the CI matrix
  improve_wheels.py --one K V T M OUT.json     anneal one m>t table (--sa-minutes N, default 25)
  improve_wheels.py --ljcr OUT_DIR             fetch + verify every t-if-t table from La Jolla
  improve_wheels.py --merge FILE...            add improved tables (never a bigger one)
  improve_wheels.py --parse-ljcr FILE V K      parse a saved La Jolla page (for tests)
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE.parents[0] / "src" / "api" / "wheels-data.json"
PROVENANCE = HERE.parents[0] / "wheels-provenance.json"
WHEELS_PAGE = ROOT / "templates" / "wheels.html"
MAX_POOL = 20
LJCR_URL = "https://ljcr.dmgordon.org/cover/show_cover.php?v={v}&k={k}&t={t}"
LJCR_CREDIT = ('    <p class="fine">Some "match t if t" tables use best-known designs from the '
               '<a href="https://ljcr.dmgordon.org/cover/table.html" rel="noopener">La Jolla Covering Repository</a> '
               '(ljcr.dmgordon.org); every table is verified by us before use.</p>\n')


def arg(name, default, cast):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def decode(codes):
    return [sorted(ord(c) - 65 for c in code) for code in codes]


def encode(lines):
    return sorted("".join(chr(65 + x) for x in sorted(l)) for l in lines)


def compile_c(name):
    exe = Path(tempfile.mkdtemp(prefix=name + "_")) / name
    subprocess.run(["cc", "-O2", "-o", str(exe), str(HERE / f"{name}.c"), "-lm"], check=True)
    return str(exe)


def verify(verifier, lines, v, k, t, m):
    if any(len(set(l)) != k or min(l) < 0 or max(l) >= v for l in lines):
        return False
    text = "\n".join(" ".join(map(str, l)) for l in lines)
    return subprocess.run([verifier, str(v), str(k), str(t), str(m)], input=text, capture_output=True, text=True).returncode == 0


def tables():
    """(k, v, t, m, current line count) for every table with a pool of at most MAX_POOL."""
    out = []
    for k, byv in load(DATA, {}).items():
        for v, byg in byv.items():
            if int(v) > MAX_POOL:
                continue
            for g, codes in byg.items():
                t, m = map(int, g.split("-"))
                out.append({"k": int(k), "v": int(v), "t": t, "m": m, "lines": len(codes)})
    return sorted(out, key=lambda x: (x["k"], x["v"], x["t"], x["m"]))


# MARK: - La Jolla Covering Repository ("t if t" = covering design C(v, k, t))

def parse_ljcr(text, v, k):
    """Blocks of a La Jolla covering page: lines of exactly k distinct numbers in 1..v (or 0..v-1)."""
    blocks = re.findall(r"<pre[^>]*>(.*?)</pre>", text, flags=re.S | re.I)
    text = "\n".join(blocks) if blocks else text  # the design itself is in <pre> when the page has one
    text = html.unescape(re.sub(r"<[^>]+>", "\n", text))
    lines = []
    for raw in text.splitlines():
        nums = raw.split()
        if len(nums) == k and all(n.isdigit() for n in nums):
            lines.append([int(n) for n in nums])
    if not lines:
        return []
    lo = min(min(l) for l in lines)
    hi = max(max(l) for l in lines)
    shift = 1 if lo >= 1 and hi <= v else (0 if lo >= 0 and hi <= v - 1 else None)
    if shift is None:
        return []
    return [sorted(n - shift for n in l) for l in lines]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "lottery-live-usa wheel verifier"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def run_ljcr(out_dir):
    verifier = compile_c("weak_verify")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for tb in [x for x in tables() if x["t"] == x["m"]]:
        k, v, t, m, cur = tb["k"], tb["v"], tb["t"], tb["m"], tb["lines"]
        url = LJCR_URL.format(v=v, k=k, t=t)
        try:
            lines = parse_ljcr(fetch(url), v, k)
        except Exception as e:  # noqa: BLE001 - report and continue with the next table
            print(f"k={k} v={v} {t} if {t}: fetch failed ({e})")
            continue
        finally:
            time.sleep(1)  # be gentle with the repository
        ok = bool(lines) and verify(verifier, lines, v, k, t, m)
        better = ok and len(lines) < cur
        print(f"k={k} v={v} {t} if {t}: ours {cur}, La Jolla {len(lines) if lines else '-'}"
              f"{' (verified)' if ok else ' (NOT verified - ignored)' if lines else ''}{' -> IMPROVED' if better else ''}")
        if better:
            (out_dir / f"ljcr_{k}_{v}_{t}.json").write_text(json.dumps(
                {"k": k, "v": v, "g": f"{t}-{m}", "lines": encode(lines), "source": "ljcr", "url": url, "old": cur}))
    return 0


# MARK: - Simulated annealing for "t if m", m > t

def run_one(k, v, t, m, out_path):
    started = time.time()
    minutes = arg("--sa-minutes", 25, float)
    current = decode(load(DATA, {})[str(k)][str(v)][f"{t}-{m}"])
    sa, verifier = compile_c("cover_sa"), compile_c("weak_verify")
    best, rounds = current, max(1, int(minutes // 5))
    for r in range(rounds):
        seconds = int(minutes * 60 / rounds)
        stdin = "".join(f"{sum(1 << x for x in l)}\n" for l in best)
        try:
            out = subprocess.run([sa, str(v), str(k), str(t), str(m), str(seconds), str(1000 * r + v * 31 + k * 7 + t * 3 + m)],
                                 input=stdin, capture_output=True, text=True, check=True, timeout=seconds * 3 + 600).stdout
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            print(f"round {r}: cover_sa failed ({e})")
            continue
        found = sorted({tuple(x for x in range(v) if int(n) >> x & 1) for n in out.split()})
        if found and len(found) < len(best) and verify(verifier, found, v, k, t, m):
            best = [list(l) for l in found]
        print(f"round {r + 1}/{rounds}: best {len(best)} lines")
    improved = len(best) < len(current) and verify(verifier, best, v, k, t, m)
    Path(out_path).write_text(json.dumps({"k": k, "v": v, "g": f"{t}-{m}", "lines": encode(best) if improved else None,
                                          "source": "sa", "old": len(current), "seconds": round(time.time() - started)}))
    print(f"k={k} v={v} {t} if {m}: {len(current)} -> {len(best) if improved else len(current)} lines"
          f"{' IMPROVED' if improved else ' (no improvement)'}")
    return 0


# MARK: - Merge

def merge(paths):
    data, prov = load(DATA, {}), load(PROVENANCE, {})
    changed = False
    for p in paths:
        r = json.loads(Path(p).read_text())
        if not r.get("lines"):
            continue
        byg = data.get(str(r["k"]), {}).get(str(r["v"]), {})
        old = byg.get(r["g"])
        if old is None or len(old) <= len(r["lines"]):
            print(f"k={r['k']} v={r['v']} {r['g']}: kept existing {len(old) if old else '-'} lines")
            continue
        byg[r["g"]] = r["lines"]
        key = f"{r['k']}:{r['v']}:{r['g']}"
        if r.get("source") == "ljcr":
            prov[key] = {"source": "La Jolla Covering Repository (ljcr.dmgordon.org)", "url": r["url"], "lines": len(r["lines"])}
        else:
            prov.pop(key, None)  # our own annealed table replaced whatever was there
        print(f"k={r['k']} v={r['v']} {r['g']}: {len(old)} -> {len(r['lines'])} lines ({r.get('source')})")
        changed = True
    if not changed:
        return 0
    DATA.write_text(json.dumps(data, separators=(",", ":")))
    PROVENANCE.write_text(json.dumps(dict(sorted(prov.items())), indent=1) + "\n")
    if any(x.get("source", "").startswith("La Jolla") for x in prov.values()):
        page = WHEELS_PAGE.read_text()
        if "La Jolla Covering Repository" not in page:
            page = re.sub(r"(<h2>How lottery wheels work</h2>.*?)(\n  </section>)", lambda mt: mt.group(1) + "\n" + LJCR_CREDIT.rstrip("\n") + mt.group(2),
                          page, count=1, flags=re.S)
            WHEELS_PAGE.write_text(page)
    return 0


def main():
    if "--list" in sys.argv:
        tb = tables()
        if "--sa" in sys.argv:
            tb = [x for x in tb if x["m"] > x["t"] and x["lines"] > 2]
        elif "--ljcr" in sys.argv:
            tb = [x for x in tb if x["m"] == x["t"]]
        print(json.dumps(tb))
        return 0
    if "--one" in sys.argv:
        i = sys.argv.index("--one")
        k, v, t, m = (int(x) for x in sys.argv[i + 1:i + 5])
        return run_one(k, v, t, m, sys.argv[i + 5])
    if "--ljcr" in sys.argv:
        return run_ljcr(sys.argv[sys.argv.index("--ljcr") + 1])
    if "--merge" in sys.argv:
        return merge([p for p in sys.argv[sys.argv.index("--merge") + 1:] if not p.startswith("--")])
    if "--parse-ljcr" in sys.argv:
        i = sys.argv.index("--parse-ljcr")
        print(json.dumps(parse_ljcr(Path(sys.argv[i + 1]).read_text(), int(sys.argv[i + 2]), int(sys.argv[i + 3]))))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
