#!/usr/bin/env python3
"""Generates the static Lottery Live USA site from a Lotto-Live-Data checkout.

Usage: python3 build.py --data ../Lotto-Live-Data --out _site [--site-url https://example.com]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from lotto.model import US_ZONES, Site, format_money

ROOT = Path(__file__).parent
APP_STORE_URL = "https://apps.apple.com/us/app/lotto-results-and-scanner/id6827471850"
PRIVACY_URL = "https://taide27.github.io/Lotto-Privacy/"
TERMS_URL = "https://taide27.github.io/Lotto-Terms/"
DEFAULT_SITE_URL = "https://taide27.github.io/lottery-live-usa"
DEFAULT_API_URL = "https://0q5fratrp6.execute-api.ap-southeast-2.amazonaws.com"
SUPPORT_EMAIL = "tktksupport@gmail.com"
PRICES = {"gold": {"month": 4.95, "year": 44.55}, "platinum": {"month": 7.95, "year": 71.55}}


def wheel_games(site: Site) -> dict:
    """Games the wheel tools support: unique-number lotto games and positional digit games."""
    lotto, digits = [], []
    featured = ["powerball", "mega-millions", "lotto-america", "millionaire-for-life", "powerball-double-play", "2by2"]
    rank = lambda g: (not g["is_multistate"], featured.index(g["id"]) if g["id"] in featured else 99, g["display_name"])
    for g in sorted(site.games.values(), key=rank):
        p = g["pick"]
        if not p or g["shape"] != "numeric":
            continue
        group = "Multi-state" if g["is_multistate"] else (g["home_state"] or {}).get("name", "")
        base = {"id": g["id"], "name": g["display_name"], "group": group, "price": float(p.get("price") or 0), "path": g["path"]}
        if p.get("mainMustBeUnique", True) and g["match_kind"] in ("combinationMatch", "bullseyeMatch") and 4 <= p["mainCount"] <= 7:
            lotto.append({**base, "k": p["mainCount"], "lo": p["mainRangeLower"], "hi": p["mainRangeUpper"],
                          "special": [p["specialRangeLower"], p["specialRangeUpper"]] if p.get("specialCount") and p.get("specialRangeLower") is not None else None,
                          "specialName": p.get("specialName"),
                          "history": [d["mainNumbers"] for d in g["drawings"][:30]]})
        elif not p.get("mainMustBeUnique", True) and g["match_kind"].startswith("positionalDigits") and 2 <= p["mainCount"] <= 5 \
                and p["mainRangeLower"] == 0 and p["mainRangeUpper"] == 9:
            digits.append({**base, "digits": p["mainCount"], "history": [d["mainNumbers"] for d in g["drawings"][:30]]})
    return {"lotto": lotto, "digits": digits}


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


class Builder:
    def __init__(self, site: Site, out: Path, site_url: str):
        self.site, self.out = site, out
        self.site_url = site_url.rstrip("/")
        self.base_path = urlparse(self.site_url).path.rstrip("/")
        self.pages: list[str] = []
        self.env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "xml"]),
                               trim_blocks=True, lstrip_blocks=True)
        self.env.globals.update(
            url=lambda p: f"{self.base_path}{p}", abs_url=lambda p: f"{self.site_url}{p}", site=site,
            app_store_url=APP_STORE_URL, privacy_url=PRIVACY_URL, terms_url=TERMS_URL, us_zones=US_ZONES,
            build_time=site.now, last_updated=site.last_updated(), courier_link=site.courier_link, money=format_money,
            asset_version=site.now.strftime("%Y%m%d%H%M"),
            google_site_verification=os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
            api_url=os.environ.get("API_URL", DEFAULT_API_URL).rstrip("/"), support_email=SUPPORT_EMAIL,
            legal_name=os.environ.get("LEGAL_NAME", "").strip(), prices=PRICES,
        )
        self.env.globals["crumb_ld"] = lambda items: json.dumps({
            "@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": label, "item": f"{self.site_url}{p}"}
                                for i, (label, p) in enumerate(items)]}, separators=(",", ":")).replace("</", "<\\/")
        self.env.filters["epoch_ms"] = lambda dts: [int(d.timestamp() * 1000) for d in dts]
        self.env.filters["tojson_compact"] = lambda v: json.dumps(v, separators=(",", ":"))
        self.env.filters["in_zone"] = lambda d, tz: d.astimezone(ZoneInfo(tz))

    def render(self, template: str, path: str, sitemap: bool = True, **ctx):
        html = self.env.get_template(template).render(path=path, **ctx)
        target = self.out / path.lstrip("/") / "index.html" if path.endswith("/") else self.out / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html)
        if sitemap:
            self.pages.append(path)

    def build(self):
        if self.out.exists():
            shutil.rmtree(self.out)
        shutil.copytree(ROOT / "static", self.out / "static")
        site = self.site

        self.render("home.html", "/", multistate=site.multistate_games(), jackpots=site.jackpot_ranking()[:8])
        for state in site.states:
            self.render("state.html", f"/{state['slug']}/", state=state, games=site.state_games(state))
        for game in site.games.values():
            ctx = {"game": game, "payload": game_payload(game), "state": game["home_state"]}
            self.render("game.html", game["path"], **ctx)
            self.render("history.html", game["path"] + "history/", **ctx)
            self.render("drawing_time.html", game["path"] + "drawing-time/", **ctx)
            if game["payout_rows"]:
                self.render("odds.html", game["path"] + "odds/", **ctx)
            if game["stats"]:
                self.render("statistics.html", game["path"] + "statistics/", **ctx)

        self.render("jackpots.html", "/jackpots/", jackpots=site.jackpot_ranking())
        self.render("tool_hub.html", "/quick-picks/", tool="quick-pick")
        self.render("tool_hub.html", "/check-numbers/", tool="checker")
        self.render("draw_times.html", "/draw-times/")
        self.render("where_to_play.html", "/where-to-play/", multistate=site.multistate_games())
        self.render("about.html", "/about/")
        wg = wheel_games(site)
        self.render("wheels.html", "/lottery-wheels/", wheel_games=wg["lotto"])
        self.render("pick_wheels.html", "/pick-3-pick-4-wheels/", wheel_games=wg["digits"])
        self.render("pricing.html", "/pricing/")
        self.render("account.html", "/account/", sitemap=False)
        for name in ("terms", "privacy", "refund-policy", "contact"):
            self.render(f"legal_{name.replace('-', '_')}.html", f"/{name}/")
        self.render("404.html", "/404.html", sitemap=False)
        self.write_seo_files()
        print(f"Built {len(self.pages)} pages for {len(site.games)} games in {len(site.states)} jurisdictions -> {self.out}")

    def write_seo_files(self):
        lastmod = self.site.now.strftime("%Y-%m-%d")
        urls = "\n".join(f"  <url><loc>{escape(self.site_url + p)}</loc><lastmod>{lastmod}</lastmod></url>" for p in self.pages)
        (self.out / "sitemap.xml").write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
        (self.out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {self.site_url}/sitemap.xml\n")
        (self.out / ".nojekyll").write_text("")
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
    Builder(site, Path(args.out), args.site_url).build()


if __name__ == "__main__":
    main()
