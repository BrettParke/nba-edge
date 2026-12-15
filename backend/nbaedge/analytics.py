"""Read-side analytics queries for the NBA Edge API."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config, ingest, model, oddsmath

ET = ZoneInfo("America/New_York")


def _active_season(conn: sqlite3.Connection, season: int | None = None) -> int:
    if season is not None:
        return season
    row = conn.execute("SELECT value FROM meta WHERE key = 'season'").fetchone()
    if row:
        return int(row["value"])
    return ingest.current_nba_season()


def _latest_odds(conn: sqlite3.Connection, game_id: str) -> dict | None:
    r = conn.execute(
        """SELECT * FROM odds_snapshots WHERE game_id = ?
           ORDER BY captured_at DESC LIMIT 1""",
        (game_id,),
    ).fetchone()
    if r:
        return dict(r)
    c = conn.execute(
        """SELECT AVG(spread_home) AS spread_home, AVG(ml_home) AS ml_home,
                  AVG(ml_away) AS ml_away, AVG(total) AS total
           FROM closing_odds WHERE game_id = ?""",
        (game_id,),
    ).fetchone()
    if c and (c["spread_home"] is not None or c["ml_home"] is not None):
        return {
            "book": "close",
            "spread_home": round(c["spread_home"], 1) if c["spread_home"] is not None else None,
            "spread_home_price": -110.0,
            "spread_away_price": -110.0,
            "ml_home": round(c["ml_home"]) if c["ml_home"] is not None else None,
            "ml_away": round(c["ml_away"]) if c["ml_away"] is not None else None,
            "total": round(c["total"], 1) if c["total"] is not None else None,
        }
    return None


def _evaluate_game(g: dict, proj: dict | None, odds: dict | None, teams: dict[str, dict], tstats: dict[str, dict]) -> dict:
    ht, at = g["home_team"], g["away_team"]
    h_info = teams.get(ht, {"abbr": ht, "name": ht})
    a_info = teams.get(at, {"abbr": at, "name": at})
    h_st = tstats.get(ht, {})
    a_st = tstats.get(at, {})

    spread_play = None
    ml_play = None
    spread_edge = None
    home_ml_edge = None
    away_ml_edge = None
    target_ml_home = None
    target_ml_away = None

    if proj and odds:
        if odds.get("spread_home") is not None:
            raw_edge = round(proj["proj_margin"] + odds["spread_home"], 1)
            spread_edge = raw_edge
            if abs(raw_edge) >= config.SPREAD_EDGE_MIN:
                side = "home" if raw_edge > 0 else "away"
                team = ht if side == "home" else at
                line = odds["spread_home"] if side == "home" else -odds["spread_home"]
                spread_play = {"side": side, "team": team, "line": line, "edge": round(abs(raw_edge), 1)}

        ml_h, ml_a = odds.get("ml_home"), odds.get("ml_away")
        if ml_h is not None and ml_a is not None:
            home_ml_edge = oddsmath.prob_edge_pct(proj["home_win_prob"], ml_h, ml_a)
            away_ml_edge = oddsmath.prob_edge_pct(proj["away_win_prob"], ml_a, ml_h)
            target_ml_home = oddsmath.target_price(proj["home_win_prob"], ml_a, config.ML_EDGE_MIN_PCT)
            target_ml_away = oddsmath.target_price(proj["away_win_prob"], ml_h, config.ML_EDGE_MIN_PCT)
            cands = []
            if home_ml_edge is not None and home_ml_edge >= config.ML_EDGE_MIN_PCT and config.ML_MIN_PRICE <= ml_h <= config.ML_MAX_PRICE:
                cands.append({"side": "home", "team": ht, "price": round(ml_h), "model_ml": proj["model_ml_home"], "edge_pct": home_ml_edge})
            if away_ml_edge is not None and away_ml_edge >= config.ML_EDGE_MIN_PCT and config.ML_MIN_PRICE <= ml_a <= config.ML_MAX_PRICE:
                cands.append({"side": "away", "team": at, "price": round(ml_a), "model_ml": proj["model_ml_away"], "edge_pct": away_ml_edge})
            if cands:
                ml_play = max(cands, key=lambda x: x["edge_pct"])

    return {
        "game_id": g["game_id"],
        "game_date": g["game_date"],
        "tipoff_utc": g["tipoff_utc"],
        "status": g["status"],
        "neutral": bool(g["neutral"]),
        "home_score": g["home_score"],
        "away_score": g["away_score"],
        "home": {
            "abbr": ht,
            "name": h_info.get("name", ht),
            "logo": h_info.get("logo"),
            "record": f"{h_st.get('wins', 0)}-{h_st.get('losses', 0)}" if h_st.get("wins") is not None else "",
            "power_score": h_st.get("power_score"),
            "rest_days": g["home_rest_days"],
            "b2b": bool(g["home_b2b"]),
            "three_in_4": bool(g["home_3in4"]),
        },
        "away": {
            "abbr": at,
            "name": a_info.get("name", at),
            "logo": a_info.get("logo"),
            "record": f"{a_st.get('wins', 0)}-{a_st.get('losses', 0)}" if a_st.get("wins") is not None else "",
            "power_score": a_st.get("power_score"),
            "rest_days": g["away_rest_days"],
            "b2b": bool(g["away_b2b"]),
            "three_in_4": bool(g["away_3in4"]),
        },
        "projection": {
            "proj_margin": proj["proj_margin"],
            "proj_spread_home": proj["proj_spread_home"],
            "home_win_prob": proj["home_win_prob"],
            "away_win_prob": proj["away_win_prob"],
            "model_ml_home": proj["model_ml_home"],
            "model_ml_away": proj["model_ml_away"],
            "home_rating": proj["home_rating"],
            "away_rating": proj["away_rating"],
            "hca_pts": proj["hca_pts"],
            "rest_adj_pts": proj["rest_adj_pts"],
            "injury_adj_pts": proj["injury_adj_pts"],
        } if proj else None,
        "odds": {
            "book": odds.get("book", "fanduel"),
            "spread_home": odds.get("spread_home"),
            "spread_home_price": odds.get("spread_home_price"),
            "spread_away_price": odds.get("spread_away_price"),
            "ml_home": odds.get("ml_home"),
            "ml_away": odds.get("ml_away"),
            "total": odds.get("total"),
        } if odds else None,
        "edges": {
            "spread_edge_home": spread_edge,
            "home_ml_edge_pct": home_ml_edge,
            "away_ml_edge_pct": away_ml_edge,
            "target_ml_home": target_ml_home,
            "target_ml_away": target_ml_away,
            "spread_play": spread_play,
            "ml_play": ml_play,
        },
    }


def get_slate(conn: sqlite3.Connection, target_date: str | None = None, season: int | None = None) -> dict:
    s = _active_season(conn, season)
    today_et = datetime.now(ET).strftime("%Y-%m-%d")

    dates = [
        r["game_date"] for r in conn.execute(
            "SELECT DISTINCT game_date FROM games WHERE season = ? ORDER BY game_date", (s,)
        ).fetchall()
    ]
    if target_date is None:
        upcoming_dates = [d for d in dates if d >= today_et]
        target_date = upcoming_dates[0] if upcoming_dates else (dates[-1] if dates else today_et)

    teams = {r["abbr"]: dict(r) for r in conn.execute("SELECT * FROM teams").fetchall()}
    tstats = {r["team"]: dict(r) for r in conn.execute("SELECT * FROM team_stats WHERE season = ?", (s,)).fetchall()}
    projs = {r["game_id"]: dict(r) for r in conn.execute("SELECT * FROM projections WHERE season = ?", (s,)).fetchall()}

    games_rows = conn.execute(
        "SELECT * FROM games WHERE season = ? AND game_date = ? ORDER BY tipoff_utc, game_id",
        (s, target_date),
    ).fetchall()

    games = []
    for gr in games_rows:
        g = dict(gr)
        odds = _latest_odds(conn, g["game_id"])
        games.append(_evaluate_game(g, projs.get(g["game_id"]), odds, teams, tstats))

    # Sort games with plays first, then by tipoff
    games.sort(key=lambda x: (
        not (x["edges"]["spread_play"] or x["edges"]["ml_play"]),
        x["tipoff_utc"],
    ))

    last_ref = conn.execute("SELECT value FROM meta WHERE key = 'last_refresh'").fetchone()
    # Provide a tight window of dates around target_date
    idx = dates.index(target_date) if target_date in dates else len(dates) - 1
    window = dates[max(0, idx - 4):min(len(dates), idx + 6)] if dates else [target_date]

    return {
        "season": s,
        "date": target_date,
        "available_dates": window,
        "last_refresh": last_ref["value"] if last_ref else None,
        "refresh_enabled": bool(config.ALLOW_UNAUTH_REFRESH),
        "games": games,
        "plays_count": sum(1 for g in games if g["edges"]["spread_play"] or g["edges"]["ml_play"]),
    }


def get_game_detail(conn: sqlite3.Connection, game_id: str) -> dict | None:
    gr = conn.execute("SELECT * FROM games WHERE game_id = ?", (game_id,)).fetchone()
    if not gr:
        return None
    g = dict(gr)
    s = g["season"]
    teams = {r["abbr"]: dict(r) for r in conn.execute("SELECT * FROM teams").fetchall()}
    tstats = {r["team"]: dict(r) for r in conn.execute("SELECT * FROM team_stats WHERE season = ?", (s,)).fetchall()}
    pr = conn.execute("SELECT * FROM projections WHERE game_id = ?", (game_id,)).fetchone()
    proj = dict(pr) if pr else None
    odds = _latest_odds(conn, game_id)
    base = _evaluate_game(g, proj, odds, teams, tstats)

    details = json.loads(proj["details_json"]) if (proj and proj.get("details_json")) else {}
    if not details:
        _, h_injs = model.team_injury_impact(conn, s, g["home_team"])
        _, a_injs = model.team_injury_impact(conn, s, g["away_team"])
        details = {"home_injuries": h_injs, "away_injuries": a_injs}

    snaps = [
        dict(r) for r in conn.execute(
            """SELECT captured_at, book, spread_home, ml_home, ml_away, total
               FROM odds_snapshots WHERE game_id = ? ORDER BY captured_at ASC""",
            (game_id,),
        ).fetchall()
    ]

    # Top 5 rated players per team
    def _top_players(team: str) -> list[dict]:
        return [
            dict(r) for r in conn.execute(
                """SELECT player_id, name, pos, mpg, pts, trb, ast, bpm,
                          offense_score, defense_score, two_way_score, best_player_score, tier
                   FROM player_stats WHERE season = ? AND team = ?
                   ORDER BY best_player_score DESC LIMIT 5""",
                (s, team),
            ).fetchall()
        ]

    base["home_stats"] = tstats.get(g["home_team"])
    base["away_stats"] = tstats.get(g["away_team"])
    base["home_injuries"] = details.get("home_injuries", [])
    base["away_injuries"] = details.get("away_injuries", [])
    base["home_top_players"] = _top_players(g["home_team"])
    base["away_top_players"] = _top_players(g["away_team"])
    base["line_history"] = snaps
    return base


def get_players(
    conn: sqlite3.Connection,
    season: int | None = None,
    team: str | None = None,
    pos: str | None = None,
    qualified_only: bool = False,
    q: str | None = None,
    sort_by: str = "best_player_score",
) -> dict:
    s = _active_season(conn, season)
    allowed_sorts = {
        "best_player_score", "offense_score", "defense_score",
        "two_way_score", "workload_score", "pts", "bpm", "vorp", "per",
    }
    col = sort_by if sort_by in allowed_sorts else "best_player_score"

    clauses = ["season = ?"]
    params: list = [s]
    if team and team != "ALL":
        clauses.append("team = ?")
        params.append(team.upper())
    if pos and pos != "ALL":
        clauses.append("pos LIKE ?")
        params.append(f"{pos.upper()}%")
    if qualified_only:
        clauses.append("qualified = 1")
    if q:
        clauses.append("LOWER(name) LIKE ?")
        params.append(f"%{q.lower().strip()}%")

    sql = f"""SELECT player_id, name, team, pos, age, games, games_started, mpg, pts, trb, ast, stl, blk,
                     ts_pct, per, bpm, vorp, offense_score, defense_score, two_way_score,
                     best_player_score, workload_score, tier, qualified, pos_rank, overall_rank
              FROM player_stats
              WHERE {' AND '.join(clauses)}
              ORDER BY {col} DESC NULLS LAST"""
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    return {"season": s, "count": len(rows), "players": rows}


def compare_players(conn: sqlite3.Connection, player_a: str, player_b: str, season: int | None = None) -> dict | None:
    s = _active_season(conn, season)

    def _load(pid: str) -> dict | None:
        r = conn.execute(
            "SELECT * FROM player_stats WHERE season = ? AND player_id = ?", (s, pid)
        ).fetchone()
        if not r:
            return None
        d = dict(r)
        d["percentiles"] = json.loads(d.pop("pct_json") or "{}")
        d["strengths"] = json.loads(d.pop("strengths_json") or "[]")
        d["weaknesses"] = json.loads(d.pop("weaknesses_json") or "[]")
        return d

    a, b = _load(player_a), _load(player_b)
    if not a or not b:
        return None
    diff = round((a["best_player_score"] or 0) - (b["best_player_score"] or 0), 1)
    winner = a["name"] if diff > 0 else (b["name"] if diff < 0 else "Tie")
    return {
        "season": s,
        "player_a": a,
        "player_b": b,
        "winner": winner,
        "score_diff": abs(diff),
    }


def get_teams_and_awards(conn: sqlite3.Connection, season: int | None = None) -> dict:
    s = _active_season(conn, season)
    teams = [
        dict(r) for r in conn.execute(
            """SELECT ts.*, t.name, t.conference, t.division, t.logo
               FROM team_stats ts
               JOIN teams t ON t.abbr = ts.team
               WHERE ts.season = ?
               ORDER BY ts.power_score DESC""",
            (s,),
        ).fetchall()
    ]
    mvp = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, team, pos, pts, trb, ast, bpm, vorp, best_player_score, mvp_score
               FROM player_stats WHERE season = ? AND qualified = 1
               ORDER BY mvp_score DESC LIMIT 10""",
            (s,),
        ).fetchall()
    ]
    dpoy = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, team, pos, stl, blk, dbpm, defense_score, dpoy_score
               FROM player_stats WHERE season = ? AND qualified = 1
               ORDER BY dpoy_score DESC LIMIT 10""",
            (s,),
        ).fetchall()
    ]
    smoy = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, team, pos, games, games_started, pts, mpg, best_player_score, smoy_score
               FROM player_stats WHERE season = ? AND smoy_score > 0
               ORDER BY smoy_score DESC LIMIT 10""",
            (s,),
        ).fetchall()
    ]
    return {"season": s, "teams": teams, "awards": {"mvp": mvp, "dpoy": dpoy, "smoy": smoy}}


def get_model_summary(conn: sqlite3.Connection, season: int | None = None) -> dict:
    s = _active_season(conn, season)
    bt = model.run_walk_forward_backtest(conn, s)
    picks = [
        dict(r) for r in conn.execute(
            """SELECT pk.*, g.game_date, g.home_team, g.away_team, g.home_score, g.away_score, g.status
               FROM picks pk JOIN games g ON g.game_id = pk.game_id
               WHERE g.season = ?
               ORDER BY pk.logged_at DESC LIMIT 50""",
            (s,),
        ).fetchall()
    ]
    clv_vals = [p["clv"] for p in picks if p["clv"] is not None]
    return {
        "season": s,
        "backtest": bt,
        "logged_picks": picks,
        "avg_clv": round(sum(clv_vals) / len(clv_vals), 2) if clv_vals else None,
        "thresholds": {
            "spread_edge_min": config.SPREAD_EDGE_MIN,
            "ml_edge_min_pct": config.ML_EDGE_MIN_PCT,
            "ml_min_price": config.ML_MIN_PRICE,
            "ml_max_price": config.ML_MAX_PRICE,
            "hca_pts": config.HCA_POINTS,
            "b2b_penalty_pts": config.B2B_PENALTY,
        },
    }
