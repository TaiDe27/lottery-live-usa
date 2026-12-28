"""Loads Lotto-Live-Data configs + scraped results into the site model used by the templates."""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from .interpreter import make_drawings

CDN_PREFIX = "https://cdn.jsdelivr.net/gh/TaiDe27/Lotto-Live-Data@main/"
TYPE_ORDER = {"multiStateJackpot": 0, "inStateJackpot": 1, "dailyNumbers": 2, "dailyDerby": 3, "other": 4}
# Matching kinds the browser-side checker (static/js/site.js) implements; anything else links to the app.
CHECKER_KINDS = {"combinationMatch", "positionalDigits", "positionalDigitsWithAddOn", "membershipPick", "bullseyeMatch"}
# Same per-game quirks as the app's `Game` computed properties (LottoTracker/Models/Game.swift).
SPECIAL_POOL_PRINTED_FIRST = {"2by2"}
SPECIAL_COLOR_BY_ID = {"millionaire-for-life": "green", "lotto-america": "blue", "il-lotto": "orange"}
TZ_ABBR = {"America/New_York": "ET", "America/Chicago": "CT", "America/Denver": "MT", "America/Phoenix": "MST",
           "America/Los_Angeles": "PT", "America/Puerto_Rico": "AST"}
# Upstream scraper bugs corrected on the website only (fix at the source in Lotto-Live-Data, then remove):
# ga-fantasy5's galottery.com feed reports money in cents (12500000 = $125,000).
MONEY_SCALE = {"ga-fantasy5": Decimal("0.01")}
MONEY_FIELDS = ("jackpot", "cashValue", "nextJackpot", "nextCashValue")
US_ZONES = [("Eastern (ET)", "America/New_York"), ("Central (CT)", "America/Chicago"), ("Mountain (MT)", "America/Denver"),
            ("Arizona (MST)", "America/Phoenix"), ("Pacific (PT)", "America/Los_Angeles"),
            ("Alaska (AKT)", "America/Anchorage"), ("Hawaii (HT)", "Pacific/Honolulu")]


def slugify(text: str) -> str:
    # "CA$H 5" -> cash-5, "Pega 2 (Día)" -> pega-2-dia: accents are dropped and $ read as s, not cut out.
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", "").replace("$", "s")).strip("-")


