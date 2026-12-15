# NBA Edge

NBA moneyline and spread betting analysis app (sibling of `nfl-edge` and `cbb-edge`), combining opponent-adjusted team efficiency, Basketball-Reference Four Factors, and @zlm253's 0–100 player rating framework (Offense, Defense, Two-Way, Best Player, Workload) for Out-only injury adjustments.

**For informational and entertainment purposes only. Nothing here is betting advice.**

## Data Sources (all free, no API keys)

| Source | Used for |
| --- | --- |
| [Proof Sports NBA](https://proofsports.github.io/nba/players/) | Live 0–100 player ratings (Offense, Defense, Two-Way, Rating, Tier) & 30-team Power/Off/Def scores |
| ESPN NBA public JSON (`site.api.espn.com`, `sports.core.api.espn.com`) | Teams, full season schedule, live/final scores, historical closing lines, live injury report |
| Basketball-Reference (`basketball-reference.com/leagues/NBA_<YEAR>*.html`) | 30-team Four Factors + Pace/MOV/SOS and player stat fallback |
| FanDuel public page feed (`sbapi.ks.sportsbook.fanduel.com`, `nba`) | Live FanDuel spreads & moneylines |

## Setup & Run

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m nbaedge refresh
.venv/bin/python -m nbaedge backtest

cd ../frontend
npm install
npm run build

cd ../backend
.venv/bin/python -m nbaedge serve --host 0.0.0.0 --port 8000
```

## Model Overview

- **Current-season-only ratings:** Recency-weighted Ridge Regression on current-season completed games (45-day half-life), blended 65/35 with Basketball-Reference SRS & Net Rating for live projections. Walk-forward backtests use strictly pre-game results.
- **Situational adjustments:** Home court (+2.6 pts, 0 at neutral), back-to-back (-1.6 pts), 3-in-4 (-0.7 pts), and rest differential.
- **Player-rated Out-only injuries:** Only players ESPN lists as `Out` move the line, weighted by their BPM, MPG, and 0–100 Best Player score (capped at 4.5 pts/player, 7.5 pts/team).
- **Play thresholds:** Spread edge >= 2.0 pts; ML edge >= 3.0% on FanDuel prices between -200 and +199.
