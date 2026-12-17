"""Ingestion orchestrator: backfill, refresh, odds snapshots, and CLV pick logging."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from . import config, db, model, oddsmath, ratings
from .sources import bref, espn, fanduel, proofsports


def current_nba_season() -> int:
    """NBA season named by the year it ends (e.g. Dec 2026 -> 2027)."""
    now = datetime.now(timezone.utc)
    return now.year + 1 if now.month >= 10 else now.year


def sync_teams(conn: sqlite3.Connection) -> list[str]:
    teams = espn.fetch_teams()
    for t in teams:
        conn.execute(
            """UPDATE teams SET espn_id = ?, name = ?, logo = ?, color = ? WHERE abbr = ?""",
            (t["espn_id"], t["name"], t["logo"], t["color"], t["abbr"]),
        )
    conn.commit()
    return [t["espn_id"] for t in teams if t.get("espn_id")]


def sync_schedule(conn: sqlite3.Connection, season: int, team_ids: list[str]) -> int:
    games = espn.fetch_season_schedule(season, team_ids)
    for g in games:
        conn.execute(
            """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team,
                                 home_score, away_score, neutral, status)
               VALUES (:game_id, :season, :game_date, :tipoff_utc, :home_team, :away_team,
                       :home_score, :away_score, :neutral, :status)
               ON CONFLICT(game_id) DO UPDATE SET
                   game_date=excluded.game_date,
                   tipoff_utc=excluded.tipoff_utc,
                   home_score=COALESCE(excluded.home_score, games.home_score),
                   away_score=COALESCE(excluded.away_score, games.away_score),
                   status=excluded.status""",
            g,
        )
    conn.commit()
    model.compute_rest_flags(conn, season)
    return len(games)


def sync_closing_odds(conn: sqlite3.Connection, season: int, limit: int = 400) -> int:
    """Fetch ESPN closing odds for completed games that don't have closing_odds yet."""
    bad_gids = [
        r["game_id"] for r in conn.execute(
            """SELECT DISTINCT game_id FROM closing_odds
               WHERE LOWER(provider) LIKE '%live%'
                  OR LOWER(provider) LIKE '%in-play%'
                  OR LOWER(provider) LIKE '%in play%'"""
        ).fetchall()
    ]
    if bad_gids:
        conn.execute(
            """DELETE FROM closing_odds
               WHERE LOWER(provider) LIKE '%live%'
                  OR LOWER(provider) LIKE '%in-play%'
                  OR LOWER(provider) LIKE '%in play%'"""
        )
        conn.executemany(
            "UPDATE picks SET close_line = NULL, close_price = NULL, clv = NULL WHERE game_id = ?",
            [(gid,) for gid in bad_gids],
        )
        conn.commit()
    missing = [
        r["game_id"] for r in conn.execute(
            """SELECT g.game_id FROM games g
               LEFT JOIN closing_odds c ON c.game_id = g.game_id
               WHERE g.season = ? AND g.status = 'final' AND c.game_id IS NULL
               ORDER BY g.game_date DESC LIMIT ?""",
            (season, limit),
        ).fetchall()
    ]
    if not missing:
        return 0
    saved = 0
    with ThreadPoolExecutor(max_workers=config.ODDS_WORKERS) as ex:
        futs = {ex.submit(espn.fetch_game_odds, gid): gid for gid in missing}
        for fut in as_completed(futs):
            for row in fut.result():
                conn.execute(
                    """INSERT OR REPLACE INTO closing_odds(
                           game_id, provider, spread_home, ml_home, ml_away, total,
                           open_spread_home, open_ml_home, open_ml_away
                       ) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        row["game_id"], row["provider"], row["spread_home"],
                        row["ml_home"], row["ml_away"], row["total"],
                        row["open_spread_home"], row["open_ml_home"], row["open_ml_away"],
                    ),
                )
                saved += 1
    conn.commit()
    return saved


def sync_bref(conn: sqlite3.Connection, season: int) -> tuple[int, int]:
    """Fetch Proof Sports (current season primary) + Basketball-Reference (Four Factors & historical/fallback)."""
    now = datetime.now(timezone.utc).isoformat()
    ps_teams: dict[str, dict] = {}
    ps_players: list[dict] = []
    if season == current_nba_season():
        try:
            for t in proofsports.fetch_teams(season):
                ps_teams[t["team"]] = t
            ps_players = proofsports.fetch_players(season)
        except Exception:
            pass

    bref_teams: dict[str, dict] = {}
    try:
        for t in bref.fetch_team_advanced(season):
            bref_teams[t["team"]] = t
    except Exception:
        pass

    all_teams = sorted(set(ps_teams.keys()) | set(bref_teams.keys()))
    for team in all_teams:
        pt = ps_teams.get(team) or {}
        bt = bref_teams.get(team) or {}
        conn.execute(
            """INSERT OR REPLACE INTO team_stats(
                   season, team, wins, losses, mov, sos, srs, off_rtg, def_rtg, net_rtg,
                   pace, ftr, three_par, ts_pct, efg_pct, tov_pct, orb_pct, ft_fga,
                   opp_efg_pct, opp_tov_pct, drb_pct, opp_ft_fga,
                   power_score, off_score, def_score, updated_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                season, team,
                pt.get("wins") if pt.get("wins") is not None else bt.get("wins"),
                pt.get("losses") if pt.get("losses") is not None else bt.get("losses"),
                bt.get("mov"), bt.get("sos"),
                pt.get("srs") if pt.get("srs") is not None else bt.get("srs"),
                pt.get("off_rtg") if pt.get("off_rtg") is not None else bt.get("off_rtg"),
                pt.get("def_rtg") if pt.get("def_rtg") is not None else bt.get("def_rtg"),
                pt.get("net_rtg") if pt.get("net_rtg") is not None else bt.get("net_rtg"),
                bt.get("pace"), bt.get("ftr"), bt.get("three_par"), bt.get("ts_pct"),
                bt.get("efg_pct"), bt.get("tov_pct"), bt.get("orb_pct"), bt.get("ft_fga"),
                bt.get("opp_efg_pct"), bt.get("opp_tov_pct"), bt.get("drb_pct"), bt.get("opp_ft_fga"),
                pt.get("power_score"), pt.get("off_score"), pt.get("def_score"), now,
            ),
        )

    if ps_players:
        # Enrich games_started, obpm, and dbpm from Basketball-Reference so Sixth Man and Worst Defense have real values
        bref_by_team: dict[tuple[str, str], dict] = {}
        bref_by_name: dict[str, dict] = {}
        try:
            for bp in bref.fetch_player_stats(season):
                nm = model._norm_name(bp["name"])
                bref_by_team[(nm, bp["team"])] = bp
                bref_by_name[nm] = bp
        except Exception:
            pass
        conn.execute("DELETE FROM player_stats WHERE season = ?", (season,))
        for p in ps_players:
            nm = model._norm_name(p["name"])
            bp = bref_by_team.get((nm, p["team"])) or bref_by_name.get(nm) or {}
            gs = p.get("games_started")
            if gs is None:
                gs = bp.get("games_started")
            obpm = p.get("obpm")
            if obpm is None:
                obpm = bp.get("obpm")
            dbpm = p.get("dbpm")
            if dbpm is None:
                dbpm = bp.get("dbpm")
            conn.execute(
                """INSERT OR REPLACE INTO player_stats(
                       season, player_id, name, team, pos, age, games, games_started,
                       mpg, mp, pts, trb, ast, stl, blk, tov, ts_pct, per, obpm, dbpm, bpm, vorp,
                       offense_score, defense_score, two_way_score, best_player_score,
                       tier, qualified, pos_rank, overall_rank, updated_at
                   ) VALUES (
                       :season, :player_id, :name, :team, :pos, :age, :games, :games_started,
                       :mpg, :mp, :pts, :trb, :ast, :stl, :blk, :tov, :ts_pct, :per, :obpm, :dbpm, :bpm, :vorp,
                       :offense_score, :defense_score, :two_way_score, :best_player_score,
                       :tier, :qualified, :pos_rank, :overall_rank, :updated_at
                   )""",
                {**p, "games_started": gs, "obpm": obpm, "dbpm": dbpm, "updated_at": now},
            )
        conn.commit()
        if not ps_teams:
            ratings.compute_team_scores(conn, season)
        ratings.compute_player_scores(conn, season, preserve_existing=True)
        return len(all_teams), len(ps_players)

    # Fallback to Basketball-Reference players if Proof Sports is unavailable
    p_rows = bref.fetch_player_stats(season)
    if p_rows:
        conn.execute("DELETE FROM player_stats WHERE season = ?", (season,))
    for p in p_rows:
        conn.execute(
            """INSERT OR REPLACE INTO player_stats(
                   season, player_id, name, team, pos, age, games, games_started,
                   mpg, mp, pts, trb, ast, stl, blk, tov, fg_pct, fg3_pct, ft_pct,
                   per, ts_pct, usg_pct, orb_pct, drb_pct, trb_pct, ast_pct,
                   stl_pct, blk_pct, tov_pct, ows, dws, ws, ws_per_48,
                   obpm, dbpm, bpm, vorp, updated_at
               ) VALUES (
                   :season, :player_id, :name, :team, :pos, :age, :games, :games_started,
                   :mpg, :mp, :pts, :trb, :ast, :stl, :blk, :tov, :fg_pct, :fg3_pct, :ft_pct,
                   :per, :ts_pct, :usg_pct, :orb_pct, :drb_pct, :trb_pct, :ast_pct,
                   :stl_pct, :blk_pct, :tov_pct, :ows, :dws, :ws, :ws_per_48,
                   :obpm, :dbpm, :bpm, :vorp, :updated_at
               )""",
            {**p, "updated_at": now},
        )
    conn.commit()
    if not ps_teams:
        ratings.compute_team_scores(conn, season)
    ratings.compute_player_scores(conn, season, preserve_existing=False)
    return len(all_teams), len(p_rows)