def legacy_slugify(text: str) -> str:
    """The slug rule before 2026-12-28 (it cut out $ and accented letters): its URLs now redirect to the new ones."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", "")).strip("-")


def format_money(amount) -> str | None:
    if amount is None:
        return None
    value = Decimal(amount)
    if value >= 1_000_000_000:
        return f"${(value / 1_000_000_000).normalize():f} Billion"
    if value >= 1_000_000:
        return f"${float(value / 1_000_000):,.2f}".rstrip("0").rstrip(".") + " Million"
    if value == value.to_integral_value():
        return f"${int(value):,}"
    return f"${value:,.2f}"


def format_odds(odds: str | None) -> str | None:
    if not odds:
        return None
    text = odds.strip()
    # Configs write odds as "1,000", "1 in 1,000" or "1:1,000"; show them all as "1 in 1,000".
    m = re.match(r"^1\s*(?:in|:)\s*(.+)$", text, re.I)
    if m:
        text = m.group(1).strip()
    if text[:1].isdigit():
        number = text.replace(",", "")
        try:
            value = float(number)
            text = f"{value:,.2f}".rstrip("0").rstrip(".")
        except ValueError:
            pass
        return f"1 in {text}"
    return text


class Site:
    def __init__(self, data_dir: Path, states_file: Path, now: datetime | None = None, history_limit: int = 100):
        self.now = now or datetime.now(timezone.utc)
        self.data_dir = data_dir
        state_meta = {s["code"]: s for s in json.loads(states_file.read_text())}
        self.states: list[dict] = []
        self.games: dict[str, dict] = {}
        config_paths = sorted(data_dir.glob("data/*/config.json"))
        configs = [(p.parent.name, json.loads(p.read_text())) for p in config_paths]
        game_states: dict[str, list[str]] = {}
        # Per-state price of each game: a state's config may override the shared definition (Idaho and
        # Montana sell Powerball at $3 with Power Play included).
        state_prices: dict[str, dict[str, tuple]] = {}
        for _, cfg in configs:
            for g in cfg["games"]:
                game_states.setdefault(g["id"], []).append(cfg["stateCode"])
                pick = g.get("pickRule") or {}
                state_prices.setdefault(g["id"], {})[cfg["stateCode"]] = (pick.get("price"), pick.get("priceIncludes"))
        slug_by_code = {cfg["stateCode"]: slug for slug, cfg in configs}

        # A state whose config points a shared game at its own per-draw prize file (California pays
        # Powerball and Mega Millions pari-mutuel) is kept as that state's variant, never the national definition.
        variants: dict[str, list] = {}
        for slug, cfg in configs:
            code = cfg["stateCode"]
            meta = state_meta.get(code, {})
            state = {"code": code, "slug": slug, "name": meta.get("name", code),
                     "tz": meta.get("timezoneIdentifier"), "game_ids": []}
            self.states.append(state)
            for raw in cfg["games"]:
                gid = raw["id"]
                state["game_ids"].append(gid)
                own = raw.get("drawPrizesPath")
                if own and not own.rstrip("/").endswith("/" + gid):
                    variants.setdefault(gid, []).append((code, raw))
                    continue
                if gid in self.games:
                    continue
                game = self._build_game(raw, game_states[gid], slug_by_code, history_limit)
                if game:
                    self.games[gid] = game
        for gid, items in variants.items():
            if gid not in self.games:  # only state variants exist: build it from the first one
                game = self._build_game(items[0][1], game_states[gid], slug_by_code, history_limit)
                if game:
                    self.games[gid] = game
            game = self.games.get(gid)
            if not game:
                continue
            game["state_prizes"] = []
            for code, raw in items:
                dp = self._read_prizes(self.data_dir / raw["drawPrizesPath"])
                if dp:
                    game["state_prizes"].append({"state_code": code, "payout": raw.get("payoutTable") or [],
                                                 "note": raw.get("payoutNote"), "draw_prizes": dp})
        for state in self.states:
            state["game_ids"] = [g for g in state["game_ids"] if g in self.games]
            state["game_ids"].sort(key=lambda g: (TYPE_ORDER.get(self.games[g]["type"], 9), self.games[g]["name"]))
        self.states.sort(key=lambda s: s["name"])
        self.state_by_code = {s["code"]: s for s in self.states}
        for game in self.games.values():
            game["states"] = sorted((self.state_by_code[c] for c in game["state_codes"] if c in self.state_by_code),
                                    key=lambda s: s["name"])
            home = self.state_by_code.get(game["home_state_code"]) if game["home_state_code"] else None
            game["home_state"] = home
            # The most common (price, priceIncludes) is the national price; other states are listed separately.
            prices = state_prices.get(game["id"], {})
            common = Counter(prices.values()).most_common(1)
            national = common[0][0] if common else (None, None)
            game["national_price"] = float(national[0]) if national[0] is not None else None
            game["price_includes"] = national[1]
            game["state_prices"] = {code: {"price": float(pr) if pr is not None else None, "includes": inc}
                                    for code, (pr, inc) in sorted(prices.items()) if (pr, inc) != national}
            # "Texas Two Step" already names its state; prefixing it again gave "Texas Texas Two Step".
            named = home and game["name"].lower().startswith(home["name"].lower() + " ")
            game["display_name"] = game["name"] if game["is_multistate"] or not home or named else f"{home['name']} {game['name']}"
            # Maine / New Hampshire / Vermont share the Tri-State Lottery's games (listed under Maine).
            if set(game["state_codes"]) == {"ME", "NH", "VT"} and not game["name"].lower().startswith("tri-state"):
                game["display_name"] = f"Tri-State {game['name']}"

    # MARK: - Game assembly

    def _build_game(self, raw: dict, state_codes: list[str], slug_by_code: dict, history_limit: int) -> dict | None:
        rule = raw["liveMapping"]
        rel = rule["sourceURL"].replace(CDN_PREFIX, "")
        source = self.data_dir / rel
        if not source.exists():
            return None
        try:
            entries = json.loads(source.read_text())
        except json.JSONDecodeError:
            return None
        drawings = make_drawings(entries if isinstance(entries, list) else [], rule)
        drawings = self._with_archive(source.parent / "archive", rule, drawings)[:history_limit]
        if not drawings:
            return None
        # One game holding several sessions (e.g. Michigan Daily 3: midday + evening in one feed, told apart by
        # anchorHourBySession) has several draw times; one schedule time would move every session onto it.
        tzid, sched = rule["drawDate"]["timeZoneIdentifier"], raw.get("drawSchedule")
        if schedule_time(sched) and not (rule["drawDate"].get("anchorHourBySession") and not rule.get("sessionFilter")):
            drawings = with_schedule_time(drawings, sched, tzid)
        else:
            # Several times named (e.g. "Daily 12:27 PM / 7:56 PM ET" on each session's game): snap to the nearest.
            drawings = snap_to_schedule(drawings, sched, tzid)
        scale = MONEY_SCALE.get(raw["id"])
        if scale:
            for d in drawings:
                for key in MONEY_FIELDS:
                    if d.get(key) is not None:
                        d[key] = d[key] * scale
        is_multistate = rel.startswith("data/multistate/")
        home_code = None if is_multistate else (raw.get("stateCodes") or state_codes)[0]
        if home_code not in slug_by_code and not is_multistate:
            home_code = state_codes[0]
        slug = slugify(raw["name"])
        path = f"/{slug}/" if is_multistate else f"/{slug_by_code[home_code]}/{slug}/"
        old_slug = legacy_slugify(raw["name"])
        old_path = None if old_slug == slug else (f"/{old_slug}/" if is_multistate else f"/{slug_by_code[home_code]}/{old_slug}/")
        pick = raw.get("pickRule")
        kind = (raw.get("matchRule") or {}).get("kind") or ("teamMatch" if rule["shape"] == "teamPick" else "combinationMatch")
        tz = rule["drawDate"]["timeZoneIdentifier"]
        game = {
            "id": raw["id"], "name": raw["name"], "slug": slug, "path": path, "old_path": old_path, "type": raw["type"],
            "is_multistate": is_multistate or len(set(state_codes)) > 1,
            "home_state_code": home_code, "state_codes": sorted(set(state_codes)),
            "shape": rule["shape"], "pick": pick, "match_kind": kind, "match_rule": raw.get("matchRule"),
            # Display-only price for games with no pickRule (Powerball Xs & Os, NE MyDaY, MI Poker Lotto).
            "ticket_price": raw.get("ticketPrice"),
            "payout": raw.get("payoutTable") or [], "draw_schedule": raw.get("drawSchedule") or "",
            "jackpot_description": raw.get("jackpotDescription"), "overall_odds": raw.get("overallOddsText"),
            "power_play": raw.get("powerPlay"), "multiplier_label": raw.get("multiplierLabel"),
            "tz": tz, "tz_abbr": TZ_ABBR.get(tz, ""),
            "drawings": drawings, "latest": drawings[0],
            # Yearly archives next to latest.json (Lotto-Live-Data scripts/archive_draws.py): read for the year pages.
            "archive_dir": source.parent / "archive", "live_rule": rule,
            "special_first": raw["id"] in SPECIAL_POOL_PRINTED_FIRST,
            "special_color": self._special_color(raw),
            # Needs a payout table to decide wins; digit games without a positional rule can't be checked.
            "checker_supported": kind in CHECKER_KINDS and bool(pick) and (bool(raw.get("payoutTable")) or kind == "membershipPick")
            and not (kind == "combinationMatch" and pick and pick.get("mainMustBeUnique") is False),
            "quickpick_supported": bool(pick) and kind not in {"cardMatch", "dateFieldsMatch", "caribbeanNumbersMatch"},
        }
        game["upcoming"] = self._upcoming_draws(game)
        # A game holding several sessions (Michigan Daily 3: midday + evening) lists every time it is drawn.
        recent_times = sorted({d["drawDate"].astimezone(ZoneInfo(tz)).time() for d in drawings[:14]})
        game["draw_time_local"] = " and ".join(t.strftime("%-I:%M %p") for t in recent_times) if len(recent_times) in (2, 3) \
            else drawings[0]["drawDate"].strftime("%-I:%M %p")
        game["draw_days"] = self._draw_days(drawings)
        game["jackpot"] = self._current_jackpot(game)
        game["fixed_top_prize"] = self._fixed_top_prize(game)
        game["draw_prizes"] = self._draw_prizes(raw["id"], drawings)
        game["payout_rows"] = self._payout_rows(game)
        game["stats"] = self._stats(game)
        return game

    @staticmethod
    def _with_archive(folder: Path, rule: dict, drawings: list[dict]) -> list[dict]:
        """latest.json's draws plus any other draws in the game's last two yearly archive files, newest first.
        Lotto-Live-Data's official-results workflow keeps some games' archives current from official bulk data even
        when their scrapers are not running; those draws carry numbers but no jackpot figures. For a draw in both,
        latest.json's copy wins (it has the jackpot data)."""
        if not folder.exists():
            return drawings
        entries = []
        for f in sorted(folder.glob("*.json"), reverse=True)[:2]:
            try:
                entries += json.loads(f.read_text())
            except json.JSONDecodeError:
                continue
        # Each archive file is newest first and the files are read newest year first, as make_drawings expects.
        merged = {d["drawDate"]: d for d in make_drawings(entries, rule)}
        merged.update({d["drawDate"]: d for d in drawings})
        return sorted(merged.values(), key=lambda d: d["drawDate"], reverse=True)

    @staticmethod
    def _special_color(raw: dict) -> str:
        name = (raw.get("pickRule") or {}).get("specialName") or ""
        if "Mega" in name:
            return "gold"
        return SPECIAL_COLOR_BY_ID.get(raw["id"], "red")

    @staticmethod
    def _draw_days(drawings: list[dict]) -> list[str]:
        recent = drawings[:40]
        days = sorted({d["drawDate"].weekday() for d in recent})
        names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        if len(days) == 7:
            return ["Daily"]
        return [names[d] for d in days]

    def _upcoming_draws(self, game: dict, count: int = 12) -> list[datetime]:
        """Next draw times, inferred from the weekdays + local time of the most recent real draws."""
        drawings = game["drawings"]
        latest = drawings[0]["drawDate"]
        weekdays = {d["drawDate"].weekday() for d in drawings[:40]}
        tz = ZoneInfo(game["tz"])
        hits: list[datetime] = []
        explicit = drawings[0].get("nextDrawDate")
        if explicit and explicit > self.now:
            hits.append(explicit)
        day = max(latest, self.now.astimezone(tz)).date()
        for _ in range(60):
            if len(hits) >= count:
                break
            if day.weekday() in weekdays:
                candidate = datetime(day.year, day.month, day.day, latest.hour, latest.minute, tzinfo=tz)
                if candidate > self.now and candidate > latest and all(abs((candidate - h).total_seconds()) > 60 for h in hits):
                    hits.append(candidate)
            day += timedelta(days=1)
        return sorted(hits)[:count]

    @staticmethod
    def _current_jackpot(game: dict) -> dict | None:
        latest = game["latest"]
        amount = latest.get("nextJackpot") or latest.get("jackpot")
        if not amount or amount <= 0:
            return None
        cash = latest.get("nextCashValue") if latest.get("nextJackpot") else latest.get("cashValue")
        return {"amount": amount, "text": format_money(amount), "cash_text": format_money(cash) if cash else None}

    @staticmethod
    def _fixed_top_prize(game: dict):
        # A game whose top tier is a jackpot has no fixed top prize: without a current jackpot amount, show none
        # rather than the largest fixed prize (Powerball's $1 million second prize is not its top prize).
        if any(t.get("isJackpotTier") for t in game["payout"]):
            return None
        prizes = [Decimal(str(t["basePrize"])) for t in game["payout"] if t.get("basePrize") is not None]
        straight = next((t for t in game["payout"] if t.get("tierKey") == "straight" and t.get("basePrize")), None)
        if straight:
            return format_money(Decimal(str(straight["basePrize"])))
        return format_money(max(prizes)) if prizes else None

    def _draw_prizes(self, game_id: str, drawings: list[dict]) -> dict:
        """Actual prize per tier for each draw, from Lotto-Live-Data data/prizes/<gameId>/<year>.json
        (scripts/update_prizes.py: official per-draw data for games whose prizes change every draw).
        Returns {"YYYY-MM-DD": {tierKey: {"prize": float|None, "winners": int|None}}}."""
        out = self._read_prizes(self.data_dir / "data" / "prizes" / game_id)
        for d in drawings:
            d["prizes"] = out.get(d["drawDate"].strftime("%Y-%m-%d"))
        return out

    @staticmethod
    def _read_prizes(folder: Path) -> dict:
        out: dict = {}
        if folder.exists():
            for f in sorted(folder.glob("*.json")):
                try:
                    for row in json.loads(f.read_text()):
                        out[row["date"]] = row.get("tiers") or {}
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue
        return out

    @staticmethod
    def _recent_prize(game: dict, key: str, n: int = 10) -> dict | None:
        """Latest / average / low / high actual prize of one tier over the newest n draws that paid it,
        read from the per-draw prize data itself (it can be newer than the draws the site has)."""
        vals = []
        for date in sorted(game.get("draw_prizes") or {}, reverse=True):
            v = game["draw_prizes"][date].get(key) or {}
            if v.get("prize") is not None and v.get("winners") != 0:  # skip draws nobody won this tier
                vals.append(v["prize"])
            if len(vals) == n:
                break
        if not vals:
            return None
        return {"latest": vals[0], "avg": sum(vals) / len(vals), "min": min(vals), "max": max(vals), "n": len(vals)}

    @staticmethod
    def _payout_rows(game: dict) -> list[dict]:
        rows = []
        for t in game["payout"]:
            if t.get("isJackpotTier"):
                prize = game["jackpot"]["text"] if game.get("jackpot") else "Jackpot"
            elif t.get("basePrize") is not None:
                prize = format_money(Decimal(str(t["basePrize"])))
            else:
                recent = Site._recent_prize(game, str(t.get("tierKey")))
                prize = f"Varies (last draw {format_money(Decimal(str(round(recent['latest'], 2))))})" if recent else "Varies"
            if t.get("cashOption"):  # prizes paid "a year for life" also list their lump-sum cash option
                prize = f"{prize} a year for life, or {format_money(Decimal(str(t['cashOption'])))} cash"
            if t.get("isJackpotTier"):
                kind = "Jackpot"
            elif t.get("basePrize") is None or t.get("pariMutuel"):
                kind = "Changes every draw"
            else:
                kind = "Fixed"
            rows.append({"label": t.get("label") or t.get("tierKey"), "prize": prize, "odds": format_odds(t.get("odds")),
                         "jackpot": bool(t.get("isJackpotTier")), "kind": kind, "shared_when": t.get("sharedWhen")})
        return rows

    @staticmethod
    def _stats(game: dict) -> dict | None:
        """Hot/cold frequency over the stored draws. Purely historical — never a prediction."""
        pick = game["pick"]
        if game["shape"] != "numeric" or not pick or game["match_kind"] in {"dateFieldsMatch", "caribbeanNumbersMatch"}:
            return None
        drawings = game["drawings"]
        if len(drawings) < 10:
            return None

        def pool_stats(lo, hi, get):
            freq, last = Counter(), {}
            for index, d in enumerate(drawings):
                for n in get(d):
                    freq[n] += 1
                    last.setdefault(n, index)
            rows = [{"n": n, "count": freq.get(n, 0), "ago": last.get(n)} for n in range(lo, hi + 1)]
            ranked = sorted(rows, key=lambda r: (-r["count"], r["n"]))
            return {"rows": rows, "hot": ranked[:5], "cold": sorted(rows, key=lambda r: (r["count"], r["n"]))[:5],
                    "overdue": sorted(rows, key=lambda r: (-(r["ago"] if r["ago"] is not None else 10**6), r["n"]))[:5],
                    "max": max(r["count"] for r in rows) or 1}

        result = {"draws": len(drawings), "main_label": "Digits" if not pick.get("mainMustBeUnique", True) else "Main numbers",
                  "main": pool_stats(pick["mainRangeLower"], pick["mainRangeUpper"], lambda d: d["mainNumbers"])}
        if pick.get("specialCount") and pick.get("specialRangeLower") is not None:
            result["special_label"] = pick.get("specialName") or "Special ball"
            result["special"] = pool_stats(pick["specialRangeLower"], pick["specialRangeUpper"], lambda d: d["specialNumbers"])
        return result

    # MARK: - Queries

    def state_games(self, state: dict) -> list[dict]:
        return [self.games[g] for g in state["game_ids"]]

    def multistate_games(self) -> list[dict]:
        games = [g for g in self.games.values() if g["path"].count("/") == 2]
        return sorted(games, key=lambda g: (-len(g["state_codes"]), g["name"]))

    def jackpot_ranking(self) -> list[dict]:
        games = [g for g in self.games.values() if g["jackpot"] and g["type"] in ("multiStateJackpot", "inStateJackpot")
                 and g["match_kind"] != "membershipPick"]
        return sorted(games, key=lambda g: -g["jackpot"]["amount"])

    def last_updated(self) -> datetime | None:
        dates = [g["latest"]["drawDate"] for g in self.games.values()]
        return max(dates) if dates else None


