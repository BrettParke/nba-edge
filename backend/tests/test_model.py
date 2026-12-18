"""Unit tests for NBA Edge model, oddsmath, ratings, injuries, and API."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from nbaedge import analytics, config, db, model, oddsmath, ratings
from nbaedge.api import app
from nbaedge.sources import espn, fanduel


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
    assert r2.status_code == 404

    # Refresh fails closed when no token or opt-in is configured
    r3 = client.post("/api/refresh")
    assert r3.status_code == 403


def test_slate_relative_dates_in_eastern_time(tmp_path, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2027, 1, 1, 2, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(analytics, "datetime", FixedDateTime)
    db_file = tmp_path / "slate.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)
    conn.executemany(
        """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, status)
           VALUES (?, 2027, ?, ?, 'SA', 'CLE', ?, ?, ?)""",
        [
            ("yesterday", "2026-12-30", "2026-12-31T01:00Z", 118, 104, "final"),
            ("tomorrow", "2027-01-01", "2027-01-02T01:00Z", None, None, "scheduled"),
        ],
    )
    conn.commit()
    conn.close()

    client = TestClient(app)
    dates = ["2026-12-30", "2026-12-31", "2027-01-01"]
    today = client.get("/api/slate?season=2027")
    assert today.status_code == 200
    assert today.json()["date"] == dates[1]
    assert today.json()["available_dates"] == dates
    assert today.json()["games"] == []

    yesterday = client.get(f"/api/slate?season=2027&date={dates[0]}")
    assert yesterday.status_code == 200
    assert yesterday.json()["available_dates"] == dates
    final, = yesterday.json()["games"]
    assert (final["game_id"], final["status"], final["home_score"], final["away_score"]) == ("yesterday", "final", 118, 104)

    tomorrow = client.get(f"/api/slate?season=2027&date={dates[2]}")
    assert tomorrow.status_code == 200
    assert tomorrow.json()["available_dates"] == dates
    scheduled, = tomorrow.json()["games"]
    assert (scheduled["game_id"], scheduled["status"]) == ("tomorrow", "scheduled")


def test_slate_and_matchup_use_logged_picks_after_start(tmp_path, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 12, 19, 2, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(analytics, "datetime", FixedDateTime)
    db_file = tmp_path / "slate.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(db, "maybe_refresh_in_background", lambda: None)
    conn = db.connect(db_file)
    db.init_db(conn)
    conn.executemany(
        """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, status)
           VALUES (?, 2027, ?, ?, 'DEN', 'ATL', ?)""",
        [
            ("final", "2026-12-17", "2026-12-18T02:00Z", "final"),
            ("past-unlogged", "2026-12-17", "2026-12-18T01:00Z", "scheduled"),
            ("live", "2026-12-18", "2026-12-19T01:00Z", "live"),
            ("pregame", "2026-12-18", "2026-12-19T03:00Z", "scheduled"),
        ],
    )
    conn.execute(
        """INSERT INTO projections(game_id, season, computed_at, home_rating, away_rating, hca_pts,
               rest_adj_pts, injury_adj_pts, home_injury_pts, away_injury_pts, proj_margin,
               proj_spread_home, home_win_prob, away_win_prob, model_ml_home, model_ml_away)
           SELECT game_id, season, '2026-12-17T18:00Z', 4, 0, 2, 0, 0, 0, 0, 6, -6, 0.7, 0.3, -233, 233
           FROM games"""
    )
    conn.execute(
        """INSERT INTO odds_snapshots(game_id, captured_at, book, spread_home, ml_home, ml_away)
           SELECT game_id, '2026-12-18T02:00Z', 'fanduel', -3.5, -172, 145 FROM games"""
    )
    conn.executemany(
        """INSERT INTO picks(game_id, market, side, logged_at, book, line, price, edge, result)
           VALUES (?, ?, ?, '2026-12-17T18:00Z', 'fanduel', ?, ?, 4, ?)""",
        [
            ("final", "spread", "away", 7.5, -118, "win"),
            ("final", "ml", "home", None, -174, "loss"),
            ("live", "spread", "away", 7.5, -118, None),
            ("pregame", "ml", "away", None, 160, None),
        ],
    )
    conn.commit()
    conn.close()

    client = TestClient(app)
    past = client.get("/api/slate?season=2027&date=2026-12-17").json()
    assert past["plays_count"] == 1
    assert [g["game_id"] for g in past["games"]] == ["final", "past-unlogged"]
    today = client.get("/api/slate?season=2027").json()
    assert today["plays_count"] == 2

    for game in past["games"] + today["games"]:
        game_id = game["game_id"]
        detail = client.get(f"/api/games/{game_id}").json()
        assert detail["logged_picks"] == game["logged_picks"]
        assert detail["edges"] == game["edges"]
        assert game["odds"]["ml_home"] == -172
        if game_id == "pregame":
            assert game["logged_picks"] is None
            assert game["edges"]["spread_play"]["team"] == "DEN"
            assert game["edges"]["ml_play"]["price"] == -172
            continue
        assert all(edge is None for edge in game["edges"].values())
        assert [
            (pick["market"], pick["team"], pick["line"], pick["price"], pick["result"])
            for pick in game["logged_picks"]
        ] == {
            "final": [("spread", "ATL", 7.5, -118, "win"), ("ml", "DEN", None, -174, "loss")],
            "live": [("spread", "ATL", 7.5, -118, None)],
            "past-unlogged": [],
        }[game_id]


def test_model_recent_plays_include_bet_teams(tmp_path, monkeypatch):
    db_file = tmp_path / "model.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)
    conn.executemany(
        """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, neutral, status)
           VALUES (?, 2027, ?, ?, ?, ?, ?, ?, 1, 'final')""",
        [
            (f"g{i}", f"2026-12-0{i}", f"2026-12-0{i}T20:00Z", "SA", "CLE", 120, 100)
            for i in range(1, 6)
        ] + [
            ("sa-home", "2026-12-06", "2026-12-06T20:00Z", "SA", "CLE", 120, 100),
            ("sa-away", "2026-12-06", "2026-12-06T21:00Z", "CLE", "SA", 100, 120),
            ("spread-only", "2026-12-06", "2026-12-06T22:00Z", "SA", "CLE", 120, 100),
            ("moneyline-only", "2026-12-06", "2026-12-06T23:00Z", "CLE", "SA", 100, 120),
        ],
    )
    conn.executemany(
        "INSERT INTO closing_odds(game_id, provider, spread_home, ml_home, ml_away) VALUES (?, 'ESPN', ?, ?, ?)",
        [("sa-home", -15.5, -110, -110), ("sa-away", 15.5, -110, -110),
         ("spread-only", -15.5, None, None), ("moneyline-only", None, -110, -110)],
    )
    conn.executemany(
        """INSERT INTO picks(game_id, market, side, logged_at, book, line, price, edge, result)
           VALUES ('sa-home', ?, 'away', '2026-12-06T19:00Z', 'fanduel', ?, ?, ?, ?)""",
        [("spread", 20.5, -118, 4.2, "win"), ("ml", None, -174, 3.9, "loss")],
    )
    conn.commit()
    conn.close()

    response = TestClient(app).get("/api/model?season=2027")
    assert response.status_code == 200
    plays = {p["game_id"]: p for p in response.json()["backtest"]["recent_plays"]}
    for game_id, ats_side, ml_side in [("sa-home", "away", "home"), ("sa-away", "home", "away")]:
        assert (plays[game_id]["ats_pick"]["side"], plays[game_id]["ats_pick"]["team"]) == (ats_side, "CLE")
        assert (plays[game_id]["ml_pick"]["side"], plays[game_id]["ml_pick"]["team"]) == (ml_side, "SA")
    assert plays["spread-only"]["ats_pick"]["team"] == "CLE"
    assert plays["spread-only"]["ml_pick"] is None
    assert plays["moneyline-only"]["ats_pick"] is None
    assert plays["moneyline-only"]["ml_pick"]["team"] == "SA"

    data = response.json()
    assert {
        p["market"]: (p["team"], p["line"], p["price"], p["result"]) for p in data["logged_picks"]
    } == {
        "spread": ("CLE", 20.5, -118, "win"),
        "ml": ("CLE", None, -174, "loss"),
    }
    assert data["logged_record"] == {
        "spread": {"wins": 1, "losses": 0, "pushes": 0, "pending": 0},
        "ml": {"wins": 0, "losses": 1, "pushes": 0, "pending": 0},
    }


def test_model_logged_record_includes_picks_outside_recent_list(tmp_path, monkeypatch):
    db_file = tmp_path / "model.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)
    conn.executemany(
        """INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, status)
           VALUES (?, ?, ?, '2026-12-18T02:00Z', 'DEN', 'ATL', 'scheduled')""",
        [(f"g{i}", 2027, "2026-12-17") for i in range(51)] + [("previous", 2026, "2025-12-17")],
    )
    conn.executemany(
        """INSERT INTO picks(game_id, market, side, logged_at, book, line, price, edge, result)
           VALUES (?, 'spread', 'away', ?, 'fanduel', 7.5, -110, 3, ?)""",
        [("g0", "2026-12-16T18:00Z", "win"), ("g1", "2026-12-17T18:00Z", "push"),
         ("previous", "2025-12-17T18:00Z", "loss")]
        + [(f"g{i}", "2026-12-17T18:00Z", None) for i in range(2, 51)],
    )
    conn.commit()
    conn.close()

    response = TestClient(app).get("/api/model?season=2027")
    assert response.status_code == 200
    data = response.json()
    assert len(data["logged_picks"]) == 50
    assert {p["game_id"] for p in data["logged_picks"]} == {f"g{i}" for i in range(1, 51)}
    assert data["logged_record"] == {
        "spread": {"wins": 1, "losses": 0, "pushes": 1, "pending": 49},
        "ml": {"wins": 0, "losses": 0, "pushes": 0, "pending": 0},
    }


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


def test_part2_teams_outlook_rosters_and_worst_players(tmp_path, monkeypatch):
    db_file = tmp_path / "part2.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)

    # Seed team stats for 3 teams (2 West, 1 East)
    conn.execute(
        """INSERT INTO team_stats(season, team, wins, losses, srs, net_rtg, off_rtg, def_rtg, power_score, off_score, def_score)
           VALUES (2027,'SA',19,5,10.0,10.5,119.4,108.9,99.5,95.0,91.0)"""
    )
    conn.execute(
        """INSERT INTO team_stats(season, team, wins, losses, srs, net_rtg, off_rtg, def_rtg, power_score, off_score, def_score)
           VALUES (2027,'BOS',15,8,6.6,8.8,116.3,107.5,80.9,76.0,93.0)"""
    )
    conn.execute(
        """INSERT INTO team_stats(season, team, wins, losses, srs, net_rtg, off_rtg, def_rtg, power_score, off_score, def_score)
           VALUES (2027,'SAC',2,20,-13.0,-13.3,105.0,118.3,12.0,15.0,14.0)"""
    )

    # Seed completed + remaining games for L10 form and schedule projection
    conn.execute(
        "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, status) VALUES ('f1',2027,'2026-12-01','2026-12-02T01:00Z','SA','SAC',120,100,'final')"
    )
    conn.execute(
        "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, status) VALUES ('f2',2027,'2026-12-05','2026-12-06T01:00Z','BOS','SA',110,115,'final')"
    )
    conn.execute(
        "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, status) VALUES ('s1',2027,'2026-12-20','2026-12-21T01:00Z','SA','SAC','scheduled')"
    )

    # Seed players: 2 qualified regulars with >=20 MPG & >=10 G, 1 low-MPG player (excluded from Worst)
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, age, games, games_started, mpg, mp,
                                    pts, trb, ast, ts_pct, bpm, dbpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified, overall_rank)
           VALUES (2027,'wemby','Victor Wembanyama','SA','C',22,24,24,33.0,792,31.0,12.0,3.5,0.63,14.0,5.0,3.4,94.0,96.0,95.0,99.0,'MVP Candidate',1,1)"""
    )
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, age, games, games_started, mpg, mp,
                                    pts, trb, ast, ts_pct, bpm, dbpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified, overall_rank)
           VALUES (2027,'sa-role','Stephon Castle','SA','PG',21,22,18,27.0,594,12.0,4.0,5.0,0.52,-1.2,0.5,0.4,54.0,68.0,61.0,62.0,'Starter',1,80)"""
    )
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, age, games, games_started, mpg, mp,
                                    pts, trb, ast, ts_pct, bpm, dbpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified, overall_rank)
           VALUES (2027,'bad-regular','Struggling Starter','SAC','SF',24,20,15,25.0,500,7.0,3.0,1.0,0.44,-5.8,-2.1,-0.9,30.2,21.5,25.0,35.2,'Bench / Developing',1,480)"""
    )
    conn.execute(
        """INSERT INTO player_stats(season, player_id, name, team, pos, age, games, games_started, mpg, mp,
                                    pts, trb, ast, ts_pct, bpm, dbpm, vorp,
                                    offense_score, defense_score, two_way_score, best_player_score, tier, qualified, overall_rank)
           VALUES (2027,'deep-bench','Deep Bench Guy','SAC','PF',20,15,0,8.5,128,2.0,1.0,0.5,0.40,-7.0,-3.0,-0.4,20.0,18.0,19.0,22.0,'Bench / Developing',1,499)"""
    )
    conn.execute(
        "INSERT INTO injuries(team, player_name, position, status, comment, updated_at) VALUES ('SA','Stephon Castle','PG','Out','Ankle','2026-12-15T00:00:00Z')"
    )
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('season', '2027')")
    conn.commit()
    conn.close()

    client = TestClient(app)

    # 1. Enriched Team Rankings
    rt = client.get("/api/teams")
    assert rt.status_code == 200
    tdata = rt.json()
    assert tdata["teams"][0]["team"] == "SA"
    assert tdata["teams"][0]["power_rank"] == 1
    assert tdata["teams"][0]["off_rank"] == 1
    assert tdata["teams"][0]["def_rank"] == 2
    assert tdata["best_defense"][0]["team"] == "BOS"
    assert tdata["best_offense"][0]["team"] == "SA"

    # 2. Team Outlook (East & West 15 teams each, L10 form, 82-game projections)
    ro = client.get("/api/outlook")
    assert ro.status_code == 200
    odata = ro.json()
    assert len(odata["east"]) == 15
    assert len(odata["west"]) == 15
    sa_out = next(t for t in odata["west"] if t["team"] == "SA")
    sac_out = next(t for t in odata["west"] if t["team"] == "SAC")
    assert sa_out["last10"] == "2-0"
    assert sa_out["last10_margin"] == 12.5
    assert sa_out["proj_w"] + sa_out["proj_l"] == 82
    assert sa_out["proj_w"] > sac_out["proj_w"]
    assert sa_out["seed"] == 1 and sa_out["outlook"] == "Playoffs"
    assert sac_out["outlook"] == "Lottery"

    # 3. Team Rosters (supports BRef alias SAS -> SA, Team Rank + League Rank + injury badge)
    rr = client.get("/api/rosters/SAS")
    assert rr.status_code == 200
    rdata = rr.json()
    assert rdata["team"]["abbr"] == "SA"
    assert rdata["team"]["power_rank"] == 1
    assert len(rdata["roster"]) == 2
    assert rdata["roster"][0]["team_rank"] == 1
    assert rdata["roster"][0]["league_rank"] == 1
    assert rdata["roster"][1]["team_rank"] == 2
    assert rdata["roster"][1]["league_rank"] == 80
    assert rdata["roster"][1]["injury_status"] == "Out"
    assert client.get("/api/rosters/NOPE").status_code == 404

    # 4. Worst Players (Regulars Only: 20+ MPG, 10+ games, excludes deep-bench 8.5 MPG)
    rw = client.get("/api/players/worst")
    assert rw.status_code == 200
    wdata = rw.json()
    assert wdata["eligible_count"] == 3
    assert wdata["worst_overall"][0]["player_id"] == "bad-regular"
    assert wdata["worst_overall"][0]["worst_rank"] == 1
    assert all(p["player_id"] != "deep-bench" for p in wdata["worst_overall"])
    assert wdata["worst_offense"][0]["player_id"] == "bad-regular"
    assert wdata["worst_defense"][0]["player_id"] == "bad-regular"

    # 5. Player Profile (returns percentiles, team info, teammates, injury, upcoming games, 404 on unknown)
    rp = client.get("/api/players/wemby")
    assert rp.status_code == 200
    pdata = rp.json()
    assert pdata["player"]["player_id"] == "wemby"
    assert pdata["team"]["abbr"] == "SA"
    assert pdata["injury"] is None
    assert len(pdata["teammates"]) == 1
    assert pdata["teammates"][0]["player_id"] == "sa-role"
    rp_inj = client.get("/api/players/sa-role")
    assert rp_inj.status_code == 200
    assert rp_inj.json()["injury"]["status"] == "Out"
    assert client.get("/api/players/does-not-exist").status_code == 404

    # 6. Team Profile (supports BRef alias SAS -> SA, Four Factors, roster, injuries, recent/upcoming games, 404)
    rtp = client.get("/api/teams/SAS")
    assert rtp.status_code == 200
    tpdata = rtp.json()
    assert tpdata["team"]["abbr"] == "SA"
    assert tpdata["team"]["power_rank"] == 1
    assert len(tpdata["roster"]) == 2
    assert len(tpdata["injuries"]) == 1
    assert tpdata["injuries"][0]["player_id"] == "sa-role"
    assert len(tpdata["recent_games"]) == 2
    assert client.get("/api/teams/NOPE").status_code == 404


