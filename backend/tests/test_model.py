"""Unit tests for NBA Edge model, oddsmath, ratings, injuries, and API."""
from __future__ import annotations

from fastapi.testclient import TestClient

from nbaedge import config, db, model, oddsmath, ratings
from nbaedge.api import app
from nbaedge.sources import fanduel


def test_oddsmath_roundtrip_and_edges():
    assert abs(oddsmath.implied_prob(-110) - 0.5238) < 1e-3
    assert oddsmath.to_american(0.5) == -100
    assert oddsmath.to_american(0.6) == -150
    assert oddsmath.to_american(0.4) == 150
    edge = oddsmath.prob_edge_pct(0.58, -110, -110)
    assert edge == 8.0
    assert oddsmath.grade_spread(6, -4.5, "home") == "win"
    assert oddsmath.grade_spread(4, -4.5, "home") == "loss"
    assert oddsmath.grade_spread(4, -4.0, "home") == "push"


def test_rest_and_player_out_impact():
    # Home on B2B, away rested -> negative for home
    adj = model.rest_adjustment(0, 2, 1, 0, 0, 0)
    assert adj < -1.5
    # MVP star out -> capped high impact
    star = {"mpg": 35.0, "bpm": 9.5, "best_player_score": 95.0}
    bench = {"mpg": 11.0, "bpm": -3.0, "best_player_score": 38.0}
    assert 3.5 <= model.player_out_impact(star) <= 4.5
    assert model.player_out_impact(bench) == 0.0


def test_fanduel_parser():
    sample = {
        "attachments": {
            "events": {
                "101": {"name": "San Antonio Spurs @ Cleveland Cavaliers", "openDate": "2026-12-16T01:00:00Z"},
            },
            "markets": {
                "m1": {
                    "eventId": 101, "marketType": "MATCH_HANDICAP_(2-WAY)",
                    "marketStatus": "OPEN", "inPlay": False,
                    "runners": [
                        {"runnerStatus": "ACTIVE", "handicap": -3.5, "result": {"type": "HOME"},
                         "winRunnerOdds": {"americanDisplayOdds": {"americanOddsInt": -110}}},
                        {"runnerStatus": "ACTIVE", "handicap": 3.5, "result": {"type": "AWAY"},
                         "winRunnerOdds": {"americanDisplayOdds": {"americanOddsInt": -110}}},
                    ],
                },
                "m2": {
                    "eventId": 101, "marketType": "MONEY_LINE",
                    "marketStatus": "OPEN", "inPlay": False,
                    "runners": [
                        {"runnerStatus": "ACTIVE", "result": {"type": "HOME"},
                         "winRunnerOdds": {"americanDisplayOdds": {"americanOddsInt": -160}}},
                        {"runnerStatus": "ACTIVE", "result": {"type": "AWAY"},
                         "winRunnerOdds": {"americanDisplayOdds": {"americanOddsInt": 135}}},
                    ],
                },
            },
        }
    }
    ev = fanduel.parse_events(sample)
    assert len(ev) == 1
    assert ev[0]["home_team"] == "CLE"
    assert ev[0]["away_team"] == "SA"
    assert ev[0]["spread_home"] == -3.5
    assert ev[0]["ml_home"] == -160


