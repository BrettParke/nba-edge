"""FastAPI application for NBA Edge."""
from __future__ import annotations

import asyncio
import hmac
import time
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import analytics, config, db, ingest

app = FastAPI(title="NBA Edge", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    if config.DB_REPO:
        db.start_remote_sync()
    else:
        db.bootstrap_from_release()
    conn = db.connect()
    db.init_db(conn)
    conn.close()


@app.get("/api/health")
def health() -> dict:
    if config.DB_REPO and not db.is_remote_synced():
        raise HTTPException(
            status_code=503,
            detail="Database snapshot is not ready yet",
        )
    return {"ok": True}


@app.get("/api/slate")
async def api_slate(date: str | None = Query(default=None), season: int | None = Query(default=None)) -> dict:
    # Render's free plan sleeps when idle, so a wake-up often finds a stale snapshot: wait for the refresh
    # on the event loop, without holding a worker thread
    db.maybe_refresh_in_background()
    deadline = time.monotonic() + db.REFRESH_WAIT_SECONDS
    while db.refresh_in_progress() and time.monotonic() < deadline:
        await asyncio.sleep(0.5)
    # Read the flag before opening the snapshot so a refresh publishing mid-read still triggers a reload
    refreshing = db.refresh_in_progress()
    res = await run_in_threadpool(_read_slate, date, season)
    res["refreshing"] = refreshing
    return res


def _read_slate(date: str | None, season: int | None) -> dict:
    conn = db.connect()
    try:
        return analytics.get_slate(conn, target_date=date, season=season)
    finally:
        conn.close()


@app.get("/api/games/{game_id}")
def api_game(game_id: str) -> dict:
    conn = db.connect()
    try:
        res = analytics.get_game_detail(conn, game_id)
        if not res:
            raise HTTPException(status_code=404, detail="Game not found")
        return res
    finally:
        conn.close()


@app.get("/api/players")
def api_players(
    season: int | None = Query(default=None),
    team: str | None = Query(default=None),
    pos: str | None = Query(default=None),
    qualified: bool = Query(default=False),
    q: str | None = Query(default=None),
    sort: str = Query(default="best_player_score"),
) -> dict:
    conn = db.connect()
    try:
        return analytics.get_players(
            conn, season=season, team=team, pos=pos,
            qualified_only=qualified, q=q, sort_by=sort,
        )
    finally:
        conn.close()


@app.get("/api/players/worst")
def api_worst_players(
    season: int | None = Query(default=None),
    min_mpg: float = Query(default=20.0, ge=0.0, le=48.0),
    min_games: int = Query(default=10, ge=0, le=82),
    limit: int = Query(default=15, ge=1, le=50),
) -> dict:
    conn = db.connect()
    try:
        return analytics.get_worst_players(
            conn, season=season, min_mpg=min_mpg, min_games=min_games, limit=limit
        )
    finally:
        conn.close()


@app.get("/api/players/{player_id}")
def api_player_profile(player_id: str, season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        res = analytics.get_player_profile(conn, player_id, season=season)
        if not res:
            raise HTTPException(status_code=404, detail="Player not found")
        return res
    finally:
        conn.close()


@app.get("/api/teams")
def api_teams(season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        return analytics.get_teams_and_awards(conn, season=season)
    finally:
        conn.close()


@app.get("/api/teams/{team_abbr}")
def api_team_profile(team_abbr: str, season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        res = analytics.get_team_profile(conn, team_abbr, season=season)
        if not res:
            raise HTTPException(status_code=404, detail="Team not found")
        return res
    finally:
        conn.close()


@app.get("/api/outlook")
def api_outlook(season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        return analytics.get_team_outlook(conn, season=season)
    finally:
        conn.close()


@app.get("/api/rosters/{team}")
def api_roster(team: str, season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        res = analytics.get_team_roster(conn, team, season=season)
        if not res:
            raise HTTPException(status_code=404, detail="Team not found")
        return res
    finally:
        conn.close()


@app.get("/api/model")
def api_model(season: int | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        return analytics.get_model_summary(conn, season=season)
    finally:
        conn.close()


@app.post("/api/refresh")
def api_refresh(x_refresh_token: str | None = Header(default=None)) -> dict:
    if config.DB_REPO:
        raise HTTPException(
            status_code=403,
            detail="Hosted read-only mode; data refreshes automatically",
        )
    if not config.REFRESH_TOKEN:
        if not config.ALLOW_UNAUTH_REFRESH:
            raise HTTPException(
                status_code=403,
                detail="Refresh disabled; set NBA_EDGE_REFRESH_TOKEN or NBA_EDGE_ALLOW_UNAUTH_REFRESH=1",
            )
    elif not hmac.compare_digest(x_refresh_token or "", config.REFRESH_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    return ingest.refresh(fetch_closing=False)


# Serve built React frontend if present
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    assets = DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    DIST_ROOT = DIST.resolve()

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path:
            target = (DIST_ROOT / full_path).resolve()
            if target.is_relative_to(DIST_ROOT) and target.is_file():
                return FileResponse(str(target))
        return FileResponse(str(DIST_ROOT / "index.html"))
