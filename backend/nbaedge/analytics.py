"""Read-side analytics queries for the NBA Edge API."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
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


def _game_logged_picks(conn: sqlite3.Connection, game: dict, today_et: str) -> list[dict] | None:
    if game["game_date"] >= today_et and game["status"] not in ("live", "final"):
        return None
    return [
        {**dict(row), "team": game["home_team"] if row["side"] == "home" else game["away_team"]}
        for row in conn.execute(
            """SELECT id, market, side, line, price, result FROM picks
               WHERE game_id = ? ORDER BY market DESC, id""",
            (game["game_id"],),
        )
    ]


def _evaluate_game(
    g: dict, proj: dict | None, odds: dict | None, teams: dict[str, dict], tstats: dict[str, dict],
    logged_picks: list[dict] | None,
) -> dict:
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

    if proj and odds and logged_picks is None:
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
        "logged_picks": logged_picks,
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
    today_et = datetime.now(ET).date()
    dates = [(today_et + timedelta(days=offset)).isoformat() for offset in (-1, 0, 1)]
    if target_date is None:
        target_date = today_et.isoformat()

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
        logged_picks = _game_logged_picks(conn, g, today_et.isoformat())
        games.append(_evaluate_game(g, projs.get(g["game_id"]), odds, teams, tstats, logged_picks))

    # Sort games with plays first, then by tipoff
    def has_picks(game: dict) -> bool:
        return bool(game["logged_picks"] or game["edges"]["spread_play"] or game["edges"]["ml_play"])

    games.sort(key=lambda x: (
        not has_picks(x),
        x["tipoff_utc"],
    ))

    last_ref = conn.execute("SELECT value FROM meta WHERE key = 'last_refresh'").fetchone()

    return {
        "season": s,
        "date": target_date,
        "available_dates": dates,
        "last_refresh": last_ref["value"] if last_ref else None,
        "refresh_enabled": bool(config.ALLOW_UNAUTH_REFRESH),
        "games": games,
        "plays_count": sum(1 for g in games if has_picks(g)),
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
    logged_picks = _game_logged_picks(conn, g, datetime.now(ET).date().isoformat())
    base = _evaluate_game(g, proj, odds, teams, tstats, logged_picks)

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

    def _attach_player_ids(team: str, injs: list[dict]) -> list[dict]:
        if not injs or all(x.get("player_id") for x in injs):
            return injs
        rows = conn.execute(
            "SELECT player_id, name FROM player_stats WHERE season = ? AND team = ?",
            (s, team),
        ).fetchall()
        by_name = {model._norm_name(r["name"]): r["player_id"] for r in rows}
        return [
            {**x, "player_id": x.get("player_id") or by_name.get(model._norm_name(x.get("player_name", "")))}
            for x in injs
        ]

    base["home_stats"] = tstats.get(g["home_team"])
    base["away_stats"] = tstats.get(g["away_team"])
    base["home_injuries"] = _attach_player_ids(g["home_team"], details.get("home_injuries", []))
    base["away_injuries"] = _attach_player_ids(g["away_team"], details.get("away_injuries", []))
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


def _load_player(conn: sqlite3.Connection, season: int, player_id: str) -> dict | None:
    r = conn.execute(
        "SELECT * FROM player_stats WHERE season = ? AND player_id = ?", (season, player_id)
    ).fetchone()
    if not r:
        return None
    d = dict(r)
    d["percentiles"] = json.loads(d.pop("pct_json") or "{}")
    d["strengths"] = json.loads(d.pop("strengths_json") or "[]")
    d["weaknesses"] = json.loads(d.pop("weaknesses_json") or "[]")
    return d


def _team_upcoming_games(
    conn: sqlite3.Connection,
    season: int,
    team: str,
    teams: dict[str, dict],
    limit: int = 8,
) -> list[dict]:
    rows = conn.execute(
        """SELECT g.*, p.proj_spread_home, p.model_ml_home, p.model_ml_away
           FROM games g
           LEFT JOIN projections p ON p.game_id = g.game_id
           WHERE g.season = ? AND g.status != 'final'
             AND (g.home_team = ? OR g.away_team = ?)
           ORDER BY g.game_date ASC, g.tipoff_utc ASC
           LIMIT ?""",
        (season, team, team, limit),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        is_home = r["home_team"] == team
        opp = r["away_team"] if is_home else r["home_team"]
        opp_info = teams.get(opp, {"abbr": opp, "name": opp})
        odds = _latest_odds(conn, r["game_id"])
        proj_sp = r["proj_spread_home"]
        fd_sp = odds.get("spread_home") if odds else None
        out.append({
            "game_id": r["game_id"],
            "game_date": r["game_date"],
            "tipoff_utc": r["tipoff_utc"],
            "status": r["status"],
            "is_home": is_home,
            "opponent": opp,
            "opponent_name": opp_info.get("name", opp),
            "opponent_logo": opp_info.get("logo"),
            "proj_spread_team": round(proj_sp if is_home else -proj_sp, 1) if proj_sp is not None else None,
            "fd_spread_team": round(fd_sp if is_home else -fd_sp, 1) if fd_sp is not None else None,
            "model_ml_team": (r["model_ml_home"] if is_home else r["model_ml_away"]),
            "fd_ml_team": (odds.get("ml_home") if is_home else odds.get("ml_away")) if odds else None,
        })
    return out


def get_player_profile(conn: sqlite3.Connection, player_id: str, season: int | None = None) -> dict | None:
    s = _active_season(conn, season)
    player = _load_player(conn, s, player_id)
    if not player:
        return None

    team_abbr = player["team"]
    teams = {r["abbr"]: dict(r) for r in conn.execute("SELECT * FROM teams").fetchall()}
    t_row = conn.execute(
        """SELECT ts.*, t.abbr, t.name, t.conference, t.division, t.logo
           FROM teams t
           LEFT JOIN team_stats ts ON ts.team = t.abbr AND ts.season = ?
           WHERE t.abbr = ?""",
        (s, team_abbr),
    ).fetchone()
    team_info = dict(t_row) if t_row else {"abbr": team_abbr, "team": team_abbr, "name": team_abbr}

    _, team_injs = model.team_injury_impact(conn, s, team_abbr)
    norm_target = model._norm_name(player["name"])
    injury = next(
        (x for x in team_injs if x.get("player_id") == player_id or model._norm_name(x.get("player_name", "")) == norm_target),
        None,
    )

    teammates = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, pos, mpg, pts, trb, ast, best_player_score, tier
               FROM player_stats
               WHERE season = ? AND team = ? AND player_id != ?
               ORDER BY best_player_score DESC NULLS LAST
               LIMIT 6""",
            (s, team_abbr, player_id),
        ).fetchall()
    ]

    def _award_rank(col: str, extra_where: str) -> int | None:
        ids = [
            r["player_id"] for r in conn.execute(
                f"SELECT player_id FROM player_stats WHERE season = ? AND {extra_where} ORDER BY {col} DESC LIMIT 15",
                (s,),
            ).fetchall()
        ]
        return ids.index(player_id) + 1 if player_id in ids else None

    award_ranks = {
        "mvp": _award_rank("mvp_score", "qualified = 1"),
        "dpoy": _award_rank("dpoy_score", "qualified = 1"),
        "smoy": _award_rank("smoy_score", "smoy_score > 0"),
    }

    return {
        "season": s,
        "player": player,
        "team": team_info,
        "injury": injury,
        "teammates": teammates,
        "upcoming_games": _team_upcoming_games(conn, s, team_abbr, teams, limit=5),
        "award_ranks": award_ranks,
    }