def test_injury_impact_discounts_long_absences_and_espn_gtd(tmp_path, monkeypatch):
    db_file = tmp_path / "avail.sqlite"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    conn = db.connect(db_file)
    db.init_db(conn)
    for i in range(20):
        conn.execute(
            "INSERT INTO games(game_id, season, game_date, tipoff_utc, home_team, away_team, home_score, away_score, status) VALUES (?,2027,'2026-12-01','2026-12-02T01:00Z','OKC','SA',110,100,'final')",
            (f"g{i}",),
        )
    for pid, name, games in (("regular", "Regular Starter", 20), ("longterm", "Long Term", 2)):
        conn.execute(
            """INSERT INTO player_stats(season, player_id, name, team, pos, games, mpg, bpm, best_player_score)
               VALUES (2027, ?, ?, 'OKC', 'F', ?, 32.0, 4.0, 60.0)""",
            (pid, name, games),
        )
        conn.execute(
            "INSERT INTO injuries(team, player_name, position, status, comment, updated_at) VALUES ('OKC', ?, 'F', 'Out', '', '2026-12-15T00:00:00Z')",
            (name,),
        )
    conn.commit()

    pts, items = model.team_injury_impact(conn, 2027, "OKC")
    by_name = {i["player_name"]: i for i in items}
    full = model.player_out_impact({"mpg": 32.0, "bpm": 4.0, "best_player_score": 60.0})
    assert by_name["Regular Starter"]["impact_pts"] == full
    assert by_name["Long Term"]["impact_pts"] == round(full * 0.1, 2)
    assert pts == round(full + full * 0.1, 2)
    conn.close()

    feed = {"injuries": [{"displayName": "Oklahoma City Thunder", "injuries": [
        {"athlete": {"displayName": "Probable Guy"}, "status": "Out", "details": {"fantasyStatus": {"abbreviation": "GTD"}}},
        {"athlete": {"displayName": "Out Guy"}, "status": "Out", "details": {"fantasyStatus": {"abbreviation": "OUT"}}},
    ]}]}
    monkeypatch.setattr(espn, "_get", lambda *a, **k: feed)
    statuses = {i["player_name"]: i["status"] for i in espn.fetch_injuries()}
    assert statuses == {"Probable Guy": "Day-To-Day", "Out Guy": "Out"}
