#!/usr/bin/env python3
"""Generates the static Lottery Live USA site from a Lotto-Live-Data checkout.

Usage: python3 build.py --data ../Lotto-Live-Data --out _site [--site-url https://example.com]
"""
from __future__ import annotations

import argparse
import subprocess
import json
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from lotto import faq as faqs
from lotto.draws import all_day_pages, day_links
from lotto.jackpot import TAX_PAGE_GAMES, jackpot_alerts, jackpot_result, tax_page
from lotto.flagship import DATASET_COPIES, FREQUENCY_PAGES, dataset_ld, frequency_faq, frequency_report, pick3_faq, pick3_report
from lotto.content import bet_type_canonicals, title_numbers, state_head, pick_alias, alias_name, desc_name, state_short, fit_title, type_hubs, type_hub_faq, CLAIM_DATA, claim_for, claim_rows, box_hub, box_hub_faq, cashpop_hubs, time_hubs, time_hub_faq, enrich, hub_faq, latest_by_state, next_draws, recent_results, state_extra_faq, year_faq, year_page, money2, num, one_in, pct, years_text
from lotto.model import US_ZONES, Site, format_money

ROOT = Path(__file__).parent
APP_STORE_URL = "https://apps.apple.com/us/app/lotto-results-and-scanner/id6827471850"
PRIVACY_URL = "https://taide27.github.io/Lotto-Privacy/"
TERMS_URL = "https://taide27.github.io/Lotto-Terms/"
SHOW_TYPE_HUBS = False
DEFAULT_SITE_URL = "https://taide27.github.io/lottery-live-usa"
DEFAULT_API_URL = "https://0q5fratrp6.execute-api.ap-southeast-2.amazonaws.com"
SUPPORT_EMAIL = "tktksupport@gmail.com"
PRICES = {"gold": {"month": 4.95, "year": 44.55}, "platinum": {"month": 7.95, "year": 71.55}}


def prize_floors(game: dict, k: int) -> dict | None:
    """Prize for matching exactly t main numbers and no special ball, for t = 1..k, read from the
    game's payout table. None when the game has no payout data at all (shown as "Prize table
    unavailable"); "$0" only when the table exists and has no prize for that tier."""
    if not game["payout"]:
        return None
    tiers = {t.get("tierKey"): t for t in game["payout"]}
    # Many games' payout data lists only the top tier(s). A missing tier only proves "$0" when the table
    # also lists a tier with that many or fewer main numbers (so it really goes that low); otherwise it's unknown.
    lowest_listed = min((int(re.match(r"\d+", str(key)).group()) for key in tiers if re.match(r"\d+", str(key))), default=k + 1)
    floors = {}
    for t in range(1, k + 1):
        tier = next((tiers[key] for key in (str(t), f"{t}+0", f"{t}of{k}") if key in tiers), None)
        if tier is None:
            floors[t] = "$0" if lowest_listed <= t else "Prize table unavailable"
        elif tier.get("isJackpotTier"):
            floors[t] = "Jackpot"
        elif tier.get("basePrize") is not None:
            floors[t] = format_money(Decimal(str(tier["basePrize"]))) if Decimal(str(tier["basePrize"])) > 0 else "$0"
        else:
            floors[t] = "Varies"
    return floors


# 7-number games aren't in the US data, so the lotto wheel offers a Lotto Max preset (Canada, 7/52 since
# April 14, 2026: $6 for 4 lines) and a generic Pick 7 whose number range and price the user sets.
# Neither has draw history, so filters that use past draws are hidden for them.
PICK7_GAMES = [
    {"id": "lotto-max", "name": "Lotto Max · 7/52", "group": "Canada", "tag": "CANADA · Lotto Max · 7/52",
     "k": 7, "lo": 1, "hi": 52, "special": None, "specialName": None, "price": 1.5, "priceRule": "lottomax",
     "path": None, "history": [], "editableRange": True,
     "floors": {3: "Free Play", 4: "$20", 5: "Share of prize pool", 6: "Share of prize pool", 7: "Jackpot"},
     "note": "Lotto Max prizes: 3 numbers = Free Play, 3 + Bonus = $20, 4 numbers = $20, 4 + Bonus, 5 and 6 numbers "
             "share prize pools, 7 numbers = jackpot. Lines are sold 4 for $6, so the cost rounds up to a whole set of 4."},
    {"id": "pick-7", "name": "Pick 7 (any 7-number game)", "group": "Pick 7", "tag": None,
     "k": 7, "lo": 1, "hi": 52, "special": None, "specialName": None, "price": 1.0, "editablePrice": True,
     "path": None, "history": [], "editableRange": True, "floorText": "Depends on the game",
     "note": "Set your game's number range and price per line."},
]

