"""Configuration and NBA team metadata."""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("NBA_EDGE_DATA_DIR", str(ROOT_DIR / "data")))
DB_PATH = Path(os.environ.get("NBA_EDGE_DB", str(DATA_DIR / "nba_edge.sqlite")))
DATA_RELEASE_URL = os.environ.get("NBA_EDGE_DATA_URL", "")
DB_REPO = os.environ.get("NBA_EDGE_DB_REPO", "")
DB_TOKEN = os.environ.get("NBA_EDGE_DB_TOKEN", "")

FANDUEL_URL = "https://sbapi.ks.sportsbook.fanduel.com/api/content-managed-page"
FANDUEL_APP_KEY = "FhMFpcPWXMeyZxOx"
FANDUEL_ENABLED = os.environ.get("NBA_EDGE_FANDUEL", "1") != "0"

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ESPN_CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba"
BREF_BASE = "https://www.basketball-reference.com/leagues"

REFRESH_TOKEN = os.environ.get("NBA_EDGE_REFRESH_TOKEN", "")
ALLOW_UNAUTH_REFRESH = os.environ.get("NBA_EDGE_ALLOW_UNAUTH_REFRESH", "0") == "1"
ODDS_WORKERS = int(os.environ.get("NBA_EDGE_ODDS_WORKERS", "12"))

# Model constants (calibrated for NBA regular season)
HCA_POINTS = 2.6          # NBA home court advantage in points
MARGIN_SD = 11.8          # NBA game margin standard deviation (for win prob & cover prob)
B2B_PENALTY = 1.6         # Back-to-back penalty (0 rest days) in points
THREE_IN_FOUR_PENALTY = 0.7
REST_ADV_PER_DAY = 0.35   # Small bonus per extra rest day (capped)
RIDGE_ALPHA = 12.0        # Ridge shrinkage for opponent-adjusted efficiency
DECAY_HALF_LIFE_DAYS = 45.0

# Play thresholds (matching Brett's preferences: ML priced -200 to +199, 3% ML edge, 2.0 pt spread edge)
SPREAD_EDGE_MIN = 2.0
ML_EDGE_MIN_PCT = 3.0
ML_MIN_PRICE = -200
ML_MAX_PRICE = 199

# Canonical 30 NBA teams: abbr -> (bref_abbr, full_name, conference, division)
NBA_TEAMS: dict[str, tuple[str, str, str, str]] = {
    "ATL": ("ATL", "Atlanta Hawks", "East", "Southeast"),
    "BOS": ("BOS", "Boston Celtics", "East", "Atlantic"),
    "BKN": ("BRK", "Brooklyn Nets", "East", "Atlantic"),
    "CHA": ("CHO", "Charlotte Hornets", "East", "Southeast"),
    "CHI": ("CHI", "Chicago Bulls", "East", "Central"),
    "CLE": ("CLE", "Cleveland Cavaliers", "East", "Central"),
    "DAL": ("DAL", "Dallas Mavericks", "West", "Southwest"),
    "DEN": ("DEN", "Denver Nuggets", "West", "Northwest"),
    "DET": ("DET", "Detroit Pistons", "East", "Central"),
    "GS":  ("GSW", "Golden State Warriors", "West", "Pacific"),
    "HOU": ("HOU", "Houston Rockets", "West", "Southwest"),
    "IND": ("IND", "Indiana Pacers", "East", "Central"),
    "LAC": ("LAC", "LA Clippers", "West", "Pacific"),
    "LAL": ("LAL", "Los Angeles Lakers", "West", "Pacific"),
    "MEM": ("MEM", "Memphis Grizzlies", "West", "Southwest"),
    "MIA": ("MIA", "Miami Heat", "East", "Southeast"),
    "MIL": ("MIL", "Milwaukee Bucks", "East", "Central"),
    "MIN": ("MIN", "Minnesota Timberwolves", "West", "Northwest"),
    "NO":  ("NOP", "New Orleans Pelicans", "West", "Southwest"),
    "NY":  ("NYK", "New York Knicks", "East", "Atlantic"),
    "OKC": ("OKC", "Oklahoma City Thunder", "West", "Northwest"),
    "ORL": ("ORL", "Orlando Magic", "East", "Southeast"),
    "PHI": ("PHI", "Philadelphia 76ers", "East", "Atlantic"),
    "PHX": ("PHO", "Phoenix Suns", "West", "Pacific"),
    "POR": ("POR", "Portland Trail Blazers", "West", "Northwest"),
    "SAC": ("SAC", "Sacramento Kings", "West", "Pacific"),
    "SA":  ("SAS", "San Antonio Spurs", "West", "Southwest"),
    "TOR": ("TOR", "Toronto Raptors", "East", "Atlantic"),
    "UTAH": ("UTA", "Utah Jazz", "West", "Northwest"),
    "WSH": ("WAS", "Washington Wizards", "East", "Southeast"),
}

BREF_TO_CANON: dict[str, str] = {v[0]: k for k, v in NBA_TEAMS.items()}
BREF_TO_CANON.update({
    "GSW": "GS", "NOP": "NO", "NYK": "NY", "PHO": "PHX", "SAS": "SA",
    "UTA": "UTAH", "WAS": "WSH", "BRK": "BKN", "CHO": "CHA",
})

NAME_TO_CANON: dict[str, str] = {}
for _abbr, (_bref, _name, _conf, _div) in NBA_TEAMS.items():
    NAME_TO_CANON[_name.lower()] = _abbr
    NAME_TO_CANON[_abbr.lower()] = _abbr
    NAME_TO_CANON[_bref.lower()] = _abbr
NAME_TO_CANON["los angeles clippers"] = "LAC"
NAME_TO_CANON["la clippers"] = "LAC"
NAME_TO_CANON["la lakers"] = "LAL"


def normalize_team(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip().rstrip("*")
    if s.upper() in NBA_TEAMS:
        return s.upper()
    if s.upper() in BREF_TO_CANON:
        return BREF_TO_CANON[s.upper()]
    low = s.lower()
    if low in NAME_TO_CANON:
        return NAME_TO_CANON[low]
    for name_key, abbr in NAME_TO_CANON.items():
        if len(name_key) > 4 and (name_key in low or low in name_key):
            return abbr
    return None