def get_team_profile(conn: sqlite3.Connection, team_abbr: str, season: int | None = None) -> dict | None:
    s = _active_season(conn, season)
    base = get_team_roster(conn, team_abbr, season=s)
    if not base:
        return None

    abbr = base["team"]["abbr"]
    teams = {r["abbr"]: dict(r) for r in conn.execute("SELECT * FROM teams").fetchall()}
    ts_row = conn.execute(
        "SELECT * FROM team_stats WHERE season = ? AND team = ?", (s, abbr)
    ).fetchone()
    if ts_row:
        ts_dict = dict(ts_row)
        for k in (
            "pace", "efg_pct", "tov_pct", "orb_pct", "ft_fga",
            "opp_efg_pct", "opp_tov_pct", "drb_pct", "opp_ft_fga",
        ):
            base["team"][k] = ts_dict.get(k)

    _, injuries = model.team_injury_impact(conn, s, abbr)

    final_rows = conn.execute(
        """SELECT g.*,
                  (SELECT AVG(co.spread_home) FROM closing_odds co
                   WHERE co.game_id = g.game_id
                     AND LOWER(co.provider) NOT LIKE '%live%'
                     AND LOWER(co.provider) NOT LIKE '%in-play%'
                     AND LOWER(co.provider) NOT LIKE '%in play%') AS close_spread_home
           FROM games g
           WHERE g.season = ? AND g.status = 'final'
             AND g.home_score IS NOT NULL AND g.away_score IS NOT NULL
             AND (g.home_team = ? OR g.away_team = ?)
           ORDER BY g.game_date DESC, g.tipoff_utc DESC""",
        (s, abbr, abbr),
    ).fetchall()

    ats_w = ats_l = ats_p = 0
    recent_games: list[dict] = []
    for idx, r in enumerate(final_rows):
        is_home = r["home_team"] == abbr
        opp = r["away_team"] if is_home else r["home_team"]
        opp_info = teams.get(opp, {"abbr": opp, "name": opp})
        t_score = r["home_score"] if is_home else r["away_score"]
        o_score = r["away_score"] if is_home else r["home_score"]
        margin = t_score - o_score
        close_home = r["close_spread_home"]
        close_team_raw = (close_home if is_home else -close_home) if close_home is not None else None
        close_team = round(close_team_raw, 1) if close_team_raw is not None else None
        ats_res = None
        if close_team_raw is not None:
            cover = margin + close_team_raw
            if abs(cover) < 1e-6:
                ats_res = "P"
                ats_p += 1
            elif cover > 0:
                ats_res = "W"
                ats_w += 1
            else:
                ats_res = "L"
                ats_l += 1
        if idx < 10:
            recent_games.append({
                "game_id": r["game_id"],
                "game_date": r["game_date"],
                "is_home": is_home,
                "opponent": opp,
                "opponent_name": opp_info.get("name", opp),
                "opponent_logo": opp_info.get("logo"),
                "team_score": t_score,
                "opp_score": o_score,
                "margin": margin,
                "result": "W" if margin > 0 else "L",
                "close_spread_team": close_team,
                "ats_result": ats_res,
            })

    return {
        "season": s,
        "team": base["team"],
        "teams": base["teams"],
        "ats_record": {"wins": ats_w, "losses": ats_l, "pushes": ats_p},
        "roster": base["roster"],
        "injuries": injuries,
        "upcoming_games": _team_upcoming_games(conn, s, abbr, teams, limit=8),
        "recent_games": recent_games,
    }