# Keno: 20 of 80 numbers are drawn; prizes and ticket prices differ by state.
KENO_GAMES = [
    {"id": f"keno-{k}", "name": f"{k}-spot Keno", "group": "Keno", "kind": "keno", "k": k, "lo": 1, "hi": 80,
     "special": None, "specialName": None, "price": 1.0, "editablePrice": True, "path": None, "history": [],
     "floorText": "Varies by state — check your state's prize table"}
    for k in (8, 9, 10)
]


def draw_stats(game: dict) -> dict | None:
    """Every stored draw (newest first) for the pick-your-numbers stats on the wheel pages: hot/cold,
    draws since last seen, balance and the stats cards are all computed in the browser from this."""
    drawings = game["drawings"]
    if not drawings:
        return None
    return {"main": [d["mainNumbers"] for d in drawings], "special": [d["specialNumbers"] for d in drawings],
            "dates": [d["drawDate"].strftime("%b %-d") for d in drawings],
            "through": drawings[0]["drawDate"].strftime("%b %-d, %Y")}


def backtest_prizes(game: dict) -> dict:
    """Base prize per payout tier for the wheel backtest: {"4+1": 50000, "3": 7, "5+1": "Jackpot", ...};
    None when the table names a tier without a fixed amount (pari-mutuel or unknown)."""
    out = {}
    for t in game["payout"] or []:
        key = str(t.get("tierKey") or "")
        if not re.fullmatch(r"\d+(\+\d+)?", key):
            continue
        if t.get("isJackpotTier"):
            out[key] = "Jackpot"
        elif t.get("basePrize") is not None:
            out[key] = float(t["basePrize"])
        else:
            out[key] = None
    return out


def digit_prizes(game: dict) -> dict:
    """Straight and box prizes for the Pick 2-5 wheel backtest: {"straight": 500, "box6way": 80, ...}."""
    out = {}
    for t in game["payout"] or []:
        key = str(t.get("tierKey") or "")
        if (key == "straight" or re.fullmatch(r"box\d+way", key)) and t.get("basePrize") is not None:
            out[key] = float(t["basePrize"])
    return out


def keno_stat_sources(site: Site) -> list:
    """Keno-style games with draw data (numbers 1-80). Keno wheels aren't tied to a state, so the stats
    panel lets the user pick whose draws to look at; the one with the most draws comes first."""
    out = []
    for g in site.games.values():
        p = g["pick"]
        if p and p.get("mainRangeLower") == 1 and p.get("mainRangeUpper") == 80 and len(g["drawings"]) >= 10:
            out.append({"id": g["id"], "name": g["display_name"], "stats": draw_stats(g)})
    return sorted(out, key=lambda x: (-len(x["stats"]["main"]), x["name"]))


