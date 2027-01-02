"""Jackpot pages: whether a drawing's jackpot was won, and what a jackpot is worth after taxes.

Tax figures come from data/lottery_taxes.json (federal brackets from the IRS, each state's top income tax rate from
the Tax Foundation table, lottery-specific exemptions from the state's own tax agency). They are estimates for a
single filer who lives in the state where the ticket was bought, before deductions and without local income taxes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TAXES = json.loads((Path(__file__).resolve().parent.parent / "data" / "lottery_taxes.json").read_text())
TAX_PAGE_GAMES = ("powerball", "mega-millions")
# Powerball and Mega Millions annuities: 30 payments over 29 years, each 5% larger than the one before.
ANNUITY_PAYMENTS, ANNUITY_GROWTH = 30, 0.05
# From this jackpot up, every page shows a banner for the next drawing and the social accounts announce it once.
ALERT_FROM = 500_000_000


def jackpot_alerts(site) -> list[dict]:
    out = []
    for gid in TAX_PAGE_GAMES:
        g = site.games.get(gid)
        latest = g and g["latest"]
        if not g or not g.get("jackpot") or g["jackpot"]["amount"] < ALERT_FROM or not latest.get("nextDrawDate"):
            continue
        when = latest["nextDrawDate"]
        if when < site.now:
            continue
        out.append({"game": g, "text": g["jackpot"]["text"], "amount": g["jackpot"]["amount"], "day": when.date(),
                    "cash": g["jackpot"]["cash_text"],
                    "when": f"{when.strftime('%A, %B %-d')} at {when.strftime('%-I:%M %p')} {when.tzname()}"})
    return out


def jackpot_result(game: dict, draw: dict, later: dict | None = None) -> dict | None:
    """Was this drawing's jackpot won? From the lottery's own winner count for the jackpot tier when it reports one,
    otherwise from the jackpot itself: it rolls over (grows) only when nobody wins. None when neither says."""
    tier = next((t for t in game["payout"] if t.get("isJackpotTier")), None)
    if not tier or not draw.get("jackpot"):
        return None
    codes = {s["code"]: s["name"] for s in game.get("states", [])}
    winners = draw.get("winnersByTier") or []
    jp = next((w for w in winners if w.get("tierKey") == tier.get("tierKey")), None)
    nxt = draw.get("nextJackpot") or (later or {}).get("jackpot")
    labels = {t.get("tierKey"): re.sub(r"^(\d+) \+ 0$", r"Match \1", t.get("label") or "") for t in game["payout"]}
    others = [{"tier": labels.get(w["tierKey"]) or w["tierKey"], "count": w.get("winnerCount") or len(w.get("states") or []),
               "states": [codes.get(c, c) for c in w.get("states") or []]}
              for w in winners if w is not jp and w.get("tierKey") != tier.get("tierKey") and (w.get("winnerCount") or w.get("states"))]
    if jp and (jp.get("winnerCount") or 0) > 0:
        won = True
    elif jp and jp.get("winnerCount") == 0:
        won = False
    elif nxt and nxt > draw["jackpot"]:
        won = False
    elif nxt and nxt < draw["jackpot"]:
        won = True
    else:
        return None
    states = [codes.get(c, c) for c in (jp or {}).get("states") or []] if won else []
    return {"won": won, "count": (jp or {}).get("winnerCount") if won else 0, "states": states,
            "jackpot": draw["jackpot"], "next": nxt if nxt and not won else None, "others": others}


def federal_tax(amount: float) -> float:
    brackets = TAXES["federal"]["brackets_single"]
    tax = 0.0
    for i, (floor, rate) in enumerate(brackets):
        top = brackets[i + 1][0] if i + 1 < len(brackets) else None
        if amount <= floor:
            break
        tax += ((min(amount, top) if top else amount) - floor) * rate / 100
    return tax


def annuity_payments(jackpot: float) -> list[float]:
    first = jackpot * ANNUITY_GROWTH / ((1 + ANNUITY_GROWTH) ** ANNUITY_PAYMENTS - 1)
    return [first * (1 + ANNUITY_GROWTH) ** i for i in range(ANNUITY_PAYMENTS)]


def _net(amount: float, rate: float) -> float:
    return amount - federal_tax(amount) - amount * rate / 100


def tax_page(site, game: dict) -> dict | None:
    jp = game.get("jackpot")
    if not jp or not jp.get("cash_text"):
        return None
    latest = game["latest"]
    jackpot = float(jp["amount"])
    cash = float(latest.get("nextCashValue") if latest.get("nextJackpot") else latest.get("cashValue"))
    pays = annuity_payments(jackpot)
    names = {s["code"]: s for s in site.states}
    rows = []
    for s in game.get("states", []):
        t = TAXES["states"].get(s["code"])
        if t is None:
            continue
        rate = t["rate"]
        rows.append({"code": s["code"], "name": s["name"], "slug": names.get(s["code"], {}).get("slug"), "rate": rate,
                     "lump_state": cash * rate / 100, "lump_net": _net(cash, rate),
                     "annuity_net": sum(_net(p, rate) for p in pays),
                     "exempt": s["code"] in TAXES["exempt"], "no_tax": s["code"] in TAXES["no_income_tax"],
                     "notes": t.get("notes")})
    rows.sort(key=lambda r: r["name"])
    best = max(r["lump_net"] for r in rows)
    worst = min(rows, key=lambda r: r["lump_net"])
    fed = federal_tax(cash)
    not_covered = [s["name"] for s in game.get("states", []) if s["code"] in TAXES["not_covered"]]
    return {"path": f"{game['path']}jackpot-after-taxes/", "game": game, "jackpot": jackpot, "cash": cash,
            "draw_date": latest.get("nextDrawDate") if latest.get("nextJackpot") else latest["drawDate"],
            "withheld": cash * TAXES["federal"]["withholding"] / 100, "federal": fed, "after_federal": cash - fed,
            "first_payment": pays[0], "last_payment": pays[-1], "first_net_federal": pays[0] - federal_tax(pays[0]),
            "rows": rows, "best": best, "worst": worst, "zero_states": [r["name"] for r in rows if r["rate"] == 0],
            "not_covered": not_covered, "taxes": TAXES, "last": latest["drawDate"],
            # Figures for the calculator script.
            "calc": {"brackets": TAXES["federal"]["brackets_single"], "withholding": TAXES["federal"]["withholding"],
                     "rates": {r["code"]: r["rate"] for r in rows}, "jackpot": jackpot, "cash": cash,
                     "ratio": cash / jackpot, "n": ANNUITY_PAYMENTS, "g": ANNUITY_GROWTH}}
