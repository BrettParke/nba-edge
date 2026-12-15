"""TikTok-inspired (@zlm253) 0-100 NBA Player & Team Rating Engine."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
import numpy as np


def _pct_ranks(values: list[float | None], *, higher_is_better: bool = True) -> list[float]:
    """Return 0-100 percentile ranks; None maps to 50.0."""
    valid = [(i, v) for i, v in enumerate(values) if v is not None]
    out = [50.0] * len(values)
    if not valid:
        return out
    arr = np.array([v for _, v in valid], dtype=float)
    if not higher_is_better:
        arr = -arr
    # Rank via empirical CDF
    order = np.argsort(arr)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.linspace(0.0, 100.0, len(arr)) if len(arr) > 1 else [50.0]
    for (idx, _), r in zip(valid, ranks):
        out[idx] = float(r)
    return out


def _shrink(score: float, mp: int, prior: float = 42.0, k: float = 180.0) -> float:
    """Pull tiny-sample players gently toward replacement level so 10-minute players don't top the board."""
    w = mp / (mp + k) if mp > 0 else 0.0
    return w * score + (1.0 - w) * prior


def _tier(score: float) -> str:
    if score >= 85.0:
        return "MVP Candidate"
    if score >= 78.0:
        return "All-NBA"
    if score >= 70.0:
        return "All-Star"
    if score >= 60.0:
        return "Starter"
    if score >= 48.0:
        return "Rotation"
    return "Bench / Developing"


def _pos_group(pos: str | None) -> str:
    p = (pos or "").upper().split("-")[0]
    if p in ("C", "PF"):
        return "big"
    if p in ("PG", "SG"):
        return "guard"
    return "wing"


def compute_team_scores(conn: sqlite3.Connection, season: int) -> int:
    rows = conn.execute("SELECT * FROM team_stats WHERE season = ?", (season,)).fetchall()
    if not rows:
        return 0
    off_rtg = _pct_ranks([r["off_rtg"] for r in rows], higher_is_better=True)
    efg = _pct_ranks([r["efg_pct"] for r in rows], higher_is_better=True)
    tov = _pct_ranks([r["tov_pct"] for r in rows], higher_is_better=False)
    orb = _pct_ranks([r["orb_pct"] for r in rows], higher_is_better=True)
    ft = _pct_ranks([r["ft_fga"] for r in rows], higher_is_better=True)

    def_rtg = _pct_ranks([r["def_rtg"] for r in rows], higher_is_better=False)
    opp_efg = _pct_ranks([r["opp_efg_pct"] for r in rows], higher_is_better=False)
    opp_tov = _pct_ranks([r["opp_tov_pct"] for r in rows], higher_is_better=True)
    drb = _pct_ranks([r["drb_pct"] for r in rows], higher_is_better=True)
    opp_ft = _pct_ranks([r["opp_ft_fga"] for r in rows], higher_is_better=False)

    net_rtg = _pct_ranks([r["net_rtg"] for r in rows], higher_is_better=True)
    srs = _pct_ranks([r["srs"] for r in rows], higher_is_better=True)

    now = datetime.now(timezone.utc).isoformat()
    for i, r in enumerate(rows):
        off_s = round(0.55 * off_rtg[i] + 0.18 * efg[i] + 0.11 * tov[i] + 0.08 * orb[i] + 0.08 * ft[i], 1)
        def_s = round(0.55 * def_rtg[i] + 0.18 * opp_efg[i] + 0.11 * opp_tov[i] + 0.08 * drb[i] + 0.08 * opp_ft[i], 1)
        pwr_s = round(0.35 * net_rtg[i] + 0.35 * srs[i] + 0.15 * off_s + 0.15 * def_s, 1)
        conn.execute(
            """UPDATE team_stats
               SET power_score = ?, off_score = ?, def_score = ?, updated_at = ?
               WHERE season = ? AND team = ?""",
            (pwr_s, off_s, def_s, now, season, r["team"]),
        )
    conn.commit()
    return len(rows)


