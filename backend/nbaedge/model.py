"""NBA ML & Spreads projection model, Out-only player-rated injury adjustment, rest/B2B, and walk-forward backtest."""
from __future__ import annotations

import json
import math
import sqlite3
import unicodedata
from datetime import date, datetime, timezone
import numpy as np

from . import config, oddsmath


def compute_rest_flags(conn: sqlite3.Connection, season: int) -> None:
    """Compute exact rest_days, b2b, and 3-in-4 flags for every game in `season`."""
    rows = conn.execute(
        """SELECT game_id, game_date, home_team, away_team
           FROM games WHERE season = ? ORDER BY game_date, tipoff_utc, game_id""",
        (season,),
    ).fetchall()
    last_dates: dict[str, list[date]] = {}
    updates = []
    for r in rows:
        gd = date.fromisoformat(r["game_date"])
        vals = {}
        for side, team in (("home", r["home_team"]), ("away", r["away_team"])):
            prev = last_dates.get(team, [])
            if prev:
                diff = (gd - prev[-1]).days
                rest = max(0, diff - 1)
                b2b = 1 if diff == 1 else 0
                recent_3 = sum(1 for d in prev[-3:] if 1 <= (gd - d).days <= 3)
                three_in_4 = 1 if recent_3 >= 2 else 0
            else:
                rest, b2b, three_in_4 = 3, 0, 0
            vals[side] = (rest, b2b, three_in_4)
            last_dates.setdefault(team, []).append(gd)
        updates.append((
            vals["home"][0], vals["away"][0],
            vals["home"][1], vals["away"][1],
            vals["home"][2], vals["away"][2],
            r["game_id"],
        ))
    conn.executemany(
        """UPDATE games
           SET home_rest_days=?, away_rest_days=?,
               home_b2b=?, away_b2b=?,
               home_3in4=?, away_3in4=?
           WHERE game_id=?""",
        updates,
    )
    conn.commit()


def rest_adjustment(
    home_rest: int | None,
    away_rest: int | None,
    home_b2b: int,
    away_b2b: int,
    home_3in4: int,
    away_3in4: int,
) -> float:
    """Home minus away rest adjustment in points."""
    h_pen = (config.B2B_PENALTY if home_b2b else 0.0) + (config.THREE_IN_FOUR_PENALTY if home_3in4 else 0.0)
    a_pen = (config.B2B_PENALTY if away_b2b else 0.0) + (config.THREE_IN_FOUR_PENALTY if away_3in4 else 0.0)
    hr = min(home_rest if home_rest is not None else 2, 4)
    ar = min(away_rest if away_rest is not None else 2, 4)
    rest_diff = max(-1.0, min(1.0, (hr - ar) * config.REST_ADV_PER_DAY))
    return round((a_pen - h_pen) + rest_diff, 2)


def fit_ridge_ratings(games: list[dict], ref_date: date | None = None) -> dict[str, float]:
    """Fit recency-weighted Ridge Regression team ratings on completed games (current season only)."""
    teams = sorted(config.NBA_TEAMS.keys())
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    if not games:
        return {t: 0.0 for t in teams}

    if ref_date is None:
        ref_date = max(date.fromisoformat(g["game_date"]) for g in games)

    A = np.zeros((n, n), dtype=float)
    b = np.zeros(n, dtype=float)
    lam = math.log(2.0) / config.DECAY_HALF_LIFE_DAYS

    for g in games:
        if g["home_score"] is None or g["away_score"] is None:
            continue
        hi = idx.get(g["home_team"])
        ai = idx.get(g["away_team"])
        if hi is None or ai is None:
            continue
        days_ago = max(0, (ref_date - date.fromisoformat(g["game_date"])).days)
        w = math.exp(-lam * days_ago)
        hca = 0.0 if g.get("neutral") else config.HCA_POINTS
        rest_adj = rest_adjustment(
            g.get("home_rest_days"), g.get("away_rest_days"),
            g.get("home_b2b", 0), g.get("away_b2b", 0),
            g.get("home_3in4", 0), g.get("away_3in4", 0),
        )
        # Observed neutral-equivalent margin
        y = (g["home_score"] - g["away_score"]) - hca - rest_adj
        # Cap extreme garbage-time blowouts slightly so they don't distort ratings
        y = max(-28.0, min(28.0, float(y)))
        A[hi, hi] += w
        A[ai, ai] += w
        A[hi, ai] -= w
        A[ai, hi] -= w
        b[hi] += w * y
        b[ai] -= w * y

    A += config.RIDGE_ALPHA * np.eye(n)
    x = np.linalg.solve(A, b)
    x -= np.mean(x)
    return {t: round(float(x[i]), 3) for i, t in enumerate(teams)}


