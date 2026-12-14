"""Python port of the iOS app's RemoteGameConfigInterpreter.

Turns one game's raw scraped `latest.json` array into normalized drawing dicts, driven entirely by
that game's `liveMapping` rule from `Lotto-Live-Data/data/<state>/config.json`. Keep this in sync
with LottoTracker/Services/RemoteGameConfigInterpreter.swift so the website and the app always
show the same numbers for the same draw.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

DATE_FORMATS = {
    "yyyy-MM-dd": "%Y-%m-%d",
    "EEE, MMM d, yyyy": "%a, %b %d, %Y",
}


def make_drawings(raw_entries: list, rule: dict) -> list[dict]:
    """`raw_entries` must be newest-first (every scraper's real output order)."""
    session_filter = rule.get("sessionFilter")
    drawings = []
    for index, entry in enumerate(raw_entries):
        if not isinstance(entry, dict):
            continue
        if session_filter and _string(entry.get(session_filter["field"])) != session_filter["equals"]:
            continue
        previous = raw_entries[index + 1] if index + 1 < len(raw_entries) else None
        drawing = _make_drawing(entry, previous if isinstance(previous, dict) else None, rule)
        if drawing:
            drawings.append(drawing)
    return drawings


def _make_drawing(entry: dict, previous: dict | None, rule: dict) -> dict | None:
    draw_date = parse_date(entry, rule["drawDate"])
    if draw_date is None:
        return None

    shape = rule["shape"]
    main_numbers: list[int] = []
    winning_teams = derby_positions = poker_cards = None
    if shape == "numeric":
        field = rule.get("mainNumbersField")
        if not field:
            return None
        numbers = _int_array(entry.get(field))
        if numbers is None:
            scalar = _int(entry.get(field))
            numbers = [scalar] if scalar is not None else None
        if not numbers:
            return None
        main_numbers = numbers
    elif shape == "teamPick":
        teams = entry.get(rule.get("winningTeamsField") or "")
        if not isinstance(teams, list) or not teams:
            return None
        winning_teams = [str(t) for t in teams]
    elif shape == "horseRace":
        positions = _int_array(entry.get(rule.get("derbyPositionsField") or ""))
        if not positions or len(positions) != 3:
            return None
        derby_positions = positions
    elif shape == "cardDraw":
        cards = entry.get(rule.get("pokerCardsField") or "")
        if not isinstance(cards, list) or not cards:
            return None
        poker_cards = [str(c) for c in cards]
    else:
        return None

    special_numbers = _special_numbers(entry, rule.get("specialNumbers"))
    main_count = len(winning_teams) if shape == "teamPick" else len(main_numbers)
    next_rule = rule.get("nextDrawDate")

    def field_value(key, conv):
        name = rule.get(key)
        return conv(entry.get(name)) if name else None

    return {
        "drawDate": draw_date,
        "mainNumbers": main_numbers,
        "specialNumbers": special_numbers,
        "jackpot": _money(entry, previous, rule.get("jackpot")),
        "cashValue": _money(entry, previous, rule.get("cashValue")),
        "nextDrawDate": parse_date(entry, next_rule) if next_rule else None,
        "nextJackpot": _money(entry, previous, rule.get("nextJackpot")),
        "nextCashValue": _money(entry, previous, rule.get("nextCashValue")),
        "multiplier": field_value("multiplierField", _int),
        "winningTeams": winning_teams,
        "derbyPositions": derby_positions,
        "derbyRaceTime": field_value("derbyRaceTimeField", _string),
        "addOnDigit": field_value("addOnDigitField", _int),
        "pokerCards": poker_cards,
        "bullseyeNumber": field_value("bullseyeNumberField", _int),
        "additionalDrawDigits": [d for d in (_int_array(entry.get(f)) for f in rule["additionalDrawDigitsFields"]) if d is not None]
        if rule.get("additionalDrawDigitsFields") else None,
        "megaBallDrawn": field_value("megaBallDrawnField", _bool),
        "lottoMillion1": field_value("lottoMillion1Field", _int_array),
        "lottoMillion2": field_value("lottoMillion2Field", _int_array),
        "winnersByTier": _winners_by_tier(entry, rule.get("winnersByTier"), main_count, len(special_numbers)),
    }


# MARK: - Field access

def _dot_path(entry, path: str):
    current = entry
    for component in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(component)
    return current


def _string(value):
    return value if isinstance(value, str) else None


def _bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return None


def _int(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _int_array(value):
    if not isinstance(value, list):
        return None
    return [i for i in (_int(v) for v in value) if i is not None]


# MARK: - Dates

def parse_date(entry: dict, rule: dict) -> datetime | None:
    raw = _dot_path(entry, rule["field"])
    if not isinstance(raw, str):
        return None
    truncate = rule.get("truncateToLength")
    if truncate and len(raw) > truncate:
        raw = raw[:truncate]
    hour = rule.get("anchorHour")
    if hour is None:
        by_session, session_field = rule.get("anchorHourBySession"), rule.get("sessionField")
        session = entry.get(session_field) if session_field else None
        if not by_session or not isinstance(session, str) or session not in by_session:
            return None
        hour = by_session[session]
    fmt = DATE_FORMATS.get(rule["dateFormat"])
    if fmt is None:
        return None
    try:
        midnight = datetime.strptime(raw.strip(), fmt)
    except ValueError:
        return None
    tz = ZoneInfo(rule["timeZoneIdentifier"])
    return (midnight + timedelta(hours=hour, minutes=rule.get("anchorMinute") or 0)).replace(tzinfo=tz)


# MARK: - Special numbers

def _special_numbers(entry: dict, rule: dict | None) -> list[int]:
    if not rule:
        return []
    if rule.get("wrapScalar"):
        value = _int(entry.get(rule["field"]))
        return [value] if value is not None else []
    return _int_array(entry.get(rule["field"])) or []


# MARK: - Money

def _money(entry: dict, previous: dict | None, rule: dict | None) -> Decimal | None:
    if not rule:
        return None
    source, field = rule.get("source"), rule.get("field")
    if source == "directField" and field:
        return parse_money(_dot_path(entry, field), rule.get("moneyFormat") or "decimal")
    if source == "previousEntryLookback" and field and previous is not None:
        return parse_money(_dot_path(previous, field), rule.get("moneyFormat") or "decimal")
    return None


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def parse_money(value, fmt: str) -> Decimal | None:
    if fmt == "decimal":
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return Decimal(str(value))
        if isinstance(value, str):
            return _decimal(value)
        return None
    if not isinstance(value, str):
        return None
    if fmt == "compactWords":
        lower = value.lower()
        numeric = lower.replace("billion", "").replace("million", "").replace("$", "").replace(",", "").strip()
        amount = _decimal(numeric)
        if amount is None:
            return None
        if "billion" in lower:
            return amount * 1_000_000_000
        if "million" in lower:
            return amount * 1_000_000
        return amount
    if fmt == "leadingNumber":
        words = value.split()
        if not words:
            return None
        amount = _decimal(words[0].replace("$", "").replace(",", ""))
        if amount is None or len(words) < 2:
            return amount
        unit = words[1].lower()
        if unit.startswith("billion"):
            return amount * 1_000_000_000
        if unit.startswith("million"):
            return amount * 1_000_000
        return amount
    return None


# MARK: - Winners by tier

def _fill(template: str, main_count: int, special_count: int) -> str:
    return template.replace("{mainCount}", str(main_count)).replace("{specialCount}", str(special_count))


def _winners_by_tier(entry: dict, rule: dict | None, main_count: int, special_count: int) -> list[dict]:
    if not rule:
        return []
    tiers = []
    mode, field = rule.get("mode"), rule.get("field")
    if mode == "dictionaryByTierName" and field:
        data = _dot_path(entry, field)
        if isinstance(data, dict):
            remap = rule.get("tierKeyRemap") or {}
            for raw_name, info in data.items():
                if not isinstance(info, dict) or not isinstance(info.get("states"), list):
                    continue
                states = [str(s) for s in info["states"]]
                count = _parenthetical_count(states) if rule.get("countMode") == "parenthetical" else len(states)
                tiers.append({"tierKey": _fill(remap.get(raw_name, raw_name), main_count, special_count),
                              "winnerCount": count, "states": states})
    elif mode == "singleDivision" and field and rule.get("tierKeyTemplate"):
        value = _dot_path(entry, field)
        if rule.get("divisionKey"):
            value = value.get(rule["divisionKey"]) if isinstance(value, dict) else None
        count = _int(value)
        if count and count > 0:
            tiers.append({"tierKey": _fill(rule["tierKeyTemplate"], main_count, special_count),
                          "winnerCount": count, "states": []})

    near_miss = rule.get("nearMissTier")
    if near_miss:
        text = _dot_path(entry, near_miss["textField"])
        if isinstance(text, str) and near_miss["containsText"].lower() in text.lower():
            states, count = _parse_locations(_dot_path(entry, near_miss["countField"]))
            tiers.append({"tierKey": _fill(near_miss["tierKeyTemplate"], main_count, special_count),
                          "winnerCount": count, "states": states})
    return tiers


def _parse_locations(value):
    if not isinstance(value, list):
        return [], 0
    if all(isinstance(v, str) for v in value):
        return list(value), len(value)
    states, total = [], 0
    for item in value:
        if isinstance(item, dict):
            if isinstance(item.get("StateCode"), str):
                states.append(item["StateCode"])
            total += _int(item.get("WinnerCount")) or 1
    return states, total


_PAREN = re.compile(r"\(\s*(\d+)\s*\)")


def _parenthetical_count(states: list[str]) -> int:
    total = 0
    for s in states:
        m = _PAREN.search(s)
        total += int(m.group(1)) if m else 1
    return total
