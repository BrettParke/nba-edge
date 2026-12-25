"""SQLite schema and connection helpers."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import requests

from . import config

log = logging.getLogger("nbaedge")
RELEASE_TAG, RELEASE_ASSET = "data", "nba_edge.sqlite"
SYNC_SECONDS = 300
REFRESH_MAX_AGE_SECONDS = 30 * 60
REFRESH_WAIT_SECONDS = 45
_remote_synced = False
_snapshot_lock = threading.Lock()
_refresh_lock = threading.Lock()
_snapshot_users: dict[Path, int] = {}


def is_remote_synced() -> bool:
    return _remote_synced

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    abbr TEXT PRIMARY KEY,
    bref_abbr TEXT NOT NULL,
    espn_id TEXT,
    name TEXT NOT NULL,
    conference TEXT NOT NULL,
    division TEXT NOT NULL,
    logo TEXT,
    color TEXT
);

CREATE TABLE IF NOT EXISTS games (
    game_id TEXT PRIMARY KEY,
    season INTEGER NOT NULL,
    game_date TEXT NOT NULL,
    tipoff_utc TEXT NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    home_score INTEGER,
    away_score INTEGER,
    neutral INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'scheduled',
    home_rest_days INTEGER,
    away_rest_days INTEGER,
    home_b2b INTEGER NOT NULL DEFAULT 0,
    away_b2b INTEGER NOT NULL DEFAULT 0,
    home_3in4 INTEGER NOT NULL DEFAULT 0,
    away_3in4 INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_games_season_date ON games(season, game_date);

CREATE TABLE IF NOT EXISTS closing_odds (
    game_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    spread_home REAL,
    ml_home REAL,
    ml_away REAL,
    total REAL,
    open_spread_home REAL,
    open_ml_home REAL,
    open_ml_away REAL,
    PRIMARY KEY (game_id, provider)
);

CREATE TABLE IF NOT EXISTS odds_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    book TEXT NOT NULL,
    spread_home REAL,
    spread_home_price REAL,
    spread_away_price REAL,
    ml_home REAL,
    ml_away REAL,
    total REAL
);
CREATE INDEX IF NOT EXISTS idx_odds_snap_game ON odds_snapshots(game_id, captured_at);

CREATE TABLE IF NOT EXISTS team_stats (
    season INTEGER NOT NULL,
    team TEXT NOT NULL,
    wins INTEGER,
    losses INTEGER,
    mov REAL,
    sos REAL,
    srs REAL,
    off_rtg REAL,
    def_rtg REAL,
    net_rtg REAL,
    pace REAL,
    ftr REAL,
    three_par REAL,
    ts_pct REAL,
    efg_pct REAL,
    tov_pct REAL,
    orb_pct REAL,
    ft_fga REAL,
    opp_efg_pct REAL,
    opp_tov_pct REAL,
    drb_pct REAL,
    opp_ft_fga REAL,
    power_score REAL,
    off_score REAL,
    def_score REAL,
    updated_at TEXT,
    PRIMARY KEY (season, team)
);

CREATE TABLE IF NOT EXISTS player_stats (
    season INTEGER NOT NULL,
    player_id TEXT NOT NULL,
    name TEXT NOT NULL,
    team TEXT NOT NULL,
    pos TEXT,
    age INTEGER,
    games INTEGER,
    games_started INTEGER,
    mpg REAL,
    mp INTEGER,
    pts REAL,
    trb REAL,
    ast REAL,
    stl REAL,
    blk REAL,
    tov REAL,
    fg_pct REAL,
    fg3_pct REAL,
    ft_pct REAL,
    per REAL,
    ts_pct REAL,
    usg_pct REAL,
    orb_pct REAL,
    drb_pct REAL,
    trb_pct REAL,
    ast_pct REAL,
    stl_pct REAL,
    blk_pct REAL,
    tov_pct REAL,
    ows REAL,
    dws REAL,
    ws REAL,
    ws_per_48 REAL,
    obpm REAL,
    dbpm REAL,
    bpm REAL,
    vorp REAL,
    headshot TEXT,
    offense_score REAL,
    defense_score REAL,
    two_way_score REAL,
    best_player_score REAL,
    workload_score REAL,
    mvp_score REAL,
    dpoy_score REAL,
    smoy_score REAL,
    tier TEXT,
    qualified INTEGER NOT NULL DEFAULT 0,
    pos_rank INTEGER,
    overall_rank INTEGER,
    pct_json TEXT,
    strengths_json TEXT,
    weaknesses_json TEXT,
    updated_at TEXT,
    PRIMARY KEY (season, player_id)
);
CREATE INDEX IF NOT EXISTS idx_player_stats_team ON player_stats(season, team);

CREATE TABLE IF NOT EXISTS injuries (
    team TEXT NOT NULL,
    player_name TEXT NOT NULL,
    espn_player_id TEXT,
    position TEXT,
    status TEXT NOT NULL,
    comment TEXT,
    headshot TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (team, player_name)
);

CREATE TABLE IF NOT EXISTS projections (
    game_id TEXT PRIMARY KEY,
    season INTEGER NOT NULL,
    computed_at TEXT NOT NULL,
    home_rating REAL NOT NULL,
    away_rating REAL NOT NULL,
    hca_pts REAL NOT NULL,
    rest_adj_pts REAL NOT NULL,
    injury_adj_pts REAL NOT NULL,
    home_injury_pts REAL NOT NULL,
    away_injury_pts REAL NOT NULL,
    proj_margin REAL NOT NULL,
    proj_spread_home REAL NOT NULL,
    home_win_prob REAL NOT NULL,
    away_win_prob REAL NOT NULL,
    model_ml_home INTEGER NOT NULL,
    model_ml_away INTEGER NOT NULL,
    details_json TEXT
);

CREATE TABLE IF NOT EXISTS picks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    market TEXT NOT NULL,
    side TEXT NOT NULL,
    logged_at TEXT NOT NULL,
    book TEXT NOT NULL,
    line REAL,
    price REAL NOT NULL,
    model_spread REAL,
    model_prob REAL,
    edge REAL NOT NULL,
    close_line REAL,
    close_price REAL,
    clv REAL,
    result TEXT,
    UNIQUE(game_id, market, side)
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def fetch_remote_release(repo: str, token: str | None = None) -> bytes:
    """Download the published SQLite snapshot from a GitHub release (supports private repos via token)."""
    if not token:
        r = requests.get(
            f"https://github.com/{repo}/releases/download/{RELEASE_TAG}/{RELEASE_ASSET}",
            timeout=120,
        )
        r.raise_for_status()
        return r.content
    auth = {"Authorization": f"Bearer {token}"}
    rel = requests.get(
        f"https://api.github.com/repos/{repo}/releases/tags/{RELEASE_TAG}",
        headers=auth,
        timeout=30,
    )
    rel.raise_for_status()
    url = next(a["url"] for a in rel.json().get("assets", []) if a["name"] == RELEASE_ASSET)
    r = requests.get(url, headers={**auth, "Accept": "application/octet-stream"}, timeout=120)
    r.raise_for_status()
    return r.content


def _read_last_refresh(conn: sqlite3.Connection) -> datetime | None:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_refresh'").fetchone()
    except sqlite3.OperationalError as exc:
        if str(exc) == "no such table: meta":
            return None
        raise
    try:
        if row:
            stamp = datetime.fromisoformat(row[0])
            if stamp.tzinfo is not None:
                return stamp.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _open_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=0)


def get_last_refresh(path: Path | str | None = None) -> datetime | None:
    """Read a snapshot's UTC refresh timestamp without creating a database."""
    try:
        if path is None:
            with _snapshot_lock, closing(_open_readonly(config.DB_PATH)) as conn:
                return _read_last_refresh(conn)
        with closing(_open_readonly(Path(path))) as conn:
            return _read_last_refresh(conn)
    except sqlite3.Error:
        return None