def player_out_impact(player_row: dict | None) -> float:
    """Estimate point-spread impact (0.0 to 4.5 pts) of an Out player using their TikTok ratings."""
    if not player_row:
        return 0.0
    mpg = float(player_row.get("mpg") or 0.0)
    if mpg < 10.0:
        return 0.0
    bpm = float(player_row.get("bpm") if player_row.get("bpm") is not None else -2.0)
    best = float(player_row.get("best_player_score") or 45.0)
    # Replacement-level NBA backup is roughly -2.0 BPM
    bpm_val = max(0.0, bpm - (-2.0)) * (mpg / 48.0) * 0.85
    tier_val = max(0.0, (best - 55.0) / 45.0) * 1.1 * (mpg / 36.0)
    return round(min(4.5, bpm_val + tier_val), 2)


_ASCII_FOLD = str.maketrans({"đ": "d", "ł": "l", "ø": "o", "ß": "ss"})


def _norm_name(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name).lower().translate(_ASCII_FOLD)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in stripped if ch.isalnum())


def _availability_share(player_row: dict | None, team_games: int) -> float:
    """Share of the team's games the player has played; the team's ratings already reflect his absences."""
    games = (player_row or {}).get("games")
    if not team_games or games is None:
        return 1.0
    return max(0.0, min(1.0, float(games) / float(team_games)))


def team_injury_impact(
    conn: sqlite3.Connection,
    season: int,
    team: str,
) -> tuple[float, list[dict]]:
    """Compute total Out-only injury point impact for `team`, returning (total_pts, player_list)."""
    injs = conn.execute(
        "SELECT player_name, position, status, comment, headshot FROM injuries WHERE team = ?",
        (team,),
    ).fetchall()
    if not injs:
        return 0.0, []

    players = conn.execute(
        "SELECT * FROM player_stats WHERE season = ? AND team = ?",
        (season, team),
    ).fetchall()
    by_name = {_norm_name(p["name"]): dict(p) for p in players}
    # Same source as each player's `games` (regular season only), so preseason finals don't count
    team_games = max((p["games"] or 0 for p in players), default=0)

    items: list[dict] = []
    total = 0.0
    for inj in injs:
        p = by_name.get(_norm_name(inj["player_name"]))
        is_out = (inj["status"] or "").strip().lower() == "out"
        availability = _availability_share(p, team_games)
        pts = round(player_out_impact(p) * availability, 2) if is_out else 0.0
        if is_out:
            total += pts
        items.append({
            "player_id": p["player_id"] if p else None,
            "player_name": inj["player_name"],
            "position": inj["position"] or (p["pos"] if p else ""),
            "status": inj["status"],
            "comment": inj["comment"],
            "headshot": inj["headshot"],
            "best_player_score": p["best_player_score"] if p else None,
            "offense_score": p["offense_score"] if p else None,
            "defense_score": p["defense_score"] if p else None,
            "bpm": p["bpm"] if p else None,
            "mpg": p["mpg"] if p else None,
            "availability": round(availability, 3),
            "impact_pts": pts,
            "moves_line": is_out and pts > 0,
        })
    items.sort(key=lambda x: (not x["moves_line"], -(x["impact_pts"] or 0), -(x["mpg"] or 0)))
    return round(min(7.5, total), 2), items


def _blended_live_ratings(conn: sqlite3.Connection, season: int) -> dict[str, float]:
    """Blend current-season Ridge game-margin ratings (65%) with BRef SRS/NetRtg (35%)."""
    completed = [
        dict(r) for r in conn.execute(
            """SELECT game_date, home_team, away_team, home_score, away_score, neutral,
                      home_rest_days, away_rest_days, home_b2b, away_b2b, home_3in4, away_3in4
               FROM games WHERE season = ? AND status = 'final' AND home_score IS NOT NULL""",
            (season,),
        ).fetchall()
    ]
    ridge = fit_ridge_ratings(completed)
    bref_rows = conn.execute(
        "SELECT team, srs, net_rtg FROM team_stats WHERE season = ?", (season,)
    ).fetchall()
    bref = {}
    for r in bref_rows:
        vals = [v for v in (r["srs"], r["net_rtg"]) if v is not None]
        if vals:
            bref[r["team"]] = sum(vals) / len(vals)

    out: dict[str, float] = {}
    for t in config.NBA_TEAMS:
        rv = ridge.get(t, 0.0)
        bv = bref.get(t)
        out[t] = round(0.65 * rv + 0.35 * bv, 3) if bv is not None else round(rv, 3)
    mean_v = sum(out.values()) / len(out) if out else 0.0
    return {t: round(v - mean_v, 3) for t, v in out.items()}