def wheel_games(site: Site) -> dict:
    """Games the wheel tools support: unique-number lotto games, positional digit games and Keno."""
    lotto, digits = [], []
    featured = ["powerball", "mega-millions", "lotto-america", "millionaire-for-life", "powerball-double-play", "2by2"]
    rank = lambda g: (not g["is_multistate"], featured.index(g["id"]) if g["id"] in featured else 99, g["display_name"])
    for g in sorted(site.games.values(), key=rank):
        p = g["pick"]
        if not p or g["shape"] != "numeric":
            continue
        group = "Multi-state" if g["is_multistate"] else (g["home_state"] or {}).get("name", "")
        price = g.get("national_price") if g.get("national_price") is not None else float(p.get("price") or 0)
        base = {"id": g["id"], "name": g["display_name"], "group": group, "price": price, "path": g["path"]}
        if p.get("mainMustBeUnique", True) and g["match_kind"] in ("combinationMatch", "bullseyeMatch") and 4 <= p["mainCount"] <= 7:
            lotto.append({**base, "k": p["mainCount"], "lo": p["mainRangeLower"], "hi": p["mainRangeUpper"],
                          # National price note (e.g. Mega Millions' built-in multiplier) and per-state prices
                          # (Idaho and Montana sell Powerball at $3 with Power Play included).
                          "priceIncludes": g.get("price_includes"), "statePrices": g.get("state_prices") or {},
                          "states": [[st["code"], st["name"]] for st in g["states"]],
                          "special": [p["specialRangeLower"], p["specialRangeUpper"]] if p.get("specialCount") and p.get("specialRangeLower") is not None else None,
                          "specialName": p.get("specialName"), "floors": prize_floors(g, p["mainCount"]),
                          "history": [d["mainNumbers"] for d in g["drawings"][:30]], "stats": draw_stats(g),
                          "prizes": backtest_prizes(g)})
        elif not p.get("mainMustBeUnique", True) and g["match_kind"].startswith("positionalDigits") and 2 <= p["mainCount"] <= 5 \
                and p["mainRangeLower"] == 0 and p["mainRangeUpper"] == 9:
            digits.append({**base, "digits": p["mainCount"], "history": [d["mainNumbers"] for d in g["drawings"][:30]],
                           "stats": draw_stats(g), "prizes": digit_prizes(g)})
    return {"lotto": lotto + PICK7_GAMES, "digits": digits, "keno": KENO_GAMES}


def wheel_counts() -> dict:
    """Line count of every abbreviated table, {k: {pool: {"t-m": lines}}}, read from the API's table file
    at build time, so the Budget Wheel Finder needs no API call to list options."""
    tables = json.loads((ROOT / "backend" / "src" / "api" / "wheels-data.json").read_text())
    return {k: {v: {g: len(lines) for g, lines in gs.items()} for v, gs in vs.items()} for k, vs in tables.items()}


def usable_table_count(site: Site) -> int:
    """Abbreviated tables a Platinum member can use: pools up to 56 numbers, or a game's whole number field."""
    tables = json.loads((ROOT / "backend" / "src" / "api" / "wheels-data.json").read_text())
    fields = {}
    for g in wheel_games(site)["lotto"] + KENO_GAMES:
        fields.setdefault(str(g["k"]), set()).add(g["hi"] - g["lo"] + 1)
    return sum(len(gs) for k, vs in tables.items() for v, gs in vs.items() if int(v) <= 56 or int(v) in fields.get(k, set()))


def prize_value(text) -> float | None:
    """Dollar amount of a minimum-prize text ("$7", "$1,000", "$1 Million"); None when it isn't a fixed amount."""
    m = re.fullmatch(r"\$([\d,.]+)( Million)?", str(text or "").strip())
    return float(m.group(1).replace(",", "")) * (1e6 if m.group(2) else 1) if m else None


def prize_spreads(games: list) -> dict:
    """What all the lines of each abbreviated table win together when exactly m of the drawn numbers are in the
    pool, for each distinct prize table among `games`: {"spreads": {id: {"v-g": [min, avg, max, maxText, top]}},
    "ids": {game id: id}}. Read from data/wheel-stats.json (build_wheel_stats.py): cumulative match vectors C_t,
    so a draw's total is sum_t C_t (p_t - p_{t-1}) for prizes p_t that never fall. avg leaves out draws where a
    line matches all k numbers (top = their share); a prize that isn't a fixed amount counts as nothing extra,
    and maxText names it when the best draws reach it. Tables added later have no entry (the finder then shows
    the minimum prize)."""
    path = ROOT / "data" / "wheel-stats.json"
    if not path.exists():
        return {"spreads": {}, "ids": {}}
    stats = json.loads(path.read_text())
    spreads, ids, by_vec = {}, {}, {}
    for g in games:
        k, floors = g["k"], g.get("floors")
        if g.get("kind") == "keno" or not floors or str(k) not in stats:
            continue
        vec = tuple(floors.get(t) or "$0" for t in range(1, k + 1))
        key = (k, vec)
        if key not in by_vec:
            p, unknown = [0.0], []
            for t, text in enumerate(vec, 1):
                val = prize_value(text)
                if val is None:
                    unknown.append(t)
                p.append(p[-1] if val is None else max(val, p[-1]))
            total = lambda C: sum(c * (p[i + 1] - p[i]) for i, c in enumerate(C))
            out = {}
            for v, gs in stats[str(k)].items():
                for gk, st in gs.items():
                    t_guar = int(gk.split("-")[0])
                    if t_guar in unknown:
                        continue
                    reach = [t for t in unknown if any(C[t - 1] > 0 for C in st["max"])]
                    avg_ok = st["avg"] is not None and not any(t < k and st["avg"][t - 1] > 0 for t in unknown)
                    out[f"{v}-{gk}"] = [round(min(map(total, st["min"]))), round(total(st["avg"])) if avg_ok else None,
                                        round(max(map(total, st["max"]))), vec[max(reach) - 1] if reach else None, st["top"]]
            by_vec[key] = str(len(by_vec))
            spreads[by_vec[key]] = out
        ids[g["id"]] = by_vec[key]
    return {"spreads": spreads, "ids": ids}


