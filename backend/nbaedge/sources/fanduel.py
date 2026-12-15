"""FanDuel NBA spread and moneyline odds from the public page feed (no key)."""
from __future__ import annotations

import requests

from .. import config

MARKETS = {
    "MATCH_HANDICAP_(2-WAY)": "spreads",
    "MONEY_LINE": "h2h",
    "TOTAL_POINTS_(OVER/UNDER)": "totals",
}
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def fetch_page() -> dict:
    r = requests.get(
        config.FANDUEL_URL,
        params={
            "_ak": config.FANDUEL_APP_KEY,
            "timezone": "America/New_York",
            "page": "CUSTOM",
            "customPageId": "nba",
            "pbHorizontal": "false",
        },
        headers={"User-Agent": BROWSER_UA},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def parse_events(page: dict) -> list[dict]:
    """Parse FanDuel NBA page JSON into normalized game quotes."""
    att = page.get("attachments") or {}
    games: dict[int, dict] = {}
    for eid, ev in (att.get("events") or {}).items():
        name = ev.get("name") or ""
        if " @ " not in name:
            continue
        away_raw, home_raw = (s.strip() for s in name.split(" @ ", 1))
        away = config.normalize_team(away_raw)
        home = config.normalize_team(home_raw)
        if not away or not home:
            continue
        games[int(eid)] = {
            "home_team": home,
            "away_team": away,
            "commence_time": ev.get("openDate") or "",
            "spread_home": None,
            "spread_home_price": None,
            "spread_away_price": None,
            "ml_home": None,
            "ml_away": None,
            "total": None,
        }

    for m in (att.get("markets") or {}).values():
        key = MARKETS.get(m.get("marketType"))
        g = games.get(m.get("eventId"))
        if not key or not g or m.get("marketStatus") != "OPEN" or m.get("inPlay"):
            continue
        runners = m.get("runners") or []
        for r in runners:
            if r.get("runnerStatus") != "ACTIVE":
                continue
            side = (r.get("result") or {}).get("type")
            price = (((r.get("winRunnerOdds") or {}).get("americanDisplayOdds") or {}).get("americanOddsInt"))
            if price is None:
                continue
            if key == "spreads":
                hcap = r.get("handicap")
                if side == "HOME":
                    g["spread_home"] = float(hcap) if hcap is not None else g["spread_home"]
                    g["spread_home_price"] = float(price)
                elif side == "AWAY":
                    g["spread_away_price"] = float(price)
            elif key == "h2h":
                if side == "HOME":
                    g["ml_home"] = float(price)
                elif side == "AWAY":
                    g["ml_away"] = float(price)
            elif key == "totals":
                hcap = r.get("handicap")
                if hcap is not None:
                    g["total"] = float(hcap)

    return [
        g for g in games.values()
        if g["spread_home"] is not None or (g["ml_home"] is not None and g["ml_away"] is not None)
    ]


def fetch_odds() -> list[dict]:
    if not config.FANDUEL_ENABLED:
        return []
    return parse_events(fetch_page())