def test_end_to_end_db_and_api(tmp_path, monkeypatch):
    db_file = tmp_path / "test.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)

    # Seed two teams, two players, one injury (Out), two finished games, one scheduled game
    conn.execute(
        "INSERT INTO team_stats(season, team, wins, losses, srs, net_rtg, off_rtg, def_rtg, power_score) VALUES (2027,'SA',20,5,9.5,10.0,118.0,108.0,98.0)"
    )
    conn.execute(
        "INSERT INTO team_stats(season, team, wins, losses, srs, net_rtg, off_rtg, def_rtg, power_score) VALUES (2027,'CLE',15,10,2.5,3.0,114.0,111.0,75.0)"
    )
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, games, mpg, mp, pts, trb, ast, stl, blk, ts_pct, per, bpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified)
           VALUES (2027,'victor-wembanyama','Victor Wembanyama','SA','C',24,32.0,768,32.0,12.0,3.5,1.5,3.7,0.63,37.0,15.0,3.4,94.0,87.0,93.5,100.0,'MVP Tier',1)"""
    )
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, games, mpg, mp, pts, trb, ast, stl, blk, ts_pct, per, bpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified)
           VALUES (2027,'donovan-mitchell','Donovan Mitchell','CLE','SG',24,34.0,816,26.0,4.5,5.0,1.4,0.4,0.59,23.0,5.0,1.6,85.0,62.0,78.0,83.0,'All-NBA',1)"""
    )
    conn.execute(
        "INSERT INTO injuries(team, player_name, position, status, comment, updated_at) VALUES ('CLE','Donovan Mitchell','SG','Out','Rest','2026-12-15T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, status) VALUES ('g1',2027,'2026-12-10','2026-12-11T01:00Z','SA','CLE',118,104,'final')"
    )
    conn.execute(
        "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, status) VALUES ('g2',2027,'2026-12-15','2026-12-16T01:00Z','CLE','SA','scheduled')"
    )
    conn.execute(
        "INSERT INTO odds_snapshots(game_id, captured_at, book, spread_home, spread_home_price, spread_away_price, ml_home, ml_away) VALUES ('g2','2026-12-15T12:00Z','fanduel',2.5,-110,-110,120,-142)"
    )
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('season', '2027')")
    conn.commit()

    ratings.compute_player_scores(conn, 2027, preserve_existing=True)
    model.compute_rest_flags(conn, 2027)
    n_proj = model.compute_projections(conn, 2027)
    assert n_proj == 1
    conn.close()

    client = TestClient(app)
    r = client.get("/api/slate?date=2026-12-15")
    assert r.status_code == 200
    body = r.json()
    assert len(body["games"]) == 1
    assert body["games"][0]["projection"]["injury_adj_pts"] < 0  # CLE missing Mitchell hurts home

    r2 = client.get("/api/players/compare?a=victor-wembanyama&b=donovan-mitchell")
    assert r2.status_code == 200
    assert r2.json()["winner"] == "Victor Wembanyama"

    # Refresh fails closed when no token or opt-in is configured
    r3 = client.post("/api/refresh")
    assert r3.status_code == 403


def test_accented_injury_and_empty_backtest_and_smoy(tmp_path, monkeypatch):
    db_file = tmp_path / "edge.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)

    # Empty backtest includes recent_plays list
    bt = model.run_walk_forward_backtest(conn, 2027)
    assert bt["recent_plays"] == []

    # Accented Proof Sports player matched by ASCII ESPN injury name
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, games, games_started, mpg, mp, pts, trb, ast, stl, blk, ts_pct, per, bpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified)
           VALUES (2027,'luka-doncic','Luka Dončić','LAL','PG',24,NULL,36.0,864,33.0,9.0,9.0,1.5,0.5,0.62,31.0,10.5,2.8,95.0,60.0,82.0,96.0,'MVP Tier',1)"""
    )
    conn.execute(
        "INSERT INTO injuries(team, player_name, position, status, comment, updated_at) VALUES ('LAL','Luka Doncic','PG','Out','Knee','2026-12-15T00:00:00Z')"
    )
    conn.commit()

    pts, items = model.team_injury_impact(conn, 2027, "LAL")
    assert pts > 3.0
    assert items[0]["moves_line"] is True

    # Unknown games_started (NULL) must not qualify for Sixth Man
    ratings.compute_player_scores(conn, 2027, preserve_existing=True)
    smoy = conn.execute("SELECT smoy_score FROM player_stats WHERE player_id='luka-doncic'").fetchone()["smoy_score"]
    assert smoy == 0.0
    conn.close()