def game_payload(game: dict) -> dict:
    """Everything the browser-side checker / quick-pick generator needs for one game."""
    def money(v):
        return float(v) if isinstance(v, Decimal) else v

    return {
        "id": game["id"], "name": game["display_name"], "kind": game["match_kind"], "pick": game["pick"],
        "matchRule": game["match_rule"], "specialFirst": game["special_first"], "specialColor": game["special_color"],
        "hasMultiplier": bool(game["power_play"]), "multiplierLabel": (game["power_play"] or {}).get("name") or game["multiplier_label"],
        "payout": [{"k": t.get("tierKey"), "l": t.get("label"), "p": money(t.get("basePrize")), "j": bool(t.get("isJackpotTier")),
                    "m": t.get("multiplierPrizes")} for t in game["payout"]],
        "draws": [{"d": d["drawDate"].strftime("%Y-%m-%d"), "t": d["drawDate"].strftime("%a, %b %-d, %Y"),
                   "m": d["mainNumbers"], "s": d["specialNumbers"], "x": d.get("multiplier"), "a": d.get("addOnDigit"),
                   "b": d.get("bullseyeNumber"), "j": money(d.get("jackpot") or d.get("cashValue"))} for d in game["drawings"]],
    }


DAY_PATH = re.compile(r"/(\d{4}-\d{2})-\d{2}/$")  # day pages (lotto/draws.py): /<game>/<yyyy-mm-dd>/


