"""One page per drawing day: /<game>/<yyyy-mm-dd>/.

People search for a specific day's numbers ("powerball numbers january 3 2027", "texas pick 3 1/2/27"); the game page
only shows the latest draw and moves on. Each page holds that day's real data only: the numbers, the prizes and
winners the lottery reported for it, the jackpot, how the draw compares with the game's own history (when each
number was last drawn, when this exact result last came up), and the other results of the same day.

Pages start at FIRST_DRAW_DAY and are kept from then on; draws before it stay on the year and history pages."""
from collections import Counter
from datetime import date

from .content import join_words, archive_draws, draw_prize_rows, draw_row_facts, draw_winners_total, pool_range

FIRST_DRAW_DAY = date(2026, 12, 1)
MAX_DRAWS_PER_DAY = 2  # games drawn more often (Cash Pop sessions in one feed, every-few-minutes games) get no day pages


def _key(d) -> str:
    return d["drawDate"].strftime("%Y-%m-%d")


def _eligible(game: dict) -> bool:
    # Cash Pop sessions that point at a state hub and Pale / Tripleta (same drawings as Quiniela) are not indexed on
    # their own, so they get no day pages either; games without a number class have no archive to compare with.
    return bool(game.get("cls")) and not game.get("hub") and not game.get("bet_main") and bool(game["drawings"])


def _history(game: dict) -> list[dict]:
    """All draws under today's rules, oldest first."""
    draws = archive_draws(game) or list(game["drawings"])
    return sorted(draws, key=lambda d: d["drawDate"])


def game_day_pages(game: dict) -> list[dict]:
    """The game's day pages, oldest first, each with the facts computed from the draws before it."""
    if not _eligible(game):
        return []
    hist = _history(game)
    per_day = Counter(d["drawDate"].date() for d in hist if d["drawDate"].date() >= FIRST_DRAW_DAY)
    if not per_day or max(per_day.values()) > MAX_DRAWS_PER_DAY:
        return []
    cls = game["cls"]
    last_main: dict[int, tuple] = {}      # number -> (date, draw index)
    last_special: dict[int, tuple] = {}
    straight: dict[tuple, list] = {}      # digits: exact order -> dates drawn
    box: dict[tuple, list] = {}           # digits: any order -> dates drawn
    pages: dict[date, dict] = {}
    prev = None
    for i, d in enumerate(hist):
        day = d["drawDate"].date()
        nums = d["mainNumbers"]
        if day >= FIRST_DRAW_DAY:
            info = {"d": d, "facts": draw_row_facts(game, cls, d, prev), "n_before": i,
                    "prizes": draw_prize_rows(game, _key(d)), "winners": draw_winners_total(game, _key(d))}
            if cls in ("lotto", "keno") and len(nums) <= 8:
                info["gaps"] = [_gap(n, last_main, i) for n in nums]
                info["special_gaps"] = [_gap(n, last_special, i) for n in d["specialNumbers"]]
                lo, hi = pool_range(game, cls)
                info["pool"] = (lo, hi)
            elif cls == "digits":
                s, b = tuple(nums), tuple(sorted(nums))
                info["straight_before"] = list(straight.get(s, []))
                info["box_before"] = list(box.get(b, []))
            pages.setdefault(day, {"game": game, "day": day, "path": f"{game['path']}{day.isoformat()}/", "draws": []})
            pages[day]["draws"].append(info)
        for n in nums:
            last_main[n] = (day, i)
        for n in d["specialNumbers"]:
            last_special[n] = (day, i)
        if cls == "digits":
            straight.setdefault(tuple(nums), []).append(day)
            box.setdefault(tuple(sorted(nums)), []).append(day)
        prev = d
    out = [pages[k] for k in sorted(pages)]
    for p in out:
        p["draws"].reverse()  # newest draw of the day first, like every other list on the site
        p["first_on_file"] = hist[0]["drawDate"].date()
        p["on_file"] = len(hist)
    for a, b in zip(out, out[1:]):
        a["next"], b["prev"] = b, a
    return out


def _gap(n: int, last: dict, i: int) -> dict:
    seen = last.get(n)
    return {"n": n, "last": seen[0] if seen else None, "ago": i - seen[1] if seen else None}


def all_day_pages(site) -> list[dict]:
    """Every game's day pages, with the same day's other results (same state, or the multi-state games) attached."""
    pages = []
    for g in site.games.values():
        pages += game_day_pages(g)
    groups: dict[tuple, list] = {}
    for p in pages:
        g = p["game"]
        states = g.get("states") or []
        if g["is_multistate"] or not g["home_state"]:
            # National games together; regional ones (Tri-State ...) only with the games of the same states.
            if len(states) >= 10 or not states:
                where, p["where_label"] = "multi", "multi-state"
            else:
                where = "regional:" + ",".join(sorted(s["code"] for s in states))
                p["where_label"] = join_words([s["name"] for s in states])
        else:
            where, p["where_label"] = g["home_state"]["slug"], g["home_state"]["name"]
        p["where"] = where
        groups.setdefault((where, p["day"]), []).append(p)
    for p in pages:
        p["same_day"] = sorted((q for q in groups[(p["where"], p["day"])] if q is not p),
                               key=lambda q: (q["game"]["type"] != p["game"]["type"], q["game"]["display_name"]))
    return pages


def day_links(pages: list[dict]) -> dict[str, dict[str, str]]:
    """game id -> {yyyy-mm-dd: path}, so results tables can link each date to its page."""
    out: dict[str, dict[str, str]] = {}
    for p in pages:
        out.setdefault(p["game"]["id"], {})[p["day"].isoformat()] = p["path"]
    return out
