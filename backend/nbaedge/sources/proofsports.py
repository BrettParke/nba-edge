"""Proof Sports (https://proofsports.github.io/nba/) scraper for live player & team ratings."""
from __future__ import annotations

import re
import requests
from bs4 import BeautifulSoup

from .. import config

BASE_URL = "https://proofsports.github.io/nba"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def _f(val: str | None) -> float | None:
    if not val:
        return None
    s = val.strip().replace("%", "").replace(",", "").replace("+", "")
    if not s or s in ("—", "-", "–"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _i(val: str | None) -> int | None:
    v = _f(val)
    return int(round(v)) if v is not None else None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def fetch_players(season: int) -> list[dict]:
    """Fetch all ~498 NBA players with exact Proof Sports ratings from /nba/players/."""
    r = requests.get(f"{BASE_URL}/players/", headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    tbl = soup.find("table")
    if not tbl:
        return []
    headers = [th.get_text(" ", strip=True) for th in tbl.find_all("th")]
    hmap = {h: idx for idx, h in enumerate(headers)}
    tbody = tbl.find("tbody") or tbl
    out: list[dict] = []

    for tr in tbody.find_all("tr"):
        tds = tr.find_all(["th", "td"])
        if len(tds) < 10:
            continue

        def _cell(col: str) -> str:
            idx = hmap.get(col)
            return tds[idx].get_text(" ", strip=True) if idx is not None and idx < len(tds) else ""

        # Extract clean player name from link or first text element inside Player cell
        p_idx = hmap.get("Player", 1)
        p_td = tds[p_idx]
        link = p_td.find("a")
        if link:
            name = link.get_text(" ", strip=True)
            href = link.get("href") or ""
            pid = href.rstrip("/").split("/")[-1] or _slug(name)
        else:
            raw_name = p_td.get_text(" ", strip=True)
            name = raw_name.split(" · ")[0].strip()
            pid = _slug(name)

        team = config.normalize_team(_cell("Team"))
        if not name or not team:
            continue

        ts_raw = _f(_cell("TS%"))
        ts_pct = round(ts_raw / 100.0, 4) if ts_raw is not None and ts_raw > 1.0 else ts_raw
        games = _i(_cell("G")) or 0
        mpg = _f(_cell("MPG")) or 0.0
        mp = int(round(games * mpg))
        status_txt = _cell("Status")
        qualified = 0 if "limited" in status_txt.lower() or mp < 120 else 1

        out.append({
            "season": season,
            "player_id": pid,
            "name": name,
            "team": team,
            "pos": _cell("Pos"),
            "age": _i(_cell("Age")),
            "games": games,
            "games_started": None,
            "mpg": mpg,
            "mp": mp,
            "pts": _f(_cell("PTS")) or 0.0,
            "trb": _f(_cell("TRB")) or 0.0,
            "ast": _f(_cell("AST")) or 0.0,
            "stl": _f(_cell("STL")) or 0.0,
            "blk": _f(_cell("BLK")) or 0.0,
            "tov": 0.0,
            "ts_pct": ts_pct,
            "per": _f(_cell("PER")),
            "bpm": _f(_cell("BPM")),
            "vorp": _f(_cell("VORP")),
            "offense_score": _f(_cell("Off")),
            "defense_score": _f(_cell("Def")),
            "two_way_score": _f(_cell("2-Way")),
            "best_player_score": _f(_cell("Rating")),
            "tier": _cell("Tier") or "Rotation",
            "qualified": qualified,
            "pos_rank": _i(_cell("Pos Rk")),
            "overall_rank": _i(_cell("Rank")),
        })
    return out


def fetch_teams(season: int) -> list[dict]:
    """Fetch all 30 NBA teams with exact Proof Sports Power/Off/Def scores from /nba/teams/."""
    r = requests.get(f"{BASE_URL}/teams/", headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    tbl = soup.find("table")
    if not tbl:
        return []
    headers = [th.get_text(" ", strip=True) for th in tbl.find_all("th")]
    hmap = {h: idx for idx, h in enumerate(headers)}
    tbody = tbl.find("tbody") or tbl
    out: list[dict] = []

    for tr in tbody.find_all("tr"):
        tds = tr.find_all(["th", "td"])
        if len(tds) < 10:
            continue

        def _cell(col: str) -> str:
            idx = hmap.get(col)
            return tds[idx].get_text(" ", strip=True) if idx is not None and idx < len(tds) else ""

        t_idx = hmap.get("Team", 1)
        t_td = tds[t_idx]
        link = t_td.find("a")
        t_name = link.get_text(" ", strip=True) if link else t_td.get_text(" ", strip=True)
        team = config.normalize_team(t_name)
        if not team:
            continue

        rec = _cell("Record")
        wins = losses = None
        if "-" in rec:
            parts = rec.split("-", 1)
            wins, losses = _i(parts[0]), _i(parts[1])

        out.append({
            "season": season,
            "team": team,
            "wins": wins,
            "losses": losses,
            "net_rtg": _f(_cell("Net Rtg")),
            "srs": _f(_cell("SRS")),
            "off_rtg": _f(_cell("Off Rtg")),
            "def_rtg": _f(_cell("Def Rtg")),
            "power_score": _f(_cell("Power")),
            "off_score": _f(_cell("Off Score")),
            "def_score": _f(_cell("Def Score")),
        })
    return out