# MARK: - Draw time from the published schedule

SCHEDULE_ZONES = {"ET": "America/New_York", "EASTERN": "America/New_York", "CT": "America/Chicago", "CENTRAL": "America/Chicago",
                  "MT": "America/Denver", "MOUNTAIN": "America/Denver", "PT": "America/Los_Angeles", "PACIFIC": "America/Los_Angeles"}


def schedule_time(text: str | None) -> tuple[int, int, str | None] | None:
    """The one draw time in a config's drawSchedule text ("Daily 13:58 ET", "Daily ~9:50 PM ET"), with its zone if
    named. None when the text names no time or several different times (multi-session or multi-zone wording)."""
    if not text:
        return None
    times = set()
    for h, m, ap in re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M\b", text, re.I):
        times.add((int(h) % 12 + (12 if ap.upper() == "P" else 0), int(m or 0)))
    for h, m in re.findall(r"\b([01]?\d|2[0-3]):(\d\d)\b(?!\s*[AP]\.?M)", text, re.I):
        times.add((int(h), int(m)))
    if len(times) != 1:
        return None
    zones = {SCHEDULE_ZONES[z.upper()] for z in re.findall(r"\b(ET|CT|MT|PT|Eastern|Central|Mountain|Pacific)\b", text, re.I)}
    (h, m), = times
    return h, m, (zones.pop() if len(zones) == 1 else None)