def compute_projections(conn: sqlite3.Connection, season: int) -> int:
    """Compute ML & spread projections for all scheduled/live games in `season`."""
    ratings = _blended_live_ratings(conn, season)
    games = conn.execute(
        "SELECT * FROM games WHERE season = ? AND status != 'final' ORDER BY game_date, tipoff_utc",
        (season,),
    ).fetchall()
    if not games:
        return 0

    inj_cache: dict[str, tuple[float, list[dict]]] = {}
    now = datetime.now(timezone.utc).isoformat()
    for g in games:
        ht, at = g["home_team"], g["away_team"]
        if ht not in inj_cache:
            inj_cache[ht] = team_injury_impact(conn, season, ht)
        if at not in inj_cache:
            inj_cache[at] = team_injury_impact(conn, season, at)

        h_inj_pts, h_injs = inj_cache[ht]
        a_inj_pts, a_injs = inj_cache[at]
        # Injury adj for home margin: away injuries help home (+), home injuries hurt home (-)
        inj_adj = round(a_inj_pts - h_inj_pts, 2)
        hca = 0.0 if g["neutral"] else config.HCA_POINTS
        rest_adj = rest_adjustment(
            g["home_rest_days"], g["away_rest_days"],
            g["home_b2b"], g["away_b2b"],
            g["home_3in4"], g["away_3in4"],
        )
        hr = ratings.get(ht, 0.0)
        ar = ratings.get(at, 0.0)
        proj_margin = round((hr - ar) + hca + rest_adj + inj_adj, 2)
        proj_spread_home = oddsmath.round_half(-proj_margin)
        h_wp = oddsmath.win_prob_from_margin(proj_margin, config.MARGIN_SD)
        a_wp = 1.0 - h_wp
        ml_h = oddsmath.to_american(h_wp)
        ml_a = oddsmath.to_american(a_wp)

        details = {
            "home_injuries": h_injs,
            "away_injuries": a_injs,
        }
        conn.execute(
            """INSERT OR REPLACE INTO projections(
                   game_id, season, computed_at, home_rating, away_rating,
                   hca_pts, rest_adj_pts, injury_adj_pts, home_injury_pts, away_injury_pts,
                   proj_margin, proj_spread_home, home_win_prob, away_win_prob,
                   model_ml_home, model_ml_away, details_json
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                g["game_id"], season, now, hr, ar,
                hca, rest_adj, inj_adj, h_inj_pts, a_inj_pts,
                proj_margin, proj_spread_home, round(h_wp, 4), round(a_wp, 4),
                ml_h, ml_a, json.dumps(details),
            ),
        )
    conn.commit()
    return len(games)


def run_walk_forward_backtest(conn: sqlite3.Connection, season: int, min_games: int = 5) -> dict:
    """Walk-forward backtest on completed games in `season` using strictly prior results."""
    games = [
        dict(r) for r in conn.execute(
            """SELECT g.*,
                      (SELECT AVG(c.spread_home) FROM closing_odds c
                        WHERE c.game_id = g.game_id AND c.spread_home IS NOT NULL
                          AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS close_spread,
                      (SELECT AVG(c.ml_home) FROM closing_odds c
                        WHERE c.game_id = g.game_id AND c.ml_home IS NOT NULL
                          AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS close_ml_home,
                      (SELECT AVG(c.ml_away) FROM closing_odds c
                        WHERE c.game_id = g.game_id AND c.ml_away IS NOT NULL
                          AND LOWER(c.provider) NOT LIKE '%live%' AND LOWER(c.provider) NOT LIKE '%in-play%' AND LOWER(c.provider) NOT LIKE '%in play%') AS close_ml_away
               FROM games g
               WHERE g.season = ? AND g.status = 'final' AND g.home_score IS NOT NULL
               ORDER BY g.game_date, g.tipoff_utc, g.game_id""",
            (season,),
        ).fetchall()
    ]
    if not games:
        return {
            "season": season,
            "games_evaluated": 0,
            "ats": {},
            "ml": {},
            "mae": None,
            "brier": None,
            "recent_plays": [],
        }

    by_date: dict[str, list[dict]] = {}
    for g in games:
        by_date.setdefault(g["game_date"], []).append(g)

    prior: list[dict] = []
    team_counts: dict[str, int] = {}
    abs_errs: list[float] = []
    briers: list[float] = []
    ats_results: list[str] = []
    ml_results: list[str] = []
    ml_prices: list[float] = []
    recent_rows: list[dict] = []

    for gd in sorted(by_date.keys()):
        day_games = by_date[gd]
        if prior:
            ratings = fit_ridge_ratings(prior, ref_date=date.fromisoformat(gd))
            for g in day_games:
                ht, at = g["home_team"], g["away_team"]
                if team_counts.get(ht, 0) < min_games or team_counts.get(at, 0) < min_games:
                    continue
                hca = 0.0 if g["neutral"] else config.HCA_POINTS
                rest_adj = rest_adjustment(
                    g["home_rest_days"], g["away_rest_days"],
                    g["home_b2b"], g["away_b2b"],
                    g["home_3in4"], g["away_3in4"],
                )
                proj_margin = (ratings.get(ht, 0.0) - ratings.get(at, 0.0)) + hca + rest_adj
                actual = g["home_score"] - g["away_score"]
                h_wp = oddsmath.win_prob_from_margin(proj_margin, config.MARGIN_SD)
                abs_errs.append(abs(proj_margin - actual))
                briers.append((h_wp - (1.0 if actual > 0 else 0.0)) ** 2)

                # ATS grading against closing spread
                cs = g["close_spread"]
                ats_pick = None
                if cs is not None:
                    # edge > 0 means home is better than market spread
                    edge = proj_margin + cs
                    if abs(edge) >= config.SPREAD_EDGE_MIN:
                        side = "home" if edge > 0 else "away"
                        res = oddsmath.grade_spread(actual, cs, side)
                        ats_results.append(res)
                        ats_pick = {"side": side, "team": ht if side == "home" else at, "edge": round(abs(edge), 1), "result": res}

                # ML grading against closing moneyline (-200 to +199, >= 3% edge)
                ml_h, ml_a = g["close_ml_home"], g["close_ml_away"]
                ml_pick = None
                if ml_h is not None and ml_a is not None:
                    h_edge = oddsmath.prob_edge_pct(h_wp, ml_h, ml_a)
                    a_edge = oddsmath.prob_edge_pct(1.0 - h_wp, ml_a, ml_h)
                    best_side = None
                    if h_edge is not None and h_edge >= config.ML_EDGE_MIN_PCT and config.ML_MIN_PRICE <= ml_h <= config.ML_MAX_PRICE:
                        best_side = ("home", ml_h, h_edge)
                    if a_edge is not None and a_edge >= config.ML_EDGE_MIN_PCT and config.ML_MIN_PRICE <= ml_a <= config.ML_MAX_PRICE:
                        if best_side is None or a_edge > best_side[2]:
                            best_side = ("away", ml_a, a_edge)
                    if best_side:
                        side, price, edge = best_side
                        res = oddsmath.grade_ml(actual, side)
                        ml_results.append(res)
                        ml_prices.append(price)
                        ml_pick = {"side": side, "team": ht if side == "home" else at, "price": round(price), "edge": edge, "result": res}

                if ats_pick or ml_pick:
                    recent_rows.append({
                        "game_id": g["game_id"],
                        "game_date": gd,
                        "matchup": f"{at} @ {ht}",
                        "score": f"{g['away_score']}-{g['home_score']}",
                        "proj_spread": oddsmath.round_half(-proj_margin),
                        "close_spread": cs,
                        "ats_pick": ats_pick,
                        "ml_pick": ml_pick,
                    })

        for g in day_games:
            prior.append(g)
            team_counts[g["home_team"]] = team_counts.get(g["home_team"], 0) + 1
            team_counts[g["away_team"]] = team_counts.get(g["away_team"], 0) + 1

    return {
        "season": season,
        "games_evaluated": len(abs_errs),
        "mae": round(sum(abs_errs) / len(abs_errs), 2) if abs_errs else None,
        "brier": round(sum(briers) / len(briers), 4) if briers else None,
        "ats": oddsmath.summarize_bets(ats_results),
        "ml": oddsmath.summarize_priced(ml_results, ml_prices),
        "recent_plays": list(reversed(recent_rows[-30:])),
    }