def compute_player_scores(conn: sqlite3.Connection, season: int, *, preserve_existing: bool = False) -> int:
    rows = conn.execute("SELECT * FROM player_stats WHERE season = ?", (season,)).fetchall()
    if not rows:
        return 0

    n = len(rows)
    # 12 profile categories (matching TikTok's Player Profile & Head-to-Head tab)
    p_scoring = _pct_ranks([r["pts"] for r in rows], higher_is_better=True)
    p_eff = _pct_ranks([r["ts_pct"] for r in rows], higher_is_better=True)
    p_play = _pct_ranks(
        [(r["ast"] or 0.0) * 0.55 + (r["ast_pct"] or 0.0) * 0.25 for r in rows],
        higher_is_better=True,
    )
    p_off_imp = _pct_ranks(
        [
            ((r["obpm"] or 0.0) * 0.7 + (r["ows"] or 0.0) * 0.9)
            if (r["obpm"] is not None or r["ows"] is not None)
            else r["offense_score"]
            for r in rows
        ],
        higher_is_better=True,
    )
    p_ball_sec = _pct_ranks([r["tov_pct"] for r in rows], higher_is_better=False)
    p_def_imp = _pct_ranks(
        [
            ((r["dbpm"] or 0.0) * 0.65 + (r["dws"] or 0.0) * 1.4)
            if (r["dbpm"] is not None or r["dws"] is not None)
            else r["defense_score"]
            for r in rows
        ],
        higher_is_better=True,
    )
    p_steals = _pct_ranks(
        [(r["stl"] or 0.0) * 0.6 + (r["stl_pct"] or 0.0) * 0.4 for r in rows],
        higher_is_better=True,
    )
    p_blocks = _pct_ranks(
        [(r["blk"] or 0.0) * 0.6 + (r["blk_pct"] or 0.0) * 0.4 for r in rows],
        higher_is_better=True,
    )
    p_dreb = _pct_ranks(
        [r["drb_pct"] if r["drb_pct"] is not None else r["trb"] for r in rows],
        higher_is_better=True,
    )
    p_bpm = _pct_ranks([r["bpm"] for r in rows], higher_is_better=True)
    p_vorp = _pct_ranks([r["vorp"] for r in rows], higher_is_better=True)
    p_per = _pct_ranks([r["per"] for r in rows], higher_is_better=True)
    p_work = _pct_ranks([(r["mpg"] or 0.0) * 0.7 + (r["games"] or 0) * 0.6 for r in rows], higher_is_better=True)

    # Team win% map for MVP weighting
    team_wp: dict[str, float] = {}
    for tr in conn.execute("SELECT team, wins, losses FROM team_stats WHERE season = ?", (season,)).fetchall():
        w, l = tr["wins"] or 0, tr["losses"] or 0
        team_wp[tr["team"]] = w / (w + l) if (w + l) > 0 else 0.5

    max_g = max((r["games"] or 0 for r in rows), default=1)
    min_qual_mp = max(120, int(max_g * 12))

    scored: list[dict] = []
    now = datetime.now(timezone.utc).isoformat()
    for i, r in enumerate(rows):
        mp = r["mp"] or 0
        g = r["games"] or 0
        gs = r["games_started"]
        pg = _pos_group(r["pos"])

        # Offense 0-100
        raw_off = (
            0.28 * p_off_imp[i]
            + 0.24 * p_scoring[i]
            + 0.16 * p_eff[i]
            + 0.14 * p_play[i]
            + 0.12 * p_per[i]
            + 0.06 * p_ball_sec[i]
        )
        off_s = round(_shrink(raw_off, mp, prior=38.0, k=150.0), 1)

        # Defense 0-100 (positional weighting as in the TikTok: bigs weight rim/rebounding more)
        if pg == "big":
            raw_def = 0.40 * p_def_imp[i] + 0.28 * p_blocks[i] + 0.22 * p_dreb[i] + 0.10 * p_steals[i]
        elif pg == "guard":
            raw_def = 0.45 * p_def_imp[i] + 0.35 * p_steals[i] + 0.12 * p_dreb[i] + 0.08 * p_blocks[i]
        else:
            raw_def = 0.45 * p_def_imp[i] + 0.22 * p_steals[i] + 0.18 * p_blocks[i] + 0.15 * p_dreb[i]
        def_s = round(_shrink(raw_def, mp, prior=38.0, k=150.0), 1)

        # Two-Way 0-100: rewards two-way elite AND allows transcendent offense/defense to carry
        hi, lo = max(off_s, def_s), min(off_s, def_s)
        two_way = round(0.55 * np.sqrt(max(off_s * def_s, 0.0)) + 0.35 * hi + 0.10 * lo, 1)

        # Best Player 0-100 (bigs weight defense slightly higher)
        def_w = 0.36 if pg == "big" else 0.28
        off_w = 1.0 - def_w
        raw_best = 0.58 * (off_w * off_s + def_w * def_s) + 0.22 * p_bpm[i] + 0.12 * p_vorp[i] + 0.08 * p_work[i]
        best_s = round(_shrink(raw_best, mp, prior=35.0, k=180.0), 1)

        qualified = 1 if mp >= min_qual_mp else 0
        # Keep Proof Sports ratings verbatim when preserve_existing=True
        if preserve_existing and r["best_player_score"] is not None:
            off_s = float(r["offense_score"]) if r["offense_score"] is not None else off_s
            def_s = float(r["defense_score"]) if r["defense_score"] is not None else def_s
            two_way = float(r["two_way_score"]) if r["two_way_score"] is not None else two_way
            best_s = float(r["best_player_score"])
            qualified = int(r["qualified"]) if r["qualified"] is not None else qualified
            tier_val = r["tier"] or _tier(best_s)
        else:
            tier_val = _tier(best_s)

        work_s = round(p_work[i], 1)

        # Award Race scores
        wp = team_wp.get(r["team"], 0.5)
        mvp_s = round(0.62 * best_s + 0.22 * p_vorp[i] + 0.16 * (wp * 100.0), 1) if qualified else 0.0
        dpoy_s = round(0.75 * def_s + 0.15 * p_work[i] + 0.10 * (wp * 100.0), 1) if qualified else 0.0
        is_sixth = qualified and g >= 8 and gs is not None and (gs / max(g, 1)) < 0.5
        smoy_s = round(0.65 * best_s + 0.20 * p_scoring[i] + 0.15 * work_s, 1) if is_sixth else 0.0

        pcts = {
            "Scoring": round(p_scoring[i]),
            "Efficiency (TS%)": round(p_eff[i]),
            "Playmaking": round(p_play[i]),
            "Offensive impact": round(p_off_imp[i]),
            "Ball security": round(p_ball_sec[i]),
            "Defensive impact": round(p_def_imp[i]),
            "Steals": round(p_steals[i]),
            "Blocks": round(p_blocks[i]),
            "Def. rebounding": round(p_dreb[i]),
            "Overall impact (BPM)": round(p_bpm[i]),
            "Total value (VORP)": round(p_vorp[i]),
            "Workload": round(p_work[i]),
        }
        sorted_cats = sorted(pcts.items(), key=lambda kv: kv[1], reverse=True)
        strengths = [k for k, _ in sorted_cats[:3]]
        weaknesses = [k for k, _ in sorted_cats[-3:]]

        scored.append({
            "player_id": r["player_id"],
            "pos": (r["pos"] or "").split("-")[0] or "G",
            "offense_score": off_s,
            "defense_score": def_s,
            "two_way_score": two_way,
            "best_player_score": best_s,
            "workload_score": work_s,
            "mvp_score": mvp_s,
            "dpoy_score": dpoy_s,
            "smoy_score": smoy_s,
            "tier": tier_val,
            "qualified": qualified,
            "pos_rank_existing": r["pos_rank"],
            "overall_rank_existing": r["overall_rank"],
            "pct_json": json.dumps(pcts),
            "strengths_json": json.dumps(strengths),
            "weaknesses_json": json.dumps(weaknesses),
        })

    # Assign overall_rank and pos_rank by best_player_score descending
    scored.sort(key=lambda x: x["best_player_score"], reverse=True)
    pos_counts: dict[str, int] = {}
    for idx, s in enumerate(scored, start=1):
        p = s["pos"]
        pos_counts[p] = pos_counts.get(p, 0) + 1
        prk = s["pos_rank_existing"] if (preserve_existing and s["pos_rank_existing"]) else pos_counts[p]
        ork = s["overall_rank_existing"] if (preserve_existing and s["overall_rank_existing"]) else idx
        conn.execute(
            """UPDATE player_stats
               SET offense_score=?, defense_score=?, two_way_score=?, best_player_score=?,
                   workload_score=?, mvp_score=?, dpoy_score=?, smoy_score=?,
                   tier=?, qualified=?, pos_rank=?, overall_rank=?,
                   pct_json=?, strengths_json=?, weaknesses_json=?, updated_at=?
               WHERE season=? AND player_id=?""",
            (
                s["offense_score"], s["defense_score"], s["two_way_score"], s["best_player_score"],
                s["workload_score"], s["mvp_score"], s["dpoy_score"], s["smoy_score"],
                s["tier"], s["qualified"], prk, ork,
                s["pct_json"], s["strengths_json"], s["weaknesses_json"], now,
                season, s["player_id"],
            ),
        )
    conn.commit()
    return n
