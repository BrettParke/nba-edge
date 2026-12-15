"""SQLite schema and connection helpers."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
import requests

from . import config

log = logging.getLogger("nbaedge")
RELEASE_TAG, RELEASE_ASSET = "data", "nba_edge.sqlite"
SYNC_SECONDS = 30 * 60
_remote_synced = False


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


def sync_remote_db(download=None) -> bool:
    """Download the latest SQLite snapshot into a fresh file and atomically switch DB_PATH to it."""
    if not config.DB_REPO:
        return False
    folder = config.DATA_DIR / "remote"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"nba_edge.{time.time_ns()}.sqlite"
    try:
        raw = (download or fetch_remote_release)(config.DB_REPO, config.DB_TOKEN or None)
        if not raw.startswith(b"SQLite format 3\x00"):
            raise ValueError("Downloaded asset is not a valid SQLite database")
        dest.write_bytes(raw)
        con = sqlite3.connect(dest)
        try:
            con.execute("SELECT COUNT(*) FROM games").fetchone()
        finally:
            con.close()
    except (requests.RequestException, sqlite3.Error, StopIteration, ValueError) as e:
        log.warning("database sync failed: %s", e)
        dest.unlink(missing_ok=True)
        return False
    global _remote_synced
    config.DB_PATH = dest
    os.environ["NBA_EDGE_DB"] = str(dest)
    _remote_synced = True
    for old in folder.iterdir():
        if not old.name.startswith(dest.name):
            old.unlink(missing_ok=True)
    return True


def start_remote_sync() -> None:
    """Sync immediately on startup and refresh periodically in a daemon thread."""
    ok = sync_remote_db()

    def _loop(synced: bool = ok) -> None:
        while True:
            time.sleep(SYNC_SECONDS if synced else 60)
            synced = sync_remote_db() or synced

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
    db_path = Path(path) if path is not None else config.DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=OFF")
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