def schedule_times(text: str | None) -> tuple[list[tuple[int, int]], str | None]:
    """Every time named in a drawSchedule text, and its zone if exactly one is named."""
    if not text:
        return [], None
    times = {(int(h) % 12 + (12 if ap.upper() == "P" else 0), int(m or 0))
             for h, m, ap in re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M\b", text, re.I)}
    times |= {(int(h), int(m)) for h, m in re.findall(r"\b([01]?\d|2[0-3]):(\d\d)\b(?!\s*[AP]\.?M)", text, re.I)}
    zones = {SCHEDULE_ZONES[z.upper()] for z in re.findall(r"\b(ET|CT|MT|PT|Eastern|Central|Mountain|Pacific)\b", text, re.I)}
    return sorted(times), (zones.pop() if len(zones) == 1 else None)


def snap_to_schedule(drawings: list[dict], schedule: str | None, tz_name: str, within_min: int = 120) -> list[dict]:
    """For one game that holds several sessions (its draws carry per-session anchor hours), move each draw to the
    nearest time the schedule names, if one is within two hours: 13:00 -> 12:59, 19:00 -> 7:29 PM for Michigan."""
    times, zone = schedule_times(schedule)
    if not times:
        return drawings
    tz = ZoneInfo(tz_name)
    for d in drawings:
        local = d["drawDate"].astimezone(tz)
        day = local.date()
        best = None
        for h, m in times:
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=ZoneInfo(zone) if zone else tz).astimezone(tz)
            gap = abs((t - local).total_seconds()) / 60
            if t.date() == day and gap <= within_min and (best is None or gap < best[0]):
                best = (gap, t)
        if best:
            d["drawDate"] = best[1]
    return drawings


def with_schedule_time(drawings: list[dict], schedule: str | None, tz_name: str) -> list[dict]:
    """The scrapers' drawDate carries an anchor hour that only fixes the calendar date (often 12:00 or 19:00); the
    real draw time is the one in the game's published schedule. Keep each draw's date, use the schedule's time."""
    st = schedule_time(schedule)
    if not st:
        return drawings
    h, m, zone = st
    tz = ZoneInfo(tz_name)
    for d in drawings:
        day = d["drawDate"].astimezone(tz).date()
        t = datetime(day.year, day.month, day.day, h, m, tzinfo=ZoneInfo(zone) if zone else tz).astimezone(tz)
        if t.date() == day:
            d["drawDate"] = t
    return drawings

