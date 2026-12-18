"""ESPN NBA public JSON client: teams, season schedule, scoreboard, closing odds, injuries."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import requests

from .. import config

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
ET = ZoneInfo("America/New_York")


def _get(url: str, params: dict | None = None) -> dict:
    r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    return r.json()


def fetch_teams() -> list[dict]:
    data = _get(f"{config.ESPN_BASE}/teams", {"limit": 50})
    out: list[dict] = []
    for item in data["sports"][0]["leagues"][0]["teams"]:
        t = item["team"]
        abbr = config.normalize_team(t.get("abbreviation") or t.get("displayName"))
        if not abbr:
            continue
        logos = t.get("logos") or []
        out.append({
            "abbr": abbr,
            "espn_id": str(t["id"]),
            "name": t.get("displayName") or config.NBA_TEAMS[abbr][1],
            "logo": logos[0].get("href") if logos else None,
            "color": t.get("color"),
        })
    return out


def _parse_event(ev: dict, season: int) -> dict | None:
    comps = ev.get("competitions") or []
    if not comps:
        return None
    comp = comps[0]
    competitors = comp.get("competitors") or []
    if len(competitors) != 2:
        return None
    home = next((c for c in competitors if c.get("homeAway") == "home"), None)
    away = next((c for c in competitors if c.get("homeAway") == "away"), None)
    if not home or not away:
        return None
    h_abbr = config.normalize_team((home.get("team") or {}).get("abbreviation") or (home.get("team") or {}).get("displayName"))
    a_abbr = config.normalize_team((away.get("team") or {}).get("abbreviation") or (away.get("team") or {}).get("displayName"))
    if not h_abbr or not a_abbr:
        return None

    st_name = ((comp.get("status") or {}).get("type") or {}).get("name") or ""
    if "FINAL" in st_name:
        status = "final"
    elif "IN_PROGRESS" in st_name or "HALFTIME" in st_name or "END_PERIOD" in st_name:
        status = "live"
    else:
        status = "scheduled"

    def _score(c: dict) -> int | None:
        if status != "final":
            return None
        sc = c.get("score")
        if isinstance(sc, dict):
            val = sc.get("value")
            return int(round(val)) if val is not None else None
        try:
            return int(sc) if sc is not None and str(sc).strip() != "" else None
        except (TypeError, ValueError):
            return None

    iso = ev.get("date") or ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ET)
        game_date = dt.strftime("%Y-%m-%d")
    except Exception:
        game_date = iso[:10]

    return {
        "game_id": str(ev["id"]),
        "season": season,
        "game_date": game_date,
        "tipoff_utc": iso,
        "home_team": h_abbr,
        "away_team": a_abbr,
        "home_score": _score(home),
        "away_score": _score(away),
        "neutral": 1 if comp.get("neutralSite") else 0,
        "status": status,
    }


def fetch_season_schedule(season: int, team_ids: list[str]) -> list[dict]:
    """Fetch all regular-season games for `season` across the 30 NBA teams (deduplicated)."""
    games: dict[str, dict] = {}

    def _one(tid: str) -> list[dict]:
        try:
            data = _get(f"{config.ESPN_BASE}/teams/{tid}/schedule", {"season": season, "seasontype": 2})
        except Exception:
            return []
        res = []
        for ev in data.get("events") or []:
            g = _parse_event(ev, season)
            if g:
                res.append(g)
        return res

    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = [ex.submit(_one, tid) for tid in team_ids]
        for fut in as_completed(futs):
            for g in fut.result():
                prev = games.get(g["game_id"])
                if prev is None or (g["status"] == "final" and prev["status"] != "final"):
                    games[g["game_id"]] = g
    return sorted(games.values(), key=lambda x: (x["game_date"], x["tipoff_utc"], x["game_id"]))


def fetch_scoreboard(date_yyyymmdd: str, season: int) -> list[dict]:
    data = _get(f"{config.ESPN_BASE}/scoreboard", {"dates": date_yyyymmdd})
    out = []
    for ev in data.get("events") or []:
        g = _parse_event(ev, season)
        if g:
            out.append(g)
    return out


def fetch_game_odds(game_id: str) -> list[dict]:
    """Fetch historical/closing odds per provider for a game from ESPN core API."""
    try:
        data = _get(f"{config.ESPN_CORE}/events/{game_id}/competitions/{game_id}/odds")
    except Exception:
        return []
    out: list[dict] = []
    for it in data.get("items") or []:
        prov = ((it.get("provider") or {}).get("name") or "").strip()
        prov_l = prov.lower()
        if (
            not prov
            or prov_l in ("consensus", "teamrankings", "accuscore")
            or "live" in prov_l
            or "in-play" in prov_l
            or "in play" in prov_l
        ):
            continue
        h = it.get("homeTeamOdds") or {}
        a = it.get("awayTeamOdds") or {}
        spread = it.get("spread")
        ml_h = h.get("moneyLine")
        ml_a = a.get("moneyLine")
        # Sanity check American moneyline values
        if ml_h is not None and abs(float(ml_h)) < 100:
            ml_h = None
        if ml_a is not None and abs(float(ml_a)) < 100:
            ml_a = None
        open_sp = None
        if isinstance(h.get("open"), dict):
            pt = (h["open"].get("pointSpread") or {}).get("american")
            try:
                open_sp = float(pt) if pt is not None else None
            except (TypeError, ValueError):
                open_sp = None
        out.append({
            "game_id": game_id,
            "provider": prov,
            "spread_home": float(spread) if spread is not None else None,
            "ml_home": float(ml_h) if ml_h is not None else None,
            "ml_away": float(ml_a) if ml_a is not None else None,
            "total": float(it["overUnder"]) if it.get("overUnder") is not None else None,
            "open_spread_home": open_sp,
            "open_ml_home": None,
            "open_ml_away": None,
        })
    return out


def fetch_injuries() -> list[dict]:
    """Fetch current NBA injury report from ESPN (all statuses; model only adjusts for Out)."""
    data = _get(f"{config.ESPN_BASE}/injuries")
    now = datetime.now(timezone.utc).isoformat()
    out: list[dict] = []
    for team_block in data.get("injuries") or []:
        team = config.normalize_team(team_block.get("displayName"))
        if not team:
            continue
        for inj in team_block.get("injuries") or []:
            ath = inj.get("athlete") or {}
            name = (ath.get("displayName") or "").strip()
            if not name:
                continue
            headshot = (ath.get("headshot") or {}).get("href")
            pos = (ath.get("position") or {}).get("abbreviation") or ""
            status = (inj.get("status") or "").strip()
            fantasy = ((inj.get("details") or {}).get("fantasyStatus") or {}).get("abbreviation")
            if status.lower() == "out" and fantasy == "GTD":
                # ESPN lists some questionable/probable players as "Out" with a GTD fantasy status
                status = "Day-To-Day"
            comment = (inj.get("shortComment") or inj.get("longComment") or "").strip()
            out.append({
                "team": team,
                "player_name": name,
                "espn_player_id": str(ath.get("id") or ""),
                "position": pos,
                "status": status,
                "comment": comment,
                "headshot": headshot,
                "updated_at": now,
            })
    return out