def _rank_map(rows: list[dict], key_fn) -> dict[str, int]:
    """Return 1-based rank map (1 = highest key_fn value) keyed by `team` or `player_id`."""
    ordered = sorted(rows, key=key_fn, reverse=True)
    id_field = "team" if ordered and "team" in ordered[0] and "player_id" not in ordered[0] else "player_id"
    return {r[id_field]: idx for idx, r in enumerate(ordered, start=1)}


def _enrich_team_rankings(teams: list[dict]) -> list[dict]:
    if not teams:
        return teams
    off_rk = _rank_map(
        teams,
        lambda r: (
            r["off_score"] if r.get("off_score") is not None else -1e9,
            r["off_rtg"] if r.get("off_rtg") is not None else -1e9,
        ),
    )
    def_rk = _rank_map(
        teams,
        lambda r: (
            r["def_score"] if r.get("def_score") is not None else -1e9,
            -(r["def_rtg"] if r.get("def_rtg") is not None else 1e9),
        ),
    )
    two_way_rk = _rank_map(
        teams,
        lambda r: (
            ((r["off_score"] or 0.0) + (r["def_score"] or 0.0))
            if (r.get("off_score") is not None and r.get("def_score") is not None)
            else -(off_rk[r["team"]] + def_rk[r["team"]]),
            r["power_score"] if r.get("power_score") is not None else -1e9,
        ),
    )
    for idx, t in enumerate(teams, start=1):
        w, l = t.get("wins"), t.get("losses")
        t["power_rank"] = idx
        t["win_pct"] = round(w / (w + l), 3) if (w is not None and l is not None and (w + l) > 0) else None
        t["off_rank"] = off_rk[t["team"]]
        t["def_rank"] = def_rk[t["team"]]
        t["two_way_rank"] = two_way_rk[t["team"]]
    return teams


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
    _enrich_team_rankings(teams)
    best_offense = [
        {
            "rank": t["off_rank"],
            "team": t["team"],
            "name": t["name"],
            "logo": t.get("logo"),
            "off_score": t.get("off_score"),
            "off_rtg": t.get("off_rtg"),
        }
        for t in sorted(teams, key=lambda r: r["off_rank"])[:10]
    ]
    best_defense = [
        {
            "rank": t["def_rank"],
            "team": t["team"],
            "name": t["name"],
            "logo": t.get("logo"),
            "def_score": t.get("def_score"),
            "def_rtg": t.get("def_rtg"),
        }
        for t in sorted(teams, key=lambda r: r["def_rank"])[:10]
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
    return {
        "season": s,
        "teams": teams,
        "best_offense": best_offense,
        "best_defense": best_defense,
        "awards": {"mvp": mvp, "dpoy": dpoy, "smoy": smoy},
    }


def get_team_outlook(conn: sqlite3.Connection, season: int | None = None) -> dict:
    """Compute Last-10 form and 82-game schedule-adjusted projections by conference (TikTok Part 2)."""
    s = _active_season(conn, season)
    team_rows = [
        dict(r) for r in conn.execute(
            """SELECT t.abbr AS team, t.name, t.conference, t.division, t.logo,
                      ts.wins, ts.losses, ts.srs, ts.net_rtg, ts.power_score
               FROM teams t
               LEFT JOIN team_stats ts ON ts.team = t.abbr AND ts.season = ?""",
            (s,),
        ).fetchall()
    ]
    games_rows = conn.execute(
        """SELECT game_date, home_team, away_team, home_score, away_score, neutral, status
           FROM games WHERE season = ?
           ORDER BY game_date ASC, tipoff_utc ASC, game_id ASC""",
        (s,),
    ).fetchall()

    # Track completed game history per team
    history: dict[str, list[tuple[bool, int]]] = {}
    remaining_games: list[dict] = []
    for g in games_rows:
        if g["status"] == "final" and g["home_score"] is not None and g["away_score"] is not None:
            margin = int(g["home_score"]) - int(g["away_score"])
            history.setdefault(g["home_team"], []).append((margin > 0, margin))
            history.setdefault(g["away_team"], []).append((margin < 0, -margin))
        else:
            remaining_games.append(dict(g))

    # Rating used for schedule projections (SRS preferred, fallback to Net Rating)
    rating: dict[str, float] = {}
    for t in team_rows:
        r_val = t["srs"] if t["srs"] is not None else (t["net_rtg"] if t["net_rtg"] is not None else 0.0)
        rating[t["team"]] = float(r_val)

    # Expected wins over remaining scheduled games
    exp_rem_wins: dict[str, float] = {t["team"]: 0.0 for t in team_rows}
    sched_rem_count: dict[str, int] = {t["team"]: 0 for t in team_rows}
    rem_sos_sum: dict[str, float] = {t["team"]: 0.0 for t in team_rows}
    for g in remaining_games:
        ht, at = g["home_team"], g["away_team"]
        if ht not in rating or at not in rating:
            continue
        hca = 0.0 if g.get("neutral") else config.HCA_POINTS
        proj_margin = (rating[ht] - rating[at]) + hca
        p_home = oddsmath.win_prob_from_margin(proj_margin, config.MARGIN_SD)
        exp_rem_wins[ht] += p_home
        exp_rem_wins[at] += 1.0 - p_home
        sched_rem_count[ht] += 1
        sched_rem_count[at] += 1
        rem_sos_sum[ht] += rating[at]
        rem_sos_sum[at] += rating[ht]

    entries: list[dict] = []
    for t in team_rows:
        abbr = t["team"]
        hist = history.get(abbr, [])
        wins = t["wins"] if t["wins"] is not None else sum(1 for w, _ in hist if w)
        losses = t["losses"] if t["losses"] is not None else sum(1 for w, _ in hist if not w)
        played = wins + losses
        total_rem = max(0, 82 - played)

        recent = hist[-10:]
        l10_w = sum(1 for w, _ in recent if w)
        l10_l = len(recent) - l10_w
        l10_margin = round(sum(m for _, m in recent) / len(recent), 1) if recent else None

        neutral_wp = oddsmath.win_prob_from_margin(rating[abbr], config.MARGIN_SD)
        sched_rem = sched_rem_count[abbr]
        if sched_rem > 0 and total_rem > 0:
            if sched_rem >= total_rem:
                rem_w = exp_rem_wins[abbr] * (total_rem / sched_rem)
            else:
                rem_w = exp_rem_wins[abbr] + (total_rem - sched_rem) * neutral_wp
        else:
            rem_w = total_rem * neutral_wp

        proj_w_raw = wins + rem_w
        proj_w_exact = round(proj_w_raw, 1)
        proj_w = min(82, max(wins, int(round(proj_w_raw))))
        proj_l = 82 - proj_w
        rem_sos = round(rem_sos_sum[abbr] / sched_rem, 2) if sched_rem > 0 else None

        entries.append({
            "team": abbr,
            "name": t["name"],
            "conference": t["conference"],
            "division": t["division"],
            "logo": t["logo"],
            "wins": wins,
            "losses": losses,
            "record": f"{wins}-{losses}",
            "last10_w": l10_w,
            "last10_l": l10_l,
            "last10": f"{l10_w}-{l10_l}" if recent else "—",
            "last10_margin": l10_margin,
            "srs": t["srs"],
            "net_rtg": t["net_rtg"],
            "remaining_games": total_rem,
            "rem_sos": rem_sos,
            "_proj_w_raw": proj_w_raw,
            "proj_w_exact": proj_w_exact,
            "proj_w": proj_w,
            "proj_l": proj_l,
        })

    def _seed_conf(conf_name: str) -> list[dict]:
        conf_list = [e for e in entries if e["conference"] == conf_name]
        conf_list.sort(
            key=lambda e: (
                e["_proj_w_raw"],
                e["srs"] if e["srs"] is not None else -1e9,
                e["wins"] / max(e["wins"] + e["losses"], 1),
            ),
            reverse=True,
        )
        for idx, e in enumerate(conf_list, start=1):
            e.pop("_proj_w_raw", None)
            e["seed"] = idx
            if idx <= 6:
                e["outlook"] = "Playoffs"
            elif idx <= 10:
                e["outlook"] = "Play-In"
            else:
                e["outlook"] = "Lottery"
        return conf_list

    return {
        "season": s,
        "east": _seed_conf("East"),
        "west": _seed_conf("West"),
    }


def get_team_roster(conn: sqlite3.Connection, team: str, season: int | None = None) -> dict | None:
    """Return team summary and full roster sorted by Overall rating with Team Rank & League Rank."""
    s = _active_season(conn, season)
    code = team.strip().upper()
    trow = conn.execute(
        "SELECT * FROM teams WHERE UPPER(abbr) = ? OR UPPER(bref_abbr) = ?",
        (code, code),
    ).fetchone()
    if not trow:
        return None
    abbr = trow["abbr"]

    # Ranked team stats + outlook for header banner and team selector
    team_rows = [
        dict(r) for r in conn.execute(
            """SELECT ts.*, t.name, t.conference, t.division, t.logo
               FROM team_stats ts
               JOIN teams t ON t.abbr = ts.team
               WHERE ts.season = ?
               ORDER BY ts.power_score DESC""",
            (s,),
        ).fetchall()
    ]
    _enrich_team_rankings(team_rows)
    team_by_abbr = {r["team"]: r for r in team_rows}

    outlook_data = get_team_outlook(conn, season=s)
    outlook_by_abbr = {e["team"]: e for e in outlook_data["east"] + outlook_data["west"]}

    t_summary = dict(team_by_abbr.get(abbr) or {})
    o_summary = outlook_by_abbr.get(abbr) or {}
    wins = t_summary.get("wins") if t_summary.get("wins") is not None else o_summary.get("wins", 0)
    losses = t_summary.get("losses") if t_summary.get("losses") is not None else o_summary.get("losses", 0)

    summary = {
        "abbr": abbr,
        "name": trow["name"],
        "conference": trow["conference"],
        "division": trow["division"],
        "logo": trow["logo"],
        "wins": wins,
        "losses": losses,
        "record": f"{wins}-{losses}",
        "power_rank": t_summary.get("power_rank"),
        "off_rank": t_summary.get("off_rank"),
        "def_rank": t_summary.get("def_rank"),
        "two_way_rank": t_summary.get("two_way_rank"),
        "power_score": t_summary.get("power_score"),
        "off_score": t_summary.get("off_score"),
        "def_score": t_summary.get("def_score"),
        "off_rtg": t_summary.get("off_rtg"),
        "def_rtg": t_summary.get("def_rtg"),
        "net_rtg": t_summary.get("net_rtg"),
        "srs": t_summary.get("srs"),
        "seed": o_summary.get("seed"),
        "proj_w": o_summary.get("proj_w"),
        "proj_l": o_summary.get("proj_l"),
        "outlook": o_summary.get("outlook"),
        "last10": o_summary.get("last10"),
        "last10_margin": o_summary.get("last10_margin"),
    }

    # League-wide overall rank fallback if overall_rank column is unset
    all_pids = conn.execute(
        """SELECT player_id, overall_rank FROM player_stats
           WHERE season = ?
           ORDER BY best_player_score DESC NULLS LAST, mpg DESC NULLS LAST""",
        (s,),
    ).fetchall()
    league_rank_map = {
        r["player_id"]: (r["overall_rank"] if r["overall_rank"] is not None else idx)
        for idx, r in enumerate(all_pids, start=1)
    }

    # Active injuries for this team
    inj_rows = conn.execute(
        "SELECT player_name, status, comment FROM injuries WHERE team = ?",
        (abbr,),
    ).fetchall()
    inj_by_norm = {model._norm_name(r["player_name"]): dict(r) for r in inj_rows}

    roster_rows = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, team, pos, age, games, games_started, mpg,
                      pts, trb, ast, stl, blk, ts_pct, per, bpm, dbpm, vorp,
                      offense_score, defense_score, two_way_score, best_player_score,
                      workload_score, tier, qualified, pos_rank, overall_rank
               FROM player_stats
               WHERE season = ? AND team = ?
               ORDER BY best_player_score DESC NULLS LAST, mpg DESC NULLS LAST""",
            (s, abbr),
        ).fetchall()
    ]
    for idx, p in enumerate(roster_rows, start=1):
        p["team_rank"] = idx
        p["league_rank"] = league_rank_map.get(p["player_id"])
        inj = inj_by_norm.get(model._norm_name(p["name"]))
        p["injury_status"] = inj["status"] if inj else None
        p["injury_comment"] = inj["comment"] if inj else None

    all_teams = [
        {
            "abbr": r["abbr"],
            "name": r["name"],
            "conference": r["conference"],
            "power_rank": team_by_abbr.get(r["abbr"], {}).get("power_rank"),
        }
        for r in conn.execute("SELECT abbr, name, conference FROM teams ORDER BY abbr").fetchall()
    ]

    return {
        "season": s,
        "team": summary,
        "roster": roster_rows,
        "teams": all_teams,
    }


def get_worst_players(
    conn: sqlite3.Connection,
    season: int | None = None,
    min_mpg: float = 20.0,
    min_games: int = 10,
    limit: int = 15,
) -> dict:
    """Return Worst Overall, Worst Offense, and Worst Defense among regular rotation players."""
    s = _active_season(conn, season)
    all_rows = [
        dict(r) for r in conn.execute(
            """SELECT player_id, name, team, pos, age, games, games_started, mpg,
                      pts, trb, ast, ts_pct, bpm, obpm, dbpm, vorp,
                      offense_score, defense_score, two_way_score, best_player_score,
                      tier, qualified, overall_rank
               FROM player_stats
               WHERE season = ?""",
            (s,),
        ).fetchall()
    ]
    overall_rk = _rank_map(
        all_rows,
        lambda r: (r["best_player_score"] if r.get("best_player_score") is not None else -1e9,),
    )
    offense_rk = _rank_map(
        all_rows,
        lambda r: (r["offense_score"] if r.get("offense_score") is not None else -1e9,),
    )
    defense_rk = _rank_map(
        all_rows,
        lambda r: (r["defense_score"] if r.get("defense_score") is not None else -1e9,),
    )

    eligible = [
        r for r in all_rows
        if r.get("qualified") == 1
        and (r.get("mpg") or 0.0) >= min_mpg
        and (r.get("games") or 0) >= min_games
    ]

    def _build_board(score_col: str, rk_map: dict[str, int], tie_col: str) -> list[dict]:
        cands = [r for r in eligible if r.get(score_col) is not None]
        cands.sort(key=lambda r: (r[score_col], r[tie_col] if r.get(tie_col) is not None else 0.0))
        out = []
        for idx, r in enumerate(cands[:limit], start=1):
            item = dict(r)
            item["worst_rank"] = idx
            item["league_rank"] = rk_map.get(r["player_id"])
            out.append(item)
        return out

    return {
        "season": s,
        "min_mpg": min_mpg,
        "min_games": min_games,
        "eligible_count": len(eligible),
        "total_players": len(all_rows),
        "worst_overall": _build_board("best_player_score", overall_rk, "bpm"),
        "worst_offense": _build_board("offense_score", offense_rk, "ts_pct"),
        "worst_defense": _build_board("defense_score", defense_rk, "dbpm"),
    }


def get_model_summary(conn: sqlite3.Connection, season: int | None = None) -> dict:
    s = _active_season(conn, season)
    bt = model.run_walk_forward_backtest(conn, s)
    logged_record = {
        market: dict(wins=0, losses=0, pushes=0, pending=0)
        for market in ("spread", "ml")
    }
    for row in conn.execute(
        """SELECT pk.market, pk.result, COUNT(*) AS total
           FROM picks pk JOIN games g ON g.game_id = pk.game_id
           WHERE g.season = ?
           GROUP BY pk.market, pk.result""",
        (s,),
    ):
        field = {"win": "wins", "loss": "losses", "push": "pushes", None: "pending"}.get(row["result"])
        if row["market"] in logged_record and field is not None:
            logged_record[row["market"]][field] = row["total"]

    picks = [
        dict(r) for r in conn.execute(
            """SELECT pk.*, g.game_date, g.home_team, g.away_team, g.home_score, g.away_score, g.status,
                      CASE pk.side WHEN 'home' THEN g.home_team WHEN 'away' THEN g.away_team END AS team
               FROM picks pk JOIN games g ON g.game_id = pk.game_id
               WHERE g.season = ?
               ORDER BY pk.logged_at DESC, pk.id DESC LIMIT 50""",
            (s,),
        ).fetchall()
    ]
    clv_vals = [p["clv"] for p in picks if p["clv"] is not None]
    return {
        "season": s,
        "backtest": bt,
        "logged_record": logged_record,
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