def _new_snapshot_path() -> Path:
    folder = config.DATA_DIR / "remote"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"nba_edge.{time.time_ns()}.sqlite"


def _remove_snapshot(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        except OSError:
            log.warning("Could not remove snapshot file %s%s", path, suffix)


def _forget_snapshot(path: Path) -> None:
    if path.parent == config.DATA_DIR / "remote" and path != config.DB_PATH and path not in _snapshot_users:
        _remove_snapshot(path)


class _SnapshotConnection(sqlite3.Connection):
    snapshot_path: Path | None = None

    def close(self) -> None:
        super().close()
        with _snapshot_lock:
            path = self.snapshot_path
            if path is not None:
                self.snapshot_path = None
                _snapshot_users[path] -= 1
                if not _snapshot_users[path]:
                    del _snapshot_users[path]
                    _forget_snapshot(path)


def _validate_snapshot(path: Path) -> datetime | None:
    with closing(_open_readonly(path)) as conn:
        conn.execute("SELECT COUNT(*) FROM games").fetchone()
        return _read_last_refresh(conn)


def _publish_snapshot(dest: Path, stamp: datetime | None, *, based_on: Path | None = None) -> bool:
    global _remote_synced
    with _snapshot_lock:
        previous = config.DB_PATH
        if based_on is not None and based_on != previous:
            return False
        if _remote_synced:
            if stamp is None:
                return False
            if previous.exists():
                with closing(_open_readonly(previous)) as conn:
                    current = _read_last_refresh(conn)
                if current is not None and current >= stamp:
                    return False
        config.DB_PATH = dest
        os.environ["NBA_EDGE_DB"] = str(dest)
        _remote_synced = True
        _forget_snapshot(previous)
    return True


def sync_remote_db(download=None) -> bool:
    """Download the latest SQLite snapshot into a fresh file and atomically switch DB_PATH to it."""
    if not config.DB_REPO:
        return False
    dest = None
    published = False
    try:
        dest = _new_snapshot_path()
        raw = (download or fetch_remote_release)(config.DB_REPO, config.DB_TOKEN or None)
        if not raw.startswith(b"SQLite format 3\x00"):
            raise ValueError("Downloaded asset is not a valid SQLite database")
        dest.write_bytes(raw)
        published = _publish_snapshot(dest, _validate_snapshot(dest))
        return True
    except (OSError, requests.RequestException, sqlite3.Error, StopIteration, ValueError) as e:
        log.warning("database sync failed: %s", e)
        return False
    finally:
        if dest is not None and not published:
            _remove_snapshot(dest)


def _refresh_snapshot() -> None:
    dest = None
    published = False
    try:
        from . import ingest

        dest = _new_snapshot_path()
        with closing(_connect_active_snapshot()) as source, closing(sqlite3.connect(dest)) as staging:
            source_path = source.snapshot_path
            source.backup(staging)
        ingest.refresh(db_path=dest)
        stamp = _validate_snapshot(dest)
        if stamp is None:
            raise ValueError("Refreshed snapshot is missing a valid last_refresh")
        published = _publish_snapshot(dest, stamp, based_on=source_path)
        if published:
            log.info("Published locally refreshed database snapshot at %s", stamp.isoformat())
    except Exception:
        log.exception("Background database refresh failed")
    finally:
        if dest is not None and not published:
            _remove_snapshot(dest)
        _refresh_lock.release()


def maybe_refresh_in_background(max_age_seconds: int = REFRESH_MAX_AGE_SECONDS) -> bool:
    """Start a single background refresh for a stale, previously synced hosted database."""
    if not config.DB_REPO or not _remote_synced or not _refresh_lock.acquire(blocking=False):
        return False
    started = False
    try:
        stamp = get_last_refresh()
        if stamp is not None and (datetime.now(timezone.utc) - stamp).total_seconds() <= max_age_seconds:
            return False
        log.info("Database snapshot from %s is stale; refreshing in background", stamp)
        threading.Thread(target=_refresh_snapshot, daemon=True).start()
        started = True
        return True
    except (OSError, RuntimeError):
        log.exception("Could not start background database refresh")
        return False
    finally:
        if not started:
            _refresh_lock.release()


def refresh_in_progress() -> bool:
    return _refresh_lock.locked()


def wait_for_refresh(timeout: float | None = None) -> bool:
    """Block until an in-flight background refresh finishes; False if it is still running after the timeout."""
    if not _refresh_lock.acquire(timeout=REFRESH_WAIT_SECONDS if timeout is None else timeout):
        return False
    _refresh_lock.release()
    return True


def start_remote_sync() -> None:
    """Sync immediately on startup and refresh periodically in a daemon thread."""
    ok = sync_remote_db()
    maybe_refresh_in_background()

    def _loop(synced: bool = ok) -> None:
        while True:
            time.sleep(SYNC_SECONDS if synced or is_remote_synced() else 60)
            synced = sync_remote_db() or synced
            maybe_refresh_in_background()

    threading.Thread(target=_loop, daemon=True).start()


def bootstrap_from_release(path: Path | str | None = None) -> bool:
    """Download the published SQLite snapshot when starting a hosted instance with no local DB."""
    url = config.DATA_RELEASE_URL
    if not url:
        return False
    db_path = Path(path) if path is not None else config.DB_PATH
    if db_path.exists() and db_path.stat().st_size > 0:
        return False
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".sqlite.tmp")
    try:
        r = requests.get(url, timeout=60, stream=True)
        r.raise_for_status()
        with tmp_path.open("wb") as fh:
            first = True
            for chunk in r.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                if first:
                    if not chunk.startswith(b"SQLite format 3\x00"):
                        raise ValueError("Downloaded asset is not a valid SQLite database")
                    first = False
                fh.write(chunk)
        os.replace(tmp_path, db_path)
        return True
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return False


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    if path is None and config.DB_REPO:
        return _connect_active_snapshot()
    return _configure_connection(_open_connection(Path(path) if path is not None else config.DB_PATH))


def _connect_active_snapshot() -> _SnapshotConnection:
    with _snapshot_lock:
        path = config.DB_PATH
        conn = _open_connection(path, factory=_SnapshotConnection)
        conn.snapshot_path = path
        _snapshot_users[path] = _snapshot_users.get(path, 0) + 1
    _configure_connection(conn)
    return conn


def _open_connection(db_path: Path, *, factory=sqlite3.Connection) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(db_path), timeout=30, factory=factory)


def _configure_connection(conn: sqlite3.Connection) -> sqlite3.Connection:
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=OFF")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # Seed canonical 30 NBA teams
    for abbr, (bref, name, conf, div) in config.NBA_TEAMS.items():
        conn.execute(
            """INSERT OR IGNORE INTO teams(abbr, bref_abbr, name, conference, division)
               VALUES (?, ?, ?, ?, ?)""",
            (abbr, bref, name, conf, div),
        )
    conn.commit()
