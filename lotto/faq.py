"""Per-page FAQs answered from each game's own rules and stored draws (shown on the page and as FAQPage data)."""
from __future__ import annotations

import re

from .content import date_text, join_words, money2, num, one_in, pct, years_text

# Questions whose answer is the same for every game apart from the name. Each page keeps at most one of them;
# the rest of its FAQ is answered from that game's own rules and draws.
GENERIC = re.compile(r"ticket sales close|daylight saving|prizes the same in every state|statistics come from|results come from|"
                     r"How quickly are new|Can I check old|What happens if nobody wins|Where can I buy|How can I check my|"
                     r"drawn separately|time zone are .* drawing times|Where can I play")


def trim(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out, generic = [], 0
    for q, a in items:
        if GENERIC.search(q):
            generic += 1
            if generic > 1:
                continue
        out.append((q, a))
    return out


def numbers_text(game: dict, d: dict) -> str:
    if game["shape"] == "teamPick":
        return ", ".join(d.get("winningTeams") or [])
    if game["shape"] == "cardDraw":
        return ", ".join(d.get("pokerCards") or [])
    if game["shape"] == "horseRace":
        return "-".join(map(str, d.get("derbyPositions") or []))
    text = "-".join(map(str, d["mainNumbers"]))
    if d["specialNumbers"]:
        text += f" {(game['pick'] or {}).get('specialName') or 'Bonus'} {', '.join(map(str, d['specialNumbers']))}"
    return text


def schedule_text(game: dict) -> str:
    return f"{join_words(game['draw_days'])} at {game['draw_time_local']} {game['tz_abbr']}".strip()


def rules_text(game: dict) -> str:
    p, x = game["pick"], game["x"]
    cls = x["cls"]
    if not p or p.get("mainCount") is None:
        return f"{game['display_name']} has its own play style; see the official rules for how to mark a ticket."
    if cls == "digits":
        return (f"Pick {p['mainCount']} digits, each from 0 to 9 (repeats allowed). A straight play must match the drawn digits in exact "
                f"order; a box play wins in any order.")
    if cls == "pop":
        o = x["odds"]
        return f"Choose a number from {o['lo']} to {o['hi']}. One number is drawn; you win if it is yours."
    if cls == "keno":
        return (f"Choose up to {p['mainCount']} numbers (spots) from {p['mainRangeLower']} to {p['mainRangeUpper']}. "
                f"{x['odds']['drawn']} numbers are drawn, and prizes depend on how many of your spots are among them.")
    text = f"Pick {p['mainCount']} different numbers from {p['mainRangeLower']} to {p['mainRangeUpper']}"
    if x["odds"] and x["odds"].get("s_pool"):
        text += f", plus 1 {p.get('specialName') or 'bonus ball'} from {p['specialRangeLower']} to {p['specialRangeUpper']}"
    return text + "."


def _game_faq(game: dict) -> list[tuple[str, str]]:
    name, x, latest = game["display_name"], game["x"], game["latest"]
    out = [(f"What are the latest {name} winning numbers?",
            f"The most recent {name} drawing on file is {latest['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(game, latest)}.")]
    if game["draw_days"]:
        out.append((f"When is the next {name} drawing?",
                    f"{name} is drawn {schedule_text(game)}." + (f" The next drawing is {game['upcoming'][0].astimezone(__import__('zoneinfo').ZoneInfo(game['tz'])).strftime('%A, %B %-d at %-I:%M %p')} {game['tz_abbr']}." if game["upcoming"] else "")))
    if x["price"]:
        addons = (game["pick"] or {}).get("addOns") or []
        extra = (" Add-ons: " + "; ".join(f"{a['name']} +{money2(float(a['price']))}" for a in addons) + ".") if addons else ""
        out.append((f"How much does a {name} ticket cost?", f"A {name} play costs {money2(x['price'])}.{extra}"))
    out.append((f"How do you play {name}?", rules_text(game)))
    if x["odds"]:
        o = x["odds"]
        out.append((f"What are the odds of winning the {name} top prize?",
                    f"The odds of the top prize ({o['top_label']}) are {one_in(o['p_top'])} per play." +
                    (f" The odds of winning any listed prize are {one_in(o['p_any'])}." if o.get("p_any") else "")))
    if game.get("jackpot"):
        cash = f" with an estimated cash value of {game['jackpot']['cash_text']}" if game["jackpot"].get("cash_text") else ""
        out.append((f"How big is the {name} jackpot?", f"The latest estimated {name} jackpot on file is {game['jackpot']['text']}{cash}."))
    elif game.get("fixed_top_prize"):
        out.append((f"What is the {name} top prize?", f"The top prize listed for {name} is {game['fixed_top_prize']}."))
    elif any(t.get("isJackpotTier") for t in game["payout"]):
        out.append((f"What is the {name} top prize?", f"The jackpot, won by matching {x['odds']['top_label'] if x['odds'] else 'every number'}."
                    + (" It grows from drawing to drawing until someone wins it." if len({d.get('jackpot') for d in game['drawings'] if d.get('jackpot')}) > 2 else "")))
    if game["is_multistate"]:
        out.append((f"Where can I play {name}?", f"{name} is sold in {len(game['states'])} jurisdictions, including "
                    f"{join_words([s['name'] for s in game['states'][:6]])}."))
    elif game["home_state"]:
        out.append((f"Where can I buy {name} tickets?", f"{name} is a {game['home_state']['name']} lottery game, sold at licensed "
                    f"{game['home_state']['name']} retailers."))
    if x["odds"] and x["odds"]["kind"] in ("lotto", "keno"):
        prized = [r for r in x["odds"]["rows"] if r.get("prize") and r["prize"] not in ("$0", "No prize")]
        if prized:
            low = prized[-1]
            out.append((f"How many numbers do you need to win a {name} prize?",
                        f"The smallest prize in the table is for {low['label']} ({low['prize']}, odds {low['odds']})."))
    elif x["cls"] == "digits" and x["odds"]:
        box = [r for r in x["odds"]["rows"] if r["label"].startswith("Box") and r.get("prize")]
        out.append((f"What is the difference between straight and box in {name}?",
                    f"Straight wins only in exact order ({one_in(x['odds']['p_top'])}" + (f", {x['odds']['rows'][0]['prize']}" if x['odds']['rows'][0].get('prize') else "") +
                    "). Box wins in any order" + (": " + "; ".join(f"{r['label'].split('(')[0].strip()} pays {r['prize']} ({r['odds']})" for r in box) if box else "") + "."))
    if game.get("jackpot") and len({d.get("jackpot") for d in game["drawings"] if d.get("jackpot")}) > 2:
        out.append((f"What happens if nobody wins the {name} jackpot?",
                    "The jackpot rolls over and grows for the next drawing until someone wins it."))
    if len(game["drawings"]) > 1:
        prev = game["drawings"][1]
        out.append((f"What were the {name} numbers on {prev['drawDate'].strftime('%B %-d, %Y')}?", f"{numbers_text(game, prev)}."))
    out.append((f"How can I check my {name} numbers?",
                f"Enter your numbers in the checker on this page; it compares them with all {len(game['drawings'])} stored draws."
                if game["checker_supported"] else
                f"Compare your ticket with the results on this page, or scan it with the Lottery Live app."))
    return out


def _history_faq(game: dict) -> list[tuple[str, str]]:
    name, x, ds = game["display_name"], game["x"], game["drawings"]
    an = x["an"]
    out = [(f"How many past {name} results are listed?",
            f"{len(ds)} drawings, from {ds[-1]['drawDate'].strftime('%B %-d, %Y')} to {ds[0]['drawDate'].strftime('%B %-d, %Y')}, newest first."),
           (f"What were the last {name} numbers?", f"{ds[0]['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(game, ds[0])}.")]
    if len(ds) > 1:
        out.append((f"What were the {name} numbers before that?", f"{ds[1]['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(game, ds[1])}."))
    if an and an["cls"] in ("lotto", "keno"):
        out.append((f"What is the average sum of the {name} winning numbers?",
                    f"Across these {an['facts_count']} draws the main numbers added up to {an['avg_sum']} on average (lowest {an['min_sum']}, "
                    f"highest {an['max_sum']}). Over all possible combinations the average is {an['sum_mean_theory']}."))
        out.append((f"How often do {name} numbers repeat from one draw to the next?",
                    f"On average {an['repeat_avg']} numbers repeated from the previous draw; with {an['drawn']} of {an['n_pool']} numbers drawn "
                    f"each time, random draws repeat {an['repeat_theory']} on average."))
    elif an and an["cls"] == "digits":
        out.append((f"Have any {name} results repeated?",
                    ("Yes: " + "; ".join(f"{s} came up {c} times" for s, c in an["repeat_straights"]) + " in exact order.")
                    if an["repeat_straights"] else f"No exact result repeated in these {an['total']} draws."))
        out.append((f"What is the average sum of the {name} digits?",
                    f"{an['avg_sum']} across these {an['total']} draws; over all {10 ** an['n']:,} possible results it is {an['sum_theory']}."))
    elif an and an["cls"] == "pop":
        out.append((f"How often has the same {name} number been drawn twice in a row?",
                    f"{an['repeats']} times in these {an['total']} draws (random draws would do so about {an['repeat_theory']} times)."))
    if an and an["cls"] in ("lotto", "keno"):
        best = max(ds, key=lambda d: sum(d["mainNumbers"]) if d["mainNumbers"] else -1)
        worst = min(ds, key=lambda d: sum(d["mainNumbers"]) if d["mainNumbers"] else 10 ** 6)
        out.append((f"Which {name} draw had the highest and lowest sum?",
                    f"Highest: {sum(best['mainNumbers'])} on {date_text(best['drawDate'])} ({numbers_text(game, best)}). "
                    f"Lowest: {sum(worst['mainNumbers'])} on {date_text(worst['drawDate'])} ({numbers_text(game, worst)})."))
        top = an["hot"][0]
        last = next(d for d in ds if top["n"] in d["mainNumbers"])
        out.append((f"When was {top['n']} last drawn in {name}?",
                    f"{top['n']} is the most drawn number in this list ({top['count']} times); it last came up on {last['drawDate'].strftime('%A, %B %-d, %Y')}."))
    if x["months"]:
        mth = x["months"][0]
        out.append((f"How many {name} drawings were there in {mth['month']}?", f"{mth['draws']} so far in this list; the most drawn: {mth['leaders']}."))
    if x["jackpot"]:
        out.append((f"What was the biggest {name} jackpot in these draws?", f"{x['jackpot']['high']} on {x['jackpot']['high_date']}."))
    out.append((f"Can I check old {name} tickets here?",
                f"Yes. The checker on the {name} results page tests your numbers against every draw in this list." if game["checker_supported"]
                else f"Find the draw date in the table and compare it with your ticket."))
    out.append((f"How quickly are new {name} results added?",
                "Results are collected automatically from the official published results after each drawing and added to the top of this list."))
    return out


def _time_faq(game: dict) -> list[tuple[str, str]]:
    from zoneinfo import ZoneInfo
    name, s = game["display_name"], game["x"]["sched"]
    out = [(f"What time is the {name} drawing?", f"{name} is drawn {schedule_text(game)}."),
           (f"What days is {name} drawn?", f"{join_words(game['draw_days'])} — {plural_draws(s['per_week'])} a week, about {s['per_year']:,} a year.")]
    if game["upcoming"]:
        ref = game["upcoming"][0]
        times = ", ".join(f"{ref.astimezone(ZoneInfo(z)).strftime('%-I:%M %p')} {a}" for a, z in
                          [("ET", "America/New_York"), ("CT", "America/Chicago"), ("MT", "America/Denver"), ("PT", "America/Los_Angeles")])
        out.append((f"What time is the {name} drawing in my time zone?", f"For the next drawing: {times}."))
        out.append((f"When is the next {name} drawing?", ref.astimezone(ZoneInfo(game["tz"])).strftime("%A, %B %-d, %Y at %-I:%M %p") + f" {game['tz_abbr']}."))
    out.append((f"When do {name} ticket sales close?",
                "Sales usually stop a few minutes to two hours before the drawing, depending on the state. Your state lottery publishes the exact cutoff."))
    if s["avg_gap"]:
        out.append((f"How long is it between {name} drawings?", f"{s['avg_gap']} days on average over the stored draws."))
    last = game["latest"]["drawDate"]
    out.append((f"When was the last {name} drawing?", f"{last.strftime('%A, %B %-d, %Y at %-I:%M %p')} {game['tz_abbr']}: {numbers_text(game, game['latest'])}."))
    out.append((f"What time zone is the {name} drawing time in?",
                f"{game['tz_abbr'] or game['tz']} — the {game['tz'].split('/')[-1].replace('_', ' ')} time zone ({game['tz']})."))
    if s["others"]:
        o = s["others"][0]
        out.append((f"What other drawings happen around the same time as {name}?",
                    "; ".join(f"{g['name']} ({join_words(g['draw_days'])} {g['draw_time_local']} {g['tz_abbr']})" for g in s["others"][:4]) + "."))
    out.append((f"Does the {name} drawing time change with daylight saving time?",
                f"The drawing stays at {game['draw_time_local']} local time ({game['tz_abbr']}); times shown for other zones follow each zone's own clock change."))
    return out


def plural_draws(n: int) -> str:
    return f"{n} drawing" + ("s" if n != 1 else "")


def _odds_faq(game: dict) -> list[tuple[str, str]]:
    name, x = game["display_name"], game["x"]
    o = x["odds"]
    out = []
    if o:
        out.append((f"What are the odds of winning {name}?", f"The top prize ({o['top_label']}) has odds of {one_in(o['p_top'])} per play." +
                    (f" Any listed prize: {one_in(o['p_any'])}." if o.get("p_any") else "")))
        if o["kind"] in ("lotto", "keno"):
            sp = (f" × {o['s_pool']} {o['special_name'] or 'bonus'} numbers" if o.get("s_k") == 1 else f" × C({o['s_pool']},{o['s_k']}) = {o['s_total']:,} {o['special_name'] or 'bonus'} picks") if o.get("s_pool") else ""
            out.append((f"How are the {name} odds calculated?",
                        f"There are C({o['n_pool']},{o['k']}) = {o['total_main']:,} ways to choose {o['k']} of {o['n_pool']} numbers{sp}, "
                        f"for {o['combos']:,} possible plays. Each tier's odds count how many plays match exactly that many numbers."))
        elif o["kind"] == "digits":
            out.append((f"How are the {name} odds calculated?",
                        f"Each of the {o['n']} digits is 0-9, so there are 10^{o['n']} = {o['space']:,} results. A straight play matches 1 of them; "
                        f"a box play matches every ordering of your digits."))
        elif o["kind"] == "pop":
            out.append((f"How are the {name} odds calculated?", f"One number is drawn from {o['n_pool']}, so each number you play has a 1 in {o['n_pool']} chance."))
        if x["price"]:
            out.append((f"How much would it cost to buy every {name} combination?",
                        f"{o['combos']:,} combinations × {money2(x['price'])} = {x['cover_cost']}."))
        out.append((f"How long would it take to hit the {name} top prize with one play per drawing?",
                    f"On average {num(1 / o['p_top'], 0)} drawings — {years_text(1 / o['p_top'], x['per_year'])} at {x['per_year']:,} drawings a year."))
        out.append((f"What are the {name} top-prize odds with 10 different plays?",
                    f"10 different plays in one drawing cover 10 of the {o['combos']:,} combinations: {one_in(min(1, 10 * o['p_top']))}."))
    if o and o["kind"] in ("lotto", "keno"):
        for r in o["rows"]:
            if r.get("s_pool") is None and o.get("s_pool") and r["m"] == 0 and r["s"] == 1:
                pass
        sp_only = next((r for r in o["rows"] if o.get("s_pool") and o.get("s_k") == 1 and r["m"] == 0 and r["s"] == 1), None)
        if sp_only:
            out.append((f"What are the odds of matching just the {o['special_name'] or 'bonus ball'}?",
                        f"{sp_only['odds']} for exactly 0 + {o['special_name']}" + (f", which pays {sp_only['prize']}" if sp_only.get("prize") and sp_only["prize"] != "No prize" else "") + "."))
        three = next((r for r in o["rows"] if r["m"] == min(3, o["k"]) and r["s"] == 0), None)
        if three:
            out.append((f"What are the odds of matching {three['m']} numbers in {name}?",
                        f"{three['odds']} for exactly {three['label']}; {three['at_least']} for at least {three['m']} main numbers."))
        second = next((r for r in o["rows"][1:] if r.get("prize") and r["prize"] != "No prize"), None)
        if second:
            out.append((f"What is the second prize in {name}?", f"{second['label']}: {second['prize']}, odds {second['odds']}."))
    if x.get("returns") and x["returns"].get("total"):
        out.append((f"How much do {name} fixed prizes pay back on average?",
                    f"{x['returns']['total']} per {x['returns']['price']} play ({x['returns']['total_pct']}), counting only fixed prizes at their base amount."))
    if game["power_play"]:
        out.append((f"What is {game['power_play'].get('name')}?", game["power_play"].get("description") or ""))
    out.append((f"Are {name} prizes the same in every state?",
                "Prize amounts here are the standard amounts. Some prizes are pari-mutuel or set by state, so the official lottery has the final figure."))
    if game.get("jackpot"):
        out.append((f"What is the current {name} jackpot?", f"{game['jackpot']['text']} (latest estimate on file)."))
    return out


def _stats_faq(game: dict) -> list[tuple[str, str]]:
    name, an = game["display_name"], game["x"]["an"]
    if not an:
        return []
    span = f"{date_text(an['first'])} to {date_text(an['last'])}"
    out = []
    if an["cls"] in ("lotto", "keno"):
        hot = an["hot"]
        out.append((f"Which {name} numbers are drawn most often?",
                    f"In the {an['total']} draws from {span}: " + ", ".join(f"{r['n']} ({r['count']} times)" for r in hot[:5]) + "."))
        out.append((f"Which {name} numbers are drawn least often?",
                    ", ".join(f"{r['n']} ({r['count']} times)" for r in an["cold"][:5]) + f", over the same {an['total']} draws."))
        out.append((f"How many times should each {name} number appear?",
                    f"With {an['drawn']} of {an['n_pool']} numbers drawn each time, each number appears {an['expected_text']} times on average in {an['total']} draws."))
        if an["never"]:
            out.append((f"Which {name} numbers have not been drawn recently?",
                        f"{len(an['never'])} numbers did not appear in the last {an['total']} draws: {', '.join(map(str, an['never'][:20]))}" +
                        ("…" if len(an["never"]) > 20 else "") + "."))
        common = max(an["odd_even"], key=lambda r: float(r["p"].rstrip("%")))
        out.append((f"What is the most common odd/even split in {name}?",
                    f"{common['label']}: {common['p']} of all combinations, and {common['observed']} of these {an['facts_count']} draws."))
        if an["special"]:
            sp = an["special"]
            out.append((f"Which {sp['name']} ball numbers come up most?",
                        ", ".join(f"{r['n']} ({r['count']} times)" for r in sp["top"]) + f" in the last {an['total']} draws; on average each appears {sp['expected']} times."))
        if an["top_pairs"]:
            out.append((f"Which {name} number pairs are drawn together most?",
                        ", ".join(f"{p['pair']} ({p['count']} times)" for p in an["top_pairs"][:3]) + "."))
    elif an["cls"] == "digits":
        out.append((f"Which digits come up most in {name}?",
                    ", ".join(f"{r['digit']} ({r['count']} times)" for r in sorted(an["digit_rows"], key=lambda r: -r["count"])[:3]) +
                    f" in {an['total']} draws (each digit averages {an['expected_digit']})."))
        out.append((f"Which digits come up least in {name}?",
                    ", ".join(f"{r['digit']} ({r['count']} times)" for r in sorted(an["digit_rows"], key=lambda r: r["count"])[:3]) + "."))
        common = max(an["pattern_rows"], key=lambda r: float(r["p"].rstrip("%")))
        out.append((f"What is the most common {name} result type?",
                    f"{common['name']}: {common['p']} of all possible results, and {common['observed']} of these {an['total']} draws."))
        doubles = [r for r in an["pattern_rows"] if r["name"] != "All digits different"]
        out.append((f"How often does {name} draw repeated digits?",
                    f"{sum(r['observed'] for r in doubles)} of {an['total']} draws had at least one repeated digit; "
                    f"over all results the share is {pct(sum(float(r['p'].rstrip('%')) for r in doubles) / 100)}."))
        out.append((f"What is the average {name} sum?", f"{an['avg_sum']} in these draws; {an['sum_theory']} across every possible result."))
    elif an["cls"] == "pop":
        out.append((f"Which {name} numbers are drawn most?", ", ".join(f"{r['n']} ({r['count']} times)" for r in an["hot"]) + f" in {an['total']} draws."))
        out.append((f"Which {name} numbers are drawn least?", ", ".join(f"{r['n']} ({r['count']} times)" for r in an["cold"]) + "."))
        out.append((f"How often should each {name} number come up?", f"About {num(an['total'] / an['n_pool'])} times in {an['total']} draws (1 in {an['n_pool']} each draw)."))
        out.append((f"How often is an odd number drawn in {name}?", f"{an['odd']} of {an['total']} draws; {an['odd_in_pool']} of the {an['n_pool']} numbers are odd."))
    if an["cls"] in ("lotto", "keno"):
        out.append((f"How many numbers are in the {name} field?", f"{an['n_pool']} ({an['lo']}–{an['hi']}); {an['drawn']} are drawn each time."))
        out.append((f"How often does {name} draw consecutive numbers?",
                    f"{an['with_consec']} of {an['facts_count']} draws ({pct(an['with_consec'] / an['facts_count']) if an['facts_count'] else '0%'}) had at least one consecutive pair."))
        hot10 = sorted(an["table"], key=lambda r: (-r["c10"], r["n"]))[:3]
        out.append((f"Which {name} numbers were drawn most in the last 10 draws?", ", ".join(f"{r['n']} ({r['c10']} times)" for r in hot10) + "."))
    elif an["cls"] == "digits":
        hot10 = sorted(an["digit_rows"], key=lambda r: (-r["c10"], r["digit"]))[:3]
        out.append((f"Which {name} digits were drawn most in the last 10 draws?", ", ".join(f"{r['digit']} ({r['c10']} times)" for r in hot10) + "."))
        dp = game["x"].get("dpairs")
        if dp and dp["front"]:
            out.append((f"Which {name} front pair comes up most?", f"{dp['front'][0][0]} ({dp['front'][0][1]} times); back pair: {dp['back'][0][0]} ({dp['back'][0][1]} times). Each pair averages {dp['pair_expected']}."))
    elif an["cls"] == "pop":
        hot10 = sorted(an["table"], key=lambda r: (-r["c10"], r["n"]))[:3]
        out.append((f"Which {name} numbers came up most in the last 10 draws?", ", ".join(f"{r['n']} ({r['c10']} times)" for r in hot10) + "."))
    out.append((f"How many draws do these {name} statistics use?", f"{an['total']} drawings, {span}."))
    out.append((f"Where do the {name} statistics come from?",
                f"They are counted from the official {name} results listed on the past-results page, updated after every drawing."))
    return out


def _state_faq(state: dict, games: list[dict]) -> list[tuple[str, str]]:
    name = state["name"]
    own = [g for g in games if not g["is_multistate"]]
    multi = [g for g in games if g["is_multistate"]]
    out = [(f"What lottery games does {name} have?",
            f"{len(games)} draw games are listed for {name}: {len(own)} of its own and {len(multi)} multi-state games ({join_words([g['name'] for g in multi[:6]])}).")]
    jp = sorted([g for g in games if g.get("jackpot")], key=lambda g: -g["jackpot"]["amount"])
    if jp:
        out.append((f"What is the biggest lottery jackpot in {name} right now?", f"{jp[0]['name']} at {jp[0]['jackpot']['text']} (latest estimate on file)."))
    daily = [g for g in games if g["draw_days"] == ["Daily"]]
    out.append((f"Which {name} games are drawn every day?", join_words([g["name"] for g in daily[:12]]) + "." if daily else "None of the listed games are drawn daily."))
    cheap = sorted([g for g in games if g["x"]["price"]], key=lambda g: (g["x"]["price"], g["name"]))
    if cheap:
        out.append((f"What is the cheapest lottery game in {name}?", f"{cheap[0]['name']} at {money2(cheap[0]['x']['price'])} per play."))
    best = sorted([g for g in games if g["x"]["odds"]], key=lambda g: -g["x"]["odds"]["p_top"])
    if best:
        out.append((f"Which {name} game has the best odds for its top prize?",
                    f"{best[0]['name']}: {one_in(best[0]['x']['odds']['p_top'])}. The longest odds are {best[-1]['name']}'s, {one_in(best[-1]['x']['odds']['p_top'])}."))
    latest = max(games, key=lambda g: g["latest"]["drawDate"])
    out.append((f"What is the latest {name} lottery result?", f"{latest['name']} on {latest['latest']['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(latest, latest['latest'])}."))
    out.append((f"What time zone are {name} drawing times in?", "Each game's time is shown in the zone where it is drawn (ET, CT, MT or PT); the drawing-time page of each game converts it to every US zone."))
    return out


def game_faq(*args):
    return trim(_game_faq(*args) + _extra_game_faq(*args))


def history_faq(*args):
    return trim(_history_faq(*args) + _extra_history_faq(*args))


def time_faq(*args):
    return trim(_time_faq(*args) + _extra_time_faq(*args))


def odds_faq(*args):
    return trim(_odds_faq(*args) + _extra_odds_faq(*args))


def stats_faq(*args):
    return trim(_stats_faq(*args) + _extra_stats_faq(*args))


def state_faq(*args):
    return trim(_state_faq(*args) + _extra_state_faq(*args))


# MARK: - Data-answered questions (added 2026-12-22 in place of the generic ones)

def _extra_game_faq(game):
    name, x, out = game["display_name"], game["x"], []
    for r in x.get("last_night") or []:
        when = r["draw"]["drawDate"].strftime("%A, %B %-d, %Y")
        out.append((f"What were {r['label'].lower()} {name} winning numbers?",
                    f"The {name} numbers drawn on {when} were {r['numbers']}."
                    + (f" The lottery reported {r['winners']:,} winning plays in that drawing." if r.get("winners") is not None else "")))
        break
    lh = x.get("latest_hist")
    if lh:
        date = lh["date"].strftime("%B %-d, %Y")
        out.append((f"Did the {date} {name} result come up before?",
                    f"The same result was also drawn on {', '.join(lh['same'])}." if lh["same"] else
                    f"Not in the previous {lh['window']} draws." + (f" The same digits in another order came up on {', '.join(lh['same_box'])}." if lh["same_box"] else "")))
        seen = [r for r in lh["rows"] if r["gap"]]
        if seen:
            r = max(seen, key=lambda r: r["gap"])
            out.append((f"Which number in the {date} {name} draw had not come up for longest?",
                        f"{r['n']}: before this draw it was last drawn on {r['prev']}, {r['gap']} draws earlier."))
    if x.get("mult_stats"):
        ms = x["mult_stats"]
        out.append((f"What was the {ms['name']} in the latest {name} drawing?", f"{ms['latest']}×. Over the last {ms['total']} drawings it averaged {ms['avg']}×."))
    if x.get("addon"):
        ad = x["addon"]
        out.append((f"What was the latest {name} {ad['name']}?", f"{ad['latest']}, drawn on {game['latest']['drawDate'].strftime('%B %-d, %Y')}."))
    return out


def _extra_history_faq(game):
    name, out = game["display_name"], []
    ds = game["drawings"]
    if len(ds) > 2:
        out.append((f"What were the {name} numbers on {ds[2]['drawDate'].strftime('%B %-d, %Y')}?", f"{numbers_text(game, ds[2])}."))
    questions = {"All odd": f"Were there any all-odd {name} draws in this list?", "All even": f"Were there any all-even {name} draws in this list?",
                 "All digits the same": f"Were there any {name} draws with all digits the same?",
                 "Same result twice in a row": f"Has the same {name} result come up twice in a row?"}
    for r in game["x"].get("notable") or []:
        if r["label"] in questions:
            out.append((questions[r["label"]], f"Yes: {r['value']}, most recently on {r['date']} ({r['numbers']})."))
    return out[:4]


def _extra_time_faq(game):
    name, sc, out = game["display_name"], game["x"]["sched"], []
    if sc["rows"]:
        out.append((f"How many {name} drawings are there in the next 4 weeks?", f"{len(sc['rows'])}, from {sc['rows'][0]['date']} to {sc['rows'][-1]['date']}."))
    zones = {}
    for r in sc["state_rows"]:
        zones.setdefault(r["zone"], r)
    for z, r in list(zones.items())[:2]:
        out.append((f"What time is the {name} drawing in {r['state']['name']}?", f"{r['time']} {r['zone']} for the next drawing."))
    return out


def _extra_odds_faq(game):
    name, x, out = game["display_name"], game["x"], []
    if not x.get("odds"):
        for r in game["payout_rows"][:5]:
            out.append((f"How much does {r['label']} pay in {name}?",
                        f"{r['prize']}" + (f", odds {r['odds']}" if r.get("odds") else "") + ", according to the prize table."))
    ms = x.get("mult_stats")
    if ms:
        top = ms["rows"][-1]
        out.append((f"How often is the {ms['name']} {top['x']}×?", f"{top['count']} of the last {ms['total']} drawings ({top['share']})."))
    ad, o = x.get("addon"), x.get("odds")
    if ad and o and o["kind"] == "digits":
        out.append((f"What are the {name} straight odds with the {ad['name']}?",
                    f"{one_in((1 + 0.9 * o['n']) / o['space'])}, against 1 in {o['space']:,} without it."))
    wn = x.get("winners")
    if wn:
        r = max(wn["rows"], key=lambda r: r["winners"])
        out.append((f"How many {name} winners have there been recently?",
                    f"{sum(t['winners'] for t in wn['rows']):,} winning tickets in {wn['draws']} drawings ({wn['first']} – {wn['last']}); most in the {r['tier']} tier ({r['winners']:,})."))
    return out


def _extra_stats_faq(game):
    name, x, out = game["display_name"], game["x"], []
    for c in (x.get("companions") or [])[:2]:
        if c["top"]:
            out.append((f"Which numbers are drawn most often with {c['n']} in {name}?",
                        ", ".join(f"{m} ({k} times)" for m, k in c["top"][:3]) + f", out of the {c['draws']} draws that included {c['n']}."))
    ad = x.get("addon")
    if ad:
        top = max(ad["rows"], key=lambda r: r["count"])
        out.append((f"Which {ad['name']} number comes up most in {name}?", f"{top['d']} ({top['count']} of {ad['total']} draws); each digit averages {ad['expected']}."))
    return out


def _extra_state_faq(state, games):
    return []


def home_faq(site) -> list[tuple[str, str]]:
    from zoneinfo import ZoneInfo
    out = []
    for gid in ("powerball", "mega-millions"):
        g = site.games.get(gid)
        if not g:
            continue
        d = g["latest"]
        out.append((f"What are the latest {g['name']} winning numbers?", f"{d['drawDate'].strftime('%A, %B %-d, %Y')}: {numbers_text(g, d)}."))
        if g["upcoming"]:
            out.append((f"When is the next {g['name']} drawing?",
                        g["upcoming"][0].astimezone(ZoneInfo(g["tz"])).strftime("%A, %B %-d at %-I:%M %p") + f" {g['tz_abbr']}."))
    jp = site.jackpot_ranking()
    if jp:
        out.append(("What is the biggest lottery jackpot right now?", f"{jp[0]['display_name']} at {jp[0]['jackpot']['text']} (latest estimate on file)."))
    out.append(("How many lottery games and states are covered?",
                f"{len(site.games)} draw games from {len(site.states)} state and territory lotteries, including "
                f"{len(site.multistate_games())} multi-state games."))
    daily = sum(1 for g in site.games.values() if g["draw_days"] == ["Daily"])
    out.append(("How many lottery games are drawn every day?", f"{daily} of the {len(site.games)} games here are drawn daily."))
    best = sorted([g for g in site.games.values() if g["x"]["odds"] and g["x"]["odds"]["kind"] == "lotto" and g["x"]["price"]],
                  key=lambda g: -g["x"]["odds"]["p_top"])
    if best:
        out.append(("Which lottery game has the best jackpot odds?",
                    f"Among the number games here, {best[0]['display_name']}: {one_in(best[0]['x']['odds']['p_top'])} for its top prize. "
                    f"The longest odds are {best[-1]['display_name']}'s, {one_in(best[-1]['x']['odds']['p_top'])}."))
    return out