class Builder:
    def __init__(self, site: Site, out: Path, site_url: str):
        self.site, self.out = site, out
        self.site_url = site_url.rstrip("/")
        self.base_path = urlparse(self.site_url).path.rstrip("/")
        self.pages: list[tuple[str, str | None]] = []  # (path, lastmod)
        self.env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "xml"]),
                               trim_blocks=True, lstrip_blocks=True)
        self.env.globals.update(
            url=lambda p: f"{self.base_path}{p}", abs_url=lambda p: f"{self.site_url}{p}", site=site,
            app_store_url=APP_STORE_URL, privacy_url=PRIVACY_URL, terms_url=TERMS_URL, us_zones=US_ZONES,
            build_time=site.now, last_updated=site.last_updated(), money=format_money,
            asset_version=site.now.strftime("%Y%m%d%H%M"),
            google_site_verification=os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
            api_url=os.environ.get("API_URL", DEFAULT_API_URL).rstrip("/"), support_email=SUPPORT_EMAIL,
            legal_name=os.environ.get("LEGAL_NAME", "").strip(), prices=PRICES,
            # Google Ads conversion measurement (static/js/ads.js): off unless ADS_TAG_ID is set (GitHub repo variables).
            ads={"id": os.environ.get("ADS_TAG_ID", "").strip(), "purchase": os.environ.get("ADS_LABEL_PURCHASE", "").strip(),
                 "app": os.environ.get("ADS_LABEL_APP", "").strip()},
            one_in=one_in, money2=money2, usd=lambda x: f"${x:,.0f}", jackpot_result=jackpot_result, tax_paths={}, pct=pct, num=num, years=years_text, rules_text=faqs.rules_text,
            game_faq=faqs.game_faq, history_faq=faqs.history_faq, time_faq=faqs.time_faq, odds_faq=faqs.odds_faq,
            stats_faq=faqs.stats_faq, state_faq=faqs.state_faq, hub_faq=hub_faq, year_faq=year_faq, recent_results=recent_results, next_draws=next_draws, state_extra_faq=state_extra_faq, claim_for=claim_for, title_numbers=title_numbers, state_head=state_head, pick_alias=pick_alias, alias_name=alias_name, desc_name=desc_name, state_short=state_short, fit_title=fit_title, frequency_faq=frequency_faq, dataset_ld=dataset_ld, dataset_copies=DATASET_COPIES, pick3_faq=pick3_faq, flagship_paths={}, day_paths={}, type_hub_faq=type_hub_faq,
            home_faq=lambda: faqs.home_faq(site), box_hub_faq=box_hub_faq, time_hub_faq=time_hub_faq,
            time_url=lambda g: g['time_hub']['path'] if g.get('time_hub') else g['path'] + 'drawing-time/',
            faq_ld=lambda items: [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items],
        )
        self.env.globals["crumb_ld"] = lambda items: json.dumps({
            "@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": label, "item": f"{self.site_url}{p}"}
                                for i, (label, p) in enumerate(items)]}, separators=(",", ":")).replace("</", "<\\/")
        self.env.filters["epoch_ms"] = lambda dts: [int(d.timestamp() * 1000) for d in dts]
        self.env.filters["tojson_compact"] = lambda v: json.dumps(v, separators=(",", ":"))
        self.env.filters["in_zone"] = lambda d, tz: d.astimezone(ZoneInfo(tz))

    def render(self, template: str, path: str, sitemap: bool = True, lastmod=None, **ctx):
        """lastmod: when the page's data last changed (the newest draw it shows), for the sitemap; None leaves it out
        (pages whose content only changes with a site release)."""
        html = self.env.get_template(template).render(path=path, **ctx)
        if ctx.get("lite"):
            # Many small pages (lotto/draws.py): drop the indentation between tags to keep the site under its size limit.
            html = re.sub(r">\s+<", "><", html)
        target = self.out / path.lstrip("/") / "index.html" if path.endswith("/") else self.out / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html)
        if sitemap:
            self.pages.append((path, lastmod.strftime("%Y-%m-%d") if lastmod else None))

    def build(self):
        if self.out.exists():
            shutil.rmtree(self.out)
        shutil.copytree(ROOT / "static", self.out / "static")
        site = self.site

        newest = site.last_updated()
        # Grouped first, so every page's drawing-time links already point at the combined pages.
        pop_hubs = cashpop_hubs(site)
        session_time_hubs = time_hubs(site)
        bet_type_canonicals(site)
        # Cross-state game hubs (/pick-3/ ...): built 2026-12-24, switched off the same day at the user's request
        # (Google already shows each searcher their own state's page). Set True to publish them again; with False
        # no page, sitemap entry or link is produced.
        game_type_hubs = type_hubs(site) if SHOW_TYPE_HUBS else []
        self.env.globals["type_hub_list"] = game_type_hubs
        # One page per drawing day (lotto/draws.py); computed first so results tables can link their dates to them.
        day_pages = all_day_pages(site)
        # Jackpot-after-taxes pages (lotto/jackpot.py), made first so the game tabs can link to them.
        tax_pages = [tp for tp in (tax_page(site, site.games[gid]) for gid in TAX_PAGE_GAMES if gid in site.games) if tp]
        self.env.globals["tax_paths"] = {tp["game"]["id"]: tp["path"] for tp in tax_pages}
        alerts = jackpot_alerts(site)
        self.env.globals["jackpot_alerts"] = alerts
        self.env.globals["day_paths"] = day_links(day_pages)
        self.render("home.html", "/", lastmod=newest, multistate=site.multistate_games(), jackpots=site.jackpot_ranking()[:8],
                    by_state=latest_by_state(site), upcoming=next_draws(list(site.games.values()), 15))
        for state in site.states:
            self.render("state.html", f"/{state['slug']}/", lastmod=max((g["latest"]["drawDate"] for g in site.state_games(state)), default=None), state=state, games=site.state_games(state))
        self.write_flagship_pages()
        box_paths = {}
        for n in (2, 3, 4):
            h = box_hub(site, n)
            if h:
                box_paths[n] = (h["path"], h["combos"])
                self.render("box_combinations.html", h["path"], lastmod=h["newest"], h=h)
        self.env.globals["box_paths"] = box_paths
        for th_ in game_type_hubs:
            self.render("type_hub.html", th_["path"], lastmod=th_["last"], h=th_)
        for hub in pop_hubs:
            self.render("cashpop_hub.html", hub["path"], lastmod=hub["last"], hub=hub, state=hub["state"])
        for th in session_time_hubs:
            self.render("time_hub.html", th["path"], lastmod=th["last"], th=th, state=th["state"])
        for game in site.games.values():
            ctx = {"game": game, "payload": game_payload(game), "state": game["home_state"]}
            # Cash Pop sessions that share a state page: kept for visitors, canonical to that page, not in the sitemap.
            hub = game.get("hub")
            if hub:
                ctx["canonical"] = hub["path"]
            # Caribbean Numbers Pale / Tripleta: same drawings as Quiniela, so each page points at the Quiniela page.
            bm = game.get("bet_main")
            listed = not hub and not bm
            ctx["lastmod"] = game["latest"]["drawDate"]
            bc = (lambda sub: {**ctx, "canonical": bm["path"] + sub}) if bm else (lambda sub: ctx)
            self.render("game.html", game["path"], sitemap=listed, **bc(""))
            self.render("history.html", game["path"] + "history/", sitemap=listed, **bc("history/"))
            # Session drawing-time pages of one game: kept for visitors, canonical to the game's combined page, not in the sitemap.
            th = game.get("time_hub")
            tctx = {**ctx, "canonical": th["path"]} if th and not hub else bc("drawing-time/")
            self.render("drawing_time.html", game["path"] + "drawing-time/", sitemap=listed and not th, **tctx)
            if game["payout_rows"]:
                # Sessions with the same prize table share one indexed odds page (see time_hubs); its own prize table
                # makes a Pale / Tripleta odds page worth keeping on its own.
                og = th.get("odds") if th and not hub else None
                octx = {**ctx, "odds_group": og}
                if og and og["primary"] is not game:
                    octx["canonical"] = og["path"]
                self.render("odds.html", game["path"] + "odds/", sitemap=not hub and not (og and og["primary"] is not game), **octx)
            if game["stats"]:
                self.render("statistics.html", game["path"] + "statistics/", sitemap=listed, **(bc("statistics/") if not bm or bm["stats"] else ctx))
            for entry in game["x"]["years"]:
                yp = year_page(game, entry)
                ysub = f"{entry['year']}/" if bm and any(e["year"] == entry["year"] for e in bm["x"]["years"]) else ""
                self.render("year.html", f"{game['path']}{entry['year']}/", sitemap=listed, yp=yp, **{**bc(ysub), "lastmod": yp["last"]})

        for p in day_pages:
            g = p["game"]
            self.render("draw_day.html", p["path"], lastmod=(p["next"]["day"] if p.get("next") else p["day"]), p=p, game=g,
                        state=g["home_state"], lite=True)
        for r in getattr(site, "retired_day_pages", []):
            self.write_redirect(r["path"], r["target"])
        self.write_social_manifest(day_pages, alerts)

        for tp in tax_pages:
            self.render("jackpot_taxes.html", tp["path"], lastmod=tp["last"], t=tp, game=tp["game"])
        self.render("jackpots.html", "/jackpots/", lastmod=newest, jackpots=site.jackpot_ranking())
        self.render("tool_hub.html", "/quick-picks/", lastmod=newest, tool="quick-pick")
        self.render("tool_hub.html", "/check-numbers/", lastmod=newest, tool="checker")
        self.render("draw_times.html", "/draw-times/", lastmod=newest)
        self.render("where_to_play.html", "/where-to-play/", lastmod=newest, multistate=site.multistate_games())
        self.render("about.html", "/about/")
        guides_date = datetime.strptime(CLAIM_DATA["checked"], "%Y-%m-%d")
        self.render("guide_check_ticket.html", "/how-to-check-lottery-tickets/", lastmod=guides_date)
        self.render("guide_claim_prize.html", "/how-to-claim-lottery-prizes/", lastmod=guides_date,
                    claims=claim_rows(site.states), checked=guides_date)
        wg = wheel_games(site)
        self.render("wheels.html", "/lottery-wheels/", wheel_games=wg["lotto"])
        self.render("pick_wheels.html", "/pick-3-pick-4-wheels/", wheel_games=wg["digits"])
        self.render("keno_wheels.html", "/keno-wheels/", wheel_games=wg["keno"], keno=True,
                    keno_sources=keno_stat_sources(site))
        self.render("budget_wheel_finder.html", "/budget-wheel-finder/",
                    finder={"games": [{k: v for k, v in g.items() if k not in ("history", "stats", "prizes")} for g in wg["lotto"] + wg["keno"]],
                            "counts": wheel_counts(), **prize_spreads(wg["lotto"])})
        self.render("pricing.html", "/pricing/", table_count=usable_table_count(site))
        # Paid-ad landing page: noindex, kept out of the sitemap.
        lp_games = [g for g in ("powerball", "mega-millions") if g in site.games and site.games[g]["checker_supported"]]
        self.render("lp_check_numbers.html", "/lp/check-lottery-numbers/", sitemap=False, lp_games=lp_games,
                    lp_payloads={g: game_payload(site.games[g]) for g in lp_games})
        self.render("account.html", "/account/", sitemap=False)
        for name in ("terms", "privacy", "refund-policy", "contact"):
            self.render(f"legal_{name.replace('-', '_')}.html", f"/{name}/")
        self.render("404.html", "/404.html", sitemap=False)
        self.write_moved_pages()
        self.write_seo_files()
        print(f"Built {len(self.pages)} pages for {len(site.games)} games in {len(site.states)} jurisdictions -> {self.out}")

    def write_flagship_pages(self):
        """Citable data pages (lotto/flagship.py) and their CSV downloads. Rendered before the game pages so those
        can link to them through the flagship_paths global."""
        version = getattr(self.site, "data_version", "unknown")
        paths = {}
        reports = [("frequency_report.html", frequency_report(self.site, gid, version)) for gid in FREQUENCY_PAGES]
        reports.append(("pick3_randomness.html", pick3_report(self.site, version)))
        for template, r in reports:
            if not r:
                continue
            self.render(template, r["path"], lastmod=r["last"], r=r)
            for href, text in r["csv"].items():
                target = self.out / href.lstrip("/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
            paths[r["game"]["id"] if "game" in r else "pick3"] = r["path"]
        self.env.globals["flagship_paths"] = paths

    def write_social_manifest(self, day_pages: list, alerts: list):
        """The last two days' day pages, for tools/social_post.py (written next to the site folder, not published)."""
        since = self.site.now.date() - timedelta(days=2)
        rows = []
        for p in day_pages:
            if p["day"] < since:
                continue
            g, d = p["game"], p["draws"][0]["d"]
            state = g["home_state"] if p["where"] not in ("multi",) and not p["where"].startswith("regional") else None
            rows.append({"url": self.site_url + p["path"], "id": g["id"], "day": p["day"].isoformat(),
                         "drawn": d["drawDate"].isoformat(), "where": p["where"], "where_label": p["where_label"],
                         "state_url": self.site_url + f"/{state['slug']}/" if state else None,
                         "game": g["display_name"] if not state else g["name"], "type": g["type"],
                         "numbers": "; ".join(title_numbers(g, r["d"]) for r in reversed(p["draws"])),
                         "jackpot": format_money(d.get("jackpot")) if d.get("jackpot") else None,
                         "next_jackpot": (g.get("jackpot") or {}).get("text")})
        tax_paths = self.env.globals["tax_paths"]
        for a in alerts:
            # One announcement per drawing: the key names the game and the drawing day.
            g = a["game"]
            rows.append({"kind": "alert", "url": f"{self.site_url}{g['path']}#jackpot-{a['day'].isoformat()}", "id": g["id"],
                         "link": self.site_url + g["path"], "game": g["name"], "jackpot": a["text"], "cash": a["cash"],
                         "when": a["when"], "tax_url": self.site_url + tax_paths[g["id"]] if g["id"] in tax_paths else None})
        self.out.with_name("social-days.json").write_text(json.dumps(rows, indent=1))

    def write_redirect(self, path: str, target: str):
        """A retired page: instant refresh to its replacement, canonical there, not in the sitemap."""
        out = self.out / path.strip("/") / "index.html"
        if out.exists():
            raise SystemExit(f"redirect {out} would overwrite a real page")
        out.parent.mkdir(parents=True, exist_ok=True)
        url = escape(self.site_url + target)
        out.write_text(f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Moved</title>'
                       f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}">'
                       f'</head><body><p>See <a href="{url}">{url}</a>.</p></body></html>\n')

    def write_moved_pages(self):
        """Games whose URL changed (slug fix 2026-12-28): every old page sends visitors and Google to the new one.
        GitHub Pages cannot answer 301, so each old page is an instant refresh with its canonical on the new URL."""
        for game in self.site.games.values():
            old = game.get("old_path")
            if not old:
                continue
            new_root = self.out / game["path"].strip("/")
            for page in new_root.rglob("index.html"):
                rel = page.parent.relative_to(new_root).as_posix()
                new_url = self.site_url + game["path"] + ("" if rel == "." else rel + "/")
                target = self.out / old.strip("/") / ("" if rel == "." else rel) / "index.html"
                if target.exists():
                    raise SystemExit(f"moved page {target} would overwrite a real page")
                target.parent.mkdir(parents=True, exist_ok=True)
                url = escape(new_url)
                target.write_text(f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Moved</title>'
                                  f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}">'
                                  f'</head><body><p>This page moved to <a href="{url}">{url}</a>.</p></body></html>\n')

    def write_seo_files(self):
        """sitemap.xml is an index: sitemap-pages.xml for the site's regular pages, one sitemap-days-<yyyy-mm>.xml per
        month of day pages (a sitemap file may list at most 50,000 URLs; a closed month's file then stops changing)."""
        groups: dict[str, list] = {}
        for p, m in self.pages:
            day = DAY_PATH.search(p)
            groups.setdefault(f"sitemap-days-{day.group(1)}.xml" if day else "sitemap-pages.xml", []).append((p, m))
        index = []
        for name in sorted(groups, key=lambda n: (n != "sitemap-pages.xml", n)):
            rows = groups[name]
            if len(rows) > 50000:
                raise SystemExit(f"{name} would list {len(rows)} URLs; a sitemap file may list at most 50,000")
            urls = "\n".join(f"  <url><loc>{escape(self.site_url + p)}</loc>" + (f"<lastmod>{m}</lastmod>" if m else "") + "</url>"
                              for p, m in rows)
            (self.out / name).write_text(
                f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
            newest = max((m for _, m in rows if m), default=None)
            index.append(f"  <sitemap><loc>{escape(self.site_url + '/' + name)}</loc>" + (f"<lastmod>{newest}</lastmod>" if newest else "") + "</sitemap>")
        (self.out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(index) + "\n</sitemapindex>\n")
        (self.out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {self.site_url}/sitemap.xml\n")
        (self.out / ".nojekyll").write_text("")
        # IndexNow key file (tools/indexnow.py): proves to Bing & co. that we may submit URLs for this host.
        from tools.indexnow import KEY as INDEXNOW_KEY
        (self.out / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY)
        host = urlparse(self.site_url).hostname or ""
        if not host.endswith("github.io"):
            (self.out / "CNAME").write_text(host + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=os.environ.get("LOTTO_DATA_DIR", str(ROOT.parent / "Lotto-Live-Data")))
    parser.add_argument("--out", default=str(ROOT / "_site"))
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL", DEFAULT_SITE_URL))
    args = parser.parse_args()
    site = Site(Path(args.data), ROOT / "data" / "states.json", now=datetime.now(timezone.utc))
    enrich(site)
    # The data commit the site is built from: printed on the citable data pages so a quoted figure can be traced.
    try:
        site.data_version = subprocess.run(["git", "-C", args.data, "rev-parse", "--short=10", "HEAD"], capture_output=True,
                                           text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        site.data_version = "unknown"
    Builder(site, Path(args.out), args.site_url).build()


if __name__ == "__main__":
    main()
