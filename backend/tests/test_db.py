import asyncio
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call

import pytest

from nbaedge import config, db, ingest
from nbaedge.api import api_slate


@pytest.mark.parametrize(
    ("sync_results", "intervals"),
    [([True, False], [300, 300]), ([False, True], [60, 300])],
)
def test_remote_sync_polling_interval(monkeypatch, sync_results, intervals):
    sync = Mock(side_effect=sync_results)
    auto_refresh = Mock()
    clock = Mock()
    clock.sleep.side_effect = [None, StopIteration]
    threads = Mock()
    monkeypatch.setattr(db, "sync_remote_db", sync)
    monkeypatch.setattr(db, "maybe_refresh_in_background", auto_refresh)
    monkeypatch.setattr(db, "time", clock)
    monkeypatch.setattr(db, "threading", threads)

    db.start_remote_sync()

    sync.assert_called_once_with()
    auto_refresh.assert_called_once_with()
    threads.Thread.return_value.start.assert_called_once_with()
    with pytest.raises(StopIteration):
        threads.Thread.call_args.kwargs["target"]()
    assert sync.call_args_list == [call(), call()]
    assert clock.sleep.call_args_list == [call(seconds) for seconds in intervals]
    assert auto_refresh.call_args_list == [call(), call()]


@pytest.fixture
def hosted_db(tmp_path, monkeypatch):
    folder = tmp_path / "remote"
    folder.mkdir()
    path = folder / "nba_edge.initial.sqlite"
    monkeypatch.setattr(config, "DB_PATH", path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_REPO", "example/nba-edge")
    monkeypatch.setenv("NBA_EDGE_DB", str(path))
    monkeypatch.setattr(db, "_remote_synced", True)
    return path


def _write_stamp(path, stamp):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS games (game_id TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        if stamp is not None:
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('last_refresh', ?)", (stamp,))


def test_get_last_refresh_missing_invalid_and_utc(hosted_db):
    assert db.get_last_refresh() is None
    assert not hosted_db.exists()
    _write_stamp(hosted_db, None)
    assert db.get_last_refresh() is None
    _write_stamp(hosted_db, "invalid")
    assert db.get_last_refresh() is None
    _write_stamp(hosted_db, "2026-12-17T06:00:00-05:00")
    assert db.get_last_refresh(str(hosted_db)) == datetime(2026, 12, 17, 11, tzinfo=timezone.utc)


@pytest.mark.parametrize("minutes", [-30, 0, 30])
def test_remote_sync_only_replaces_local_with_newer_release(hosted_db, minutes):
    stamp = datetime.now(timezone.utc)
    _write_stamp(hosted_db, stamp.isoformat())
    remote = hosted_db.parent.parent / "release.sqlite"
    _write_stamp(remote, (stamp + timedelta(minutes=minutes)).isoformat())

    assert db.sync_remote_db(lambda *_: remote.read_bytes())

    assert (config.DB_PATH != hosted_db) == (minutes > 0)
    assert db.get_last_refresh() == stamp + timedelta(minutes=max(0, minutes))
    assert list(hosted_db.parent.glob("*.sqlite")) == [config.DB_PATH]


@pytest.mark.parametrize("age", [None, timedelta(hours=1)])
def test_auto_refresh_is_single_flight_and_publishes_a_staged_copy(hosted_db, monkeypatch, age):
    now = datetime.now(timezone.utc)
    _write_stamp(hosted_db, (now - age).isoformat() if age is not None else None)
    threads = Mock()
    monkeypatch.setattr(db, "threading", threads)

    def refresh(*, db_path):
        assert config.DB_PATH == hosted_db
        assert db_path != hosted_db
        with closing(sqlite3.connect(db_path)) as staged:
            assert staged.execute("SELECT game_id FROM games").fetchall() == [("saved-in-wal",)]
        _write_stamp(db_path, now.isoformat())

    monkeypatch.setattr(ingest, "refresh", refresh)
    with closing(db.connect()) as reader:
        with reader:
            reader.execute("INSERT INTO games VALUES ('saved-in-wal')")
        assert db.maybe_refresh_in_background()
        assert not db.maybe_refresh_in_background()
        threads.Thread.return_value.start.assert_called_once_with()
        assert threads.Thread.call_args.kwargs["daemon"] is True
        threads.Thread.call_args.kwargs["target"]()

        assert db.get_last_refresh() == now
        assert config.DB_PATH != hosted_db
        assert not db.maybe_refresh_in_background()
        assert hosted_db.exists()
        assert reader.execute("SELECT game_id FROM games").fetchone()[0] == "saved-in-wal"
    assert list(hosted_db.parent.glob("*.sqlite")) == [config.DB_PATH]


def test_auto_refresh_skips_fresh_db(hosted_db, monkeypatch):
    _write_stamp(hosted_db, datetime.now(timezone.utc).isoformat())
    threads = Mock()
    monkeypatch.setattr(db, "threading", threads)

    assert not db.maybe_refresh_in_background()
    threads.Thread.assert_not_called()


def test_auto_refresh_waits_for_initial_remote_snapshot(hosted_db, monkeypatch):
    monkeypatch.setattr(db, "_remote_synced", False)
    threads = Mock()
    monkeypatch.setattr(db, "threading", threads)

    assert db.get_last_refresh() is None
    assert not db.maybe_refresh_in_background()
    threads.Thread.assert_not_called()


@pytest.mark.parametrize("failure", ["exception", "invalid", "new_remote"])
def test_auto_refresh_discards_failed_or_superseded_staging(hosted_db, monkeypatch, failure):
    now = datetime.now(timezone.utc)
    stale = now - timedelta(hours=1)
    _write_stamp(hosted_db, stale.isoformat())
    threads = Mock()
    monkeypatch.setattr(db, "threading", threads)

    def refresh(*, db_path):
        if failure == "exception":
            raise RuntimeError("provider unavailable")
        if failure == "invalid":
            with closing(sqlite3.connect(db_path)) as conn, conn:
                conn.execute("DELETE FROM meta")
            return
        release = hosted_db.parent.parent / "release.sqlite"
        _write_stamp(release, now.isoformat())
        assert db.sync_remote_db(lambda *_: release.read_bytes())
        _write_stamp(db_path, (now + timedelta(seconds=1)).isoformat())

    monkeypatch.setattr(ingest, "refresh", refresh)
    assert db.maybe_refresh_in_background()
    threads.Thread.call_args.kwargs["target"]()

    assert not db._refresh_lock.locked()
    assert list(hosted_db.parent.glob("*.sqlite")) == [config.DB_PATH]
    assert db.get_last_refresh() == (now if failure == "new_remote" else stale)


def test_ingest_refresh_uses_explicit_db_path(hosted_db, monkeypatch):
    original_stamp = datetime.now(timezone.utc) - timedelta(hours=1)
    _write_stamp(hosted_db, original_stamp.isoformat())
    staging = hosted_db.parent / "staging.sqlite"
    monkeypatch.setattr(ingest, "sync_teams", lambda conn: [])
    monkeypatch.setattr(ingest, "sync_schedule", lambda conn, season, teams: 0)
    monkeypatch.setattr(ingest, "sync_bref", lambda conn, season: (0, 0))
    monkeypatch.setattr(ingest, "log_and_grade_picks", lambda conn, season: 0)

    ingest.refresh(2000, fetch_closing=False, db_path=staging)

    assert db.get_last_refresh(staging) > original_stamp
    assert config.DB_PATH == hosted_db
    assert db.get_last_refresh() == original_stamp


def test_slate_checks_freshness_and_serves_current_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "nba_edge.sqlite"
    monkeypatch.setattr(config, "DB_PATH", path)
    now = datetime.now(timezone.utc).isoformat()
    with closing(db.connect()) as conn:
        db.init_db(conn)
    _write_stamp(path, now)
    refresh = Mock(return_value=True)
    monkeypatch.setattr(db, "maybe_refresh_in_background", refresh)

    assert asyncio.run(api_slate(date="2026-12-17", season=2027))["last_refresh"] == now
    refresh.assert_called_once_with()


@pytest.mark.parametrize("finishes", [True, False])
def test_slate_waits_for_stale_snapshot_refresh(hosted_db, monkeypatch, finishes):
    stale = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    fresh = datetime.now(timezone.utc).isoformat()
    with closing(db.connect()) as conn:
        db.init_db(conn)
    _write_stamp(hosted_db, stale)
    release = threading.Event()

    def refresh(*, db_path):
        release.wait(5)
        _write_stamp(db_path, fresh)

    monkeypatch.setattr(ingest, "refresh", refresh)
    monkeypatch.setattr(db, "REFRESH_WAIT_SECONDS", 5 if finishes else 0.1)
    if finishes:
        threading.Timer(0.2, release.set).start()

    res = asyncio.run(api_slate(date="2026-12-25", season=2027))

    assert res["last_refresh"] == (fresh if finishes else stale)
    assert res["refreshing"] is not finishes
    release.set()
    for _ in range(50):
        if not db.refresh_in_progress():
            break
        time.sleep(0.1)
    assert not db.refresh_in_progress()