def sync_injuries(conn: sqlite3.Connection) -> int:
    injs = espn.fetch_injuries()
    conn.execute("DELETE FROM injuries")
    for inj in injs:
        conn.execute(
            """INSERT OR REPLACE INTO injuries(
                   team, player_name, espn_player_id, position, status, comment, headshot, updated_at
               ) VALUES (:team, :player_name, :espn_player_id, :position, :status, :comment, :headshot, :updated_at)""",
            inj,
        )
    # Propagate ESPN headshots into player_stats where names match
    conn.commit()
    return len(injs)


def sync_fanduel_odds(conn: sqlite3.Connection, season: int) -> int:
    try:
        quotes = fanduel.fetch_odds()
    except Exception:
        return 0
    if not quotes:
        return 0

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    upcoming = conn.execute(
        "SELECT game_id, home_team, away_team, tipoff_utc FROM games WHERE season = ? AND status != 'final'",
        (season,),
    ).fetchall()

    saved = 0
    for q in quotes:
        try:
            q_dt = datetime.fromisoformat(q["commence_time"].replace("Z", "+00:00"))
        except Exception:
            q_dt = None
        match = None
        for g in upcoming:
            if g["home_team"] == q["home_team"] and g["away_team"] == q["away_team"]:
                if q_dt and g["tipoff_utc"]:
                    try:
                        g_dt = datetime.fromisoformat(g["tipoff_utc"].replace("Z", "+00:00"))
                        if abs((g_dt - q_dt).total_seconds()) > 12 * 3600:
                            continue
                    except Exception:
                        pass
                match = g
                break
        if not match:
            continue
        conn.execute(
            """INSERT INTO odds_snapshots(
                   game_id, captured_at, book, spread_home, spread_home_price,
                   spread_away_price, ml_home, ml_away, total
               ) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                match["game_id"], now_iso, "fanduel",
                q["spread_home"], q["spread_home_price"], q["spread_away_price"],
                q["ml_home"], q["ml_away"], q["total"],
            ),
        )
        saved += 1
    conn.commit()
    return saved


def log_and_grade_picks(conn: sqlite3.Connection, season: int) -> int:
    """Log qualifying ML & spread plays for CLV tracking and grade finished picks."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    fresh_cutoff = (now - timedelta(minutes=30)).isoformat()
    rows = conn.execute(
        """SELECT p.*, g.status, g.home_score, g.away_score,
                  o.spread_home, o.spread_home_price, o.spread_away_price, o.ml_home, o.ml_away
           FROM projections p
           JOIN games g ON g.game_id = p.game_id
           LEFT JOIN odds_snapshots o ON o.id = (
               SELECT id FROM odds_snapshots
               WHERE game_id = p.game_id AND captured_at >= ?
               ORDER BY captured_at DESC LIMIT 1
           )
           WHERE p.season = ? AND g.status = 'scheduled'""",
        (fresh_cutoff, season),
    ).fetchall()

    logged = 0
    for r in rows:
        # Spread pick
        if r["spread_home"] is not None:
            edge = r["proj_margin"] + r["spread_home"]
            if abs(edge) >= config.SPREAD_EDGE_MIN:
                side = "home" if edge > 0 else "away"
                line = r["spread_home"] if side == "home" else -r["spread_home"]
                price = (r["spread_home_price"] if side == "home" else r["spread_away_price"]) or -110.0
                conn.execute(
                    """INSERT OR IGNORE INTO picks(
                           game_id, market, side, logged_at, book, line, price,
                           model_spread, model_prob, edge
                       ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (r["game_id"], "spread", side, now_iso, "fanduel", line, price,
                     r["proj_spread_home"], None, round(abs(edge), 2)),
                )
                logged += 1
        # ML pick (-200 to +199, >= 3% edge)
        if r["ml_home"] is not None and r["ml_away"] is not None:
            h_edge = oddsmath.prob_edge_pct(r["home_win_prob"], r["ml_home"], r["ml_away"])
            a_edge = oddsmath.prob_edge_pct(r["away_win_prob"], r["ml_away"], r["ml_home"])
            for side, prob, price, edge in (
                ("home", r["home_win_prob"], r["ml_home"], h_edge),
                ("away", r["away_win_prob"], r["ml_away"], a_edge),
            ):
                if edge is not None and edge >= config.ML_EDGE_MIN_PCT and config.ML_MIN_PRICE <= price <= config.ML_MAX_PRICE:
                    conn.execute(
                        """INSERT OR IGNORE INTO picks(
                               game_id, market, side, logged_at, book, line, price,
                               model_spread, model_prob, edge
                           ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (r["game_id"], "ml", side, now_iso, "fanduel", None, price,
                         r["proj_spread_home"], prob, edge),
                    )
                    logged += 1

    # Grade any ungraded picks whose games are now final
    ungraded = conn.execute(
        """SELECT pk.*, g.home_score, g.away_score,
                  (SELECT AVG(c.spread_home) FROM closing_odds c
                    WHERE c.game_id = pk.game_id AND c.spread_home IS NOT NULL
                      AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS c_sp,
                  (SELECT AVG(c.ml_home) FROM closing_odds c
                    WHERE c.game_id = pk.game_id AND c.ml_home IS NOT NULL
                      AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS c_mlh,
                  (SELECT AVG(c.ml_away) FROM closing_odds c
                    WHERE c.game_id = pk.game_id AND c.ml_away IS NOT NULL
                      AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS c_mla
           FROM picks pk JOIN games g ON g.game_id = pk.game_id
           WHERE g.status = 'final' AND (pk.result IS NULL OR pk.clv IS NULL)"""
    ).fetchall()
    for pk in ungraded:
        margin = pk["home_score"] - pk["away_score"]
        if pk["market"] == "spread":
            home_line = pk["line"] if pk["side"] == "home" else -pk["line"]
            res = oddsmath.grade_spread(margin, home_line, pk["side"])
            close_line = (pk["c_sp"] if pk["side"] == "home" else -pk["c_sp"]) if pk["c_sp"] is not None else None
            clv = round(pk["line"] - close_line, 2) if close_line is not None else None
            conn.execute(
                "UPDATE picks SET result=?, close_line=?, clv=? WHERE id=?",
                (res, close_line, clv, pk["id"]),
            )
        else:
            res = oddsmath.grade_ml(margin, pk["side"])
            close_p = pk["c_mlh"] if pk["side"] == "home" else pk["c_mla"]
            taken_ip = oddsmath.implied_prob(pk["price"])
            close_ip = oddsmath.implied_prob(close_p)
            clv = round(100 * (close_ip - taken_ip), 2) if (taken_ip and close_ip) else None
            conn.execute(
                "UPDATE picks SET result=?, close_price=?, clv=? WHERE id=?",
                (res, close_p, clv, pk["id"]),
            )
    conn.commit()
    return logged


def refresh(
    season: int | None = None, *, fetch_closing: bool = True, db_path: Path | str | None = None
) -> dict:
    with closing(db.connect(db_path)) as conn:
        return _refresh(conn, season, fetch_closing=fetch_closing)


def _refresh(conn: sqlite3.Connection, season: int | None, *, fetch_closing: bool) -> dict:
    cur_season = current_nba_season()
    s = season or cur_season
    is_current = s == cur_season
    db.init_db(conn)
    team_ids = sync_teams(conn)
    n_games = sync_schedule(conn, s, team_ids)
    # Only pull live/today scoreboards, injuries, and FanDuel quotes for the current season
    if is_current:
        today = datetime.now(timezone.utc).date()
        for delta in (-1, 0, 1, 2):
            dstr = (today + timedelta(days=delta)).strftime("%Y%m%d")
            try:
                for g in espn.fetch_scoreboard(dstr, s):
                    conn.execute(
                        """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team,
                                             home_score, away_score, neutral, status)
                           VALUES (:game_id, :season, :game_date, :tipoff_utc, :home_team, :away_team,
                                   :home_score, :away_score, :neutral, :status)
                           ON CONFLICT(game_id) DO UPDATE SET
                               home_score=COALESCE(excluded.home_score, games.home_score),
                               away_score=COALESCE(excluded.away_score, games.away_score),
                               status=excluded.status""",
                        g,
                    )
            except Exception:
                pass
        conn.commit()
        model.compute_rest_flags(conn, s)

    n_close = sync_closing_odds(conn, s) if fetch_closing else 0
    n_teams, n_players = sync_bref(conn, s)
    n_inj = sync_injuries(conn) if is_current else 0
    n_odds = sync_fanduel_odds(conn, s) if is_current else 0
    n_proj = model.compute_projections(conn, s) if is_current else 0
    n_picks = log_and_grade_picks(conn, s)

    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES ('last_refresh', ?)",
        (datetime.now(timezone.utc).isoformat(),),
    )
    if is_current:
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('season', ?)",
            (str(s),),
        )
    conn.commit()
    return {
        "season": s,
        "games": n_games,
        "closing_odds_added": n_close,
        "bref_teams": n_teams,
        "bref_players": n_players,
        "injuries": n_inj,
        "fanduel_quotes": n_odds,
        "projections": n_proj,
        "picks_logged": n_picks,
    }
