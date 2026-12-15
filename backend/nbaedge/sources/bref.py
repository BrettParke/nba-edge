"""Basketball-Reference scraper for NBA team advanced (Four Factors) and player stats."""
from __future__ import annotations

import re
import time
import requests
from bs4 import BeautifulSoup

from .. import config

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _fetch_soup(url: str) -> BeautifulSoup:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    # Basketball-Reference wraps some tables in HTML comments
    uncommented = re.sub(r"<!--(.*?)-->", r"\1", r.text, flags=re.S)
    return BeautifulSoup(uncommented, "html.parser")


def _f(val: str | None) -> float | None:
    if not val:
        return None
    s = val.strip().replace("%", "").replace(",", "")
    if not s or s in ("—", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _i(val: str | None) -> int | None:
    v = _f(val)
    return int(round(v)) if v is not None else None


def fetch_team_advanced(season: int) -> list[dict]:
    """Fetch 30-team Four Factors + ORtg/DRtg/NRtg/Pace/SRS from NBA_{season}.html."""
    soup = _fetch_soup(f"{config.BREF_BASE}/NBA_{season}.html")
    tbl = soup.find("table", id="advanced-team")
    if not tbl or not tbl.find("tbody"):
        return []
    out: list[dict] = []
    for tr in tbl.find("tbody").find_all("tr"):
        if "thead" in (tr.get("class") or []):
            continue
        cells = {c.get("data-stat"): c.get_text(strip=True) for c in tr.find_all(["th", "td"]) if c.get("data-stat")}
        team_raw = cells.get("team") or cells.get("team_name")
        team = config.normalize_team(team_raw)
        if not team:
            continue
        out.append({
            "season": season,
            "team": team,
            "wins": _i(cells.get("wins")),
            "losses": _i(cells.get("losses")),
            "mov": _f(cells.get("mov")),
            "sos": _f(cells.get("sos")),
            "srs": _f(cells.get("srs")),
            "off_rtg": _f(cells.get("off_rtg")),
            "def_rtg": _f(cells.get("def_rtg")),
            "net_rtg": _f(cells.get("net_rtg")),
            "pace": _f(cells.get("pace")),
            "ftr": _f(cells.get("fta_per_fga_pct")),
            "three_par": _f(cells.get("fg3a_per_fga_pct")),
            "ts_pct": _f(cells.get("ts_pct")),
            "efg_pct": _f(cells.get("efg_pct")),
            "tov_pct": _f(cells.get("tov_pct")),
            "orb_pct": _f(cells.get("orb_pct")),
            "ft_fga": _f(cells.get("ft_rate")),
            "opp_efg_pct": _f(cells.get("opp_efg_pct")),
            "opp_tov_pct": _f(cells.get("opp_tov_pct")),
            "drb_pct": _f(cells.get("drb_pct")),
            "opp_ft_fga": _f(cells.get("opp_ft_rate")),
        })
    return out


def _parse_player_table(soup: BeautifulSoup, table_id: str) -> dict[str, dict]:
    """Parse a BRef player table, keeping each player's combined (2TM/3TM) or latest team row."""
    tbl = soup.find("table", id=table_id)
    if not tbl or not tbl.find("tbody"):
        return {}
    by_id: dict[str, dict] = {}
    last_team: dict[str, str] = {}
    for tr in tbl.find("tbody").find_all("tr"):
        if "thead" in (tr.get("class") or []):
            continue
        name_td = tr.find("td", {"data-stat": "name_display"}) or tr.find("td", {"data-stat": "player"})
        if not name_td:
            continue
        pid = name_td.get("data-append-csv") or name_td.get_text(strip=True).lower().replace(" ", "_")
        cells = {c.get("data-stat"): c.get_text(strip=True) for c in tr.find_all(["th", "td"]) if c.get("data-stat")}
        team_abbr = cells.get("team_name_abbr") or cells.get("team_id") or ""
        if team_abbr in ("2TM", "3TM", "4TM", "TOT"):
            by_id[pid] = {**cells, "_pid": pid, "_combined": True}
        else:
            canon = config.normalize_team(team_abbr)
            if canon:
                last_team[pid] = canon
            if pid not in by_id:
                by_id[pid] = {**cells, "_pid": pid, "_combined": False}
    # Assign current/latest team for traded players who have a 2TM/TOT combined stat line
    for pid, row in by_id.items():
        if row.get("_combined") and pid in last_team:
            row["_team"] = last_team[pid]
        else:
            row["_team"] = config.normalize_team(row.get("team_name_abbr") or row.get("team_id")) or ""
    return by_id


def fetch_player_stats(season: int) -> list[dict]:
    """Fetch combined per-game and advanced stats for every NBA player in `season`."""
    pg_soup = _fetch_soup(f"{config.BREF_BASE}/NBA_{season}_per_game.html")
    time.sleep(1.0)
    adv_soup = _fetch_soup(f"{config.BREF_BASE}/NBA_{season}_advanced.html")

    pg = _parse_player_table(pg_soup, "per_game_stats")
    adv = _parse_player_table(adv_soup, "advanced")

    out: list[dict] = []
    for pid, p in pg.items():
        a = adv.get(pid) or {}
        team = p.get("_team") or a.get("_team")
        if not team:
            continue
        name = p.get("name_display") or p.get("player") or a.get("name_display") or ""
        if not name or name == "League Average":
            continue
        out.append({
            "season": season,
            "player_id": pid,
            "name": name,
            "team": team,
            "pos": p.get("pos") or a.get("pos") or "",
            "age": _i(p.get("age") or a.get("age")),
            "games": _i(p.get("games") or a.get("games")) or 0,
            "games_started": _i(p.get("games_started") or a.get("games_started")) or 0,
            "mpg": _f(p.get("mp_per_g")) or 0.0,
            "mp": _i(a.get("mp")) or 0,
            "pts": _f(p.get("pts_per_g")) or 0.0,
            "trb": _f(p.get("trb_per_g")) or 0.0,
            "ast": _f(p.get("ast_per_g")) or 0.0,
            "stl": _f(p.get("stl_per_g")) or 0.0,
            "blk": _f(p.get("blk_per_g")) or 0.0,
            "tov": _f(p.get("tov_per_g")) or 0.0,
            "fg_pct": _f(p.get("fg_pct")),
            "fg3_pct": _f(p.get("fg3_pct")),
            "ft_pct": _f(p.get("ft_pct")),
            "per": _f(a.get("per")),
            "ts_pct": _f(a.get("ts_pct")),
            "usg_pct": _f(a.get("usg_pct")),
            "orb_pct": _f(a.get("orb_pct")),
            "drb_pct": _f(a.get("drb_pct")),
            "trb_pct": _f(a.get("trb_pct")),
            "ast_pct": _f(a.get("ast_pct")),
            "stl_pct": _f(a.get("stl_pct")),
            "blk_pct": _f(a.get("blk_pct")),
            "tov_pct": _f(a.get("tov_pct")),
            "ows": _f(a.get("ows")),
            "dws": _f(a.get("dws")),
            "ws": _f(a.get("ws")),
            "ws_per_48": _f(a.get("ws_per_48")),
            "obpm": _f(a.get("obpm")),
            "dbpm": _f(a.get("dbpm")),
            "bpm": _f(a.get("bpm")),
            "vorp": _f(a.get("vorp")),
        })
    return out
