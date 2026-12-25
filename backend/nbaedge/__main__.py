"""CLI entrypoint for nbaedge."""
from __future__ import annotations

import argparse
import json
import logging
import uvicorn

from . import db, ingest, model


def main() -> None:
    p = argparse.ArgumentParser(prog="nbaedge", description="NBA Edge ML & Spreads betting model")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("refresh", help="Refresh schedule, Basketball-Reference stats, injuries, FanDuel odds & projections")
    r.add_argument("--season", type=int, default=None)
    r.add_argument("--no-closing", action="store_true", help="Skip fetching historical ESPN closing odds")

    b = sub.add_parser("backtest", help="Run walk-forward ML & ATS backtest")
    b.add_argument("--season", type=int, default=None)

    s = sub.add_parser("serve", help="Start FastAPI server")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8000)

    args = p.parse_args()
    if args.cmd == "refresh":
        res = ingest.refresh(args.season, fetch_closing=not args.no_closing)
        print(json.dumps(res, indent=2))
    elif args.cmd == "backtest":
        conn = db.connect()
        db.init_db(conn)
        season = args.season or ingest.current_nba_season()
        res = model.run_walk_forward_backtest(conn, season)
        conn.close()
        print(json.dumps(res, indent=2))
    elif args.cmd == "serve":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
        uvicorn.run("nbaedge.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
