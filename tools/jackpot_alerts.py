"""Press-pitch alerts (see the journalist outreach plan): opens a GitHub issue, which emails the repo owner, when
  1. a Powerball or Mega Millions jackpot reaches $500 million,
  2. it reaches $1 billion (record territory: check the record before pitching),
  3. a jackpot of $300 million or more has just been won,
  4. it is Dec 20 (year-end roundups) or Jan 2 (year-start roundups).
Each alert fires once: its key is in the issue title, and an issue with that title (open or closed) stops a repeat.
A jackpot run is identified by the date of the draw where the previous jackpot was won.

Usage: GH_TOKEN=… python3 tools/jackpot_alerts.py --data .cache/Lotto-Live-Data --repo TaiDe27/lottery-live-usa [--dry-run]"""
import argparse
import ast
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

PAGES = {"Powerball": "https://lotteryliveusa.com/powerball-number-frequency/",
         "Mega Millions": "https://lotteryliveusa.com/mega-millions-number-frequency/"}
OWNER = "TaiDe27"


def money(text) -> float:
    """'146 Million' / '1.2 Billion' / '116 MILLION' / 1.1e8 -> dollars."""
    if isinstance(text, (int, float)):
        return float(text)
    m = re.search(r"([\d.,]+)\s*(million|billion)?", str(text or ""), re.I)
    if not m:
        return 0.0
    value = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    return value * (1e9 if unit == "billion" else 1e6 if unit == "million" else 1)


def as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    try:
        return ast.literal_eval(value) if value else {}
    except (ValueError, SyntaxError):
        return {}


def powerball(rows: list) -> list[dict]:
    out = []
    for r in rows:
        winners = as_dict(r.get("winners_by_tier")).get("Powerball JACKPOT", {})
        out.append({"date": r["draw_date"], "jackpot": money(r.get("settled_jackpot")),
                    "won": bool(winners.get("states")), "next": money(as_dict(r.get("next_drawing")).get("estimated_jackpot"))})
    return out


def mega_millions(rows: list) -> list[dict]:
    return [{"date": r["draw_date"][:10], "jackpot": money(r.get("current_prize_pool")),
             "won": (r.get("jackpot_winners") or 0) > 0, "next": money(r.get("next_prize_pool"))} for r in rows]


def fmt(dollars: float) -> str:
    return f"${dollars / 1e9:.2f} billion" if dollars >= 1e9 else f"${dollars / 1e6:,.0f} million"


def alerts(data: Path, today: datetime) -> list[tuple[str, str]]:
    found = []
    for name, path, parse in (("Powerball", "multistate/powerball", powerball), ("Mega Millions", "multistate/mega-millions", mega_millions)):
        rows = json.loads((data / "data" / path / "latest.json").read_text())
        draws = parse(rows if isinstance(rows, list) else rows.get("draws", []))
        if not draws:
            continue
        # Older rows may lack the winners field: a next-jackpot that falls by more than half also means it was won.
        for i, d in enumerate(draws[:-1]):
            if not d["won"] and d["next"] and draws[i + 1]["next"] and d["next"] < 0.5 * draws[i + 1]["next"]:
                d["won"] = True
                d["jackpot"] = d["jackpot"] or draws[i + 1]["next"]
        latest = draws[0]
        run = next((d["date"] for d in draws if d["won"]), "before " + draws[-1]["date"])
        page = PAGES[name]
        for level, label in ((1e9, "$1 billion"), (5e8, "$500 million")):
            if latest["next"] >= level:
                extra = " Check whether this is a record before pitching." if level >= 1e9 else ""
                found.append((f"[press alert] {name} jackpot passed {label} (run since {run})",
                              f"The next {name} jackpot is about **{fmt(latest['next'])}** (after the {latest['date']} drawing).{extra}\n\n"
                              f"Time to pitch journalists: tell Claude \"it's time to send\" for fresh, personalized drafts.\nData page: {page}"))
                break  # one level per check: the $1B alert covers $500M
        if latest["won"] and latest["jackpot"] >= 3e8:
            found.append((f"[press alert] {name} jackpot of {fmt(latest['jackpot'])} won on {latest['date']}",
                          f"The {latest['date']} {name} drawing had a jackpot winner ({fmt(latest['jackpot'])}). The day after a big win brings "
                          f"follow-up stories: a good moment to pitch.\nData page: {page}"))
    md = today.strftime("%m-%d")
    if md == "12-20":
        found.append((f"[press alert] Year-end lottery roundups {today.year}",
                      "Year-end roundups (most drawn numbers of the year, biggest jackpots) are being written: a good moment to pitch the frequency pages."))
    if md == "01-02":
        found.append((f"[press alert] Year-start lottery stories {today.year}",
                      "Year-start stories (numbers to watch, last year's statistics) are being written: a good moment to pitch the frequency pages."))
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    for title, body in alerts(Path(args.data), datetime.now(timezone.utc)):
        if args.dry_run:
            print("WOULD OPEN:", title)
            continue
        existing = subprocess.run(["gh", "issue", "list", "-R", args.repo, "--state", "all", "--search", f'"{title}" in:title',
                                   "--json", "title", "-q", ".[].title"], capture_output=True, text=True, check=True).stdout
        if title in existing.splitlines():
            print("already alerted:", title)
            continue
        subprocess.run(["gh", "issue", "create", "-R", args.repo, "--title", title, "--body", f"@{OWNER} {body}"], check=True)
        print("opened:", title)


if __name__ == "__main__":
    main()
