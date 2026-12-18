import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtMl, fmtNum, fmtPct, fmtSpread, scoreColor } from "../fmt";
import { LoggedPickBadges, type LoggedPick } from "../LoggedPickBadges";
import { Badge, Card, StatTile } from "../ui";

interface InjuryItem {
  player_id?: string | null;
  player_name: string;
  position: string;
  status: string;
  comment: string;
  best_player_score: number | null;
  bpm: number | null;
  mpg: number | null;
  impact_pts: number;
  moves_line: boolean;
}

interface GameDetail {
  game_id: string;
  game_date: string;
  status: string;
  logged_picks: LoggedPick[] | null;
  home: { abbr: string; name: string; logo?: string; record: string; b2b: boolean; rest_days?: number };
  away: { abbr: string; name: string; logo?: string; record: string; b2b: boolean; rest_days?: number };
  projection: {
    proj_margin: number;
    proj_spread_home: number;
    home_win_prob: number;
    away_win_prob: number;
    model_ml_home: number;
    model_ml_away: number;
    home_rating: number;
    away_rating: number;
    hca_pts: number;
    rest_adj_pts: number;
    injury_adj_pts: number;
  } | null;
  odds: {
    spread_home: number | null;
    ml_home: number | null;
    ml_away: number | null;
    total: number | null;
  } | null;
  edges: {
    spread_edge_home: number | null;
    home_ml_edge_pct: number | null;
    away_ml_edge_pct: number | null;
    target_ml_home: number | null;
    target_ml_away: number | null;
    spread_play: { team: string; line: number; edge: number } | null;
    ml_play: { team: string; price: number; model_ml: number; edge_pct: number } | null;
  };
  home_stats: Record<string, number | null> | null;
  away_stats: Record<string, number | null> | null;
  home_injuries: InjuryItem[];
  away_injuries: InjuryItem[];
}

export default function Game() {
  const { gameId } = useParams();
  const [data, setData] = useState<GameDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!gameId) return;
    fetchJson<GameDetail>(`/api/games/${gameId}`)
      .then(setData)
      .catch((e) => setError(String(e)));
  }, [gameId]);

  if (error) return <div className="text-sm text-rose-400">{error}</div>;
  if (!data) return <div className="text-sm text-slate-400">Loading matchup...</div>;

  const p = data.projection;
  const o = data.odds;
  const loggedPicks = data.logged_picks;
  const mlSummary = (() => {
    if (loggedPicks !== null || !p || !o || o.ml_home == null || o.ml_away == null) return null;
    const hEdge = data.edges.home_ml_edge_pct ?? 0;
    const aEdge = data.edges.away_ml_edge_pct ?? 0;
    const isHome = hEdge >= aEdge;
    const team = isHome ? data.home.abbr : data.away.abbr;
    const modMl = isHome ? p.model_ml_home : p.model_ml_away;
    const fdMl = isHome ? o.ml_home : o.ml_away;
    const edge = isHome ? hEdge : aEdge;
    const target = isHome ? data.edges.target_ml_home : data.edges.target_ml_away;
    return `Model prices ${team} at ${fmtMl(modMl)} vs FanDuel ${fmtMl(fdMl)} (${fmtPct(edge)} edge; 3% target ML: ${fmtMl(target)}).`;
  })();

  const statRows: Array<[string, string, number]> = [
    ["Power Score", "power_score", 1],
    ["Off Rtg", "off_rtg", 1],
    ["Def Rtg", "def_rtg", 1],
    ["Net Rtg", "net_rtg", 1],
    ["SRS", "srs", 2],
    ["Pace", "pace", 1],
    ["eFG%", "efg_pct", 3],
    ["TOV%", "tov_pct", 1],
    ["ORB%", "orb_pct", 1],
    ["FT/FGA", "ft_fga", 3],
    ["Opp eFG%", "opp_efg_pct", 3],
  ];

  const allInjuries = [
    ...data.away_injuries.map((x) => ({ ...x, team: data.away.abbr })),
    ...data.home_injuries.map((x) => ({ ...x, team: data.home.abbr })),
  ];

  return (
    <div className="space-y-5">
      <Link to="/" className="text-xs text-slate-400 hover:text-white">
        ← Back to Slate
      </Link>

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link to={`/teams/${data.away.abbr}`} className="flex items-center gap-2 hover:text-emerald-300">
            {data.away.logo && <img src={data.away.logo} alt={data.away.abbr} className="h-9 w-9" />}
            <span className="text-xl font-bold text-white hover:text-emerald-300">{data.away.name}</span>
          </Link>
          <span className="text-slate-500">@</span>
          <Link to={`/teams/${data.home.abbr}`} className="flex items-center gap-2 hover:text-emerald-300">
            {data.home.logo && <img src={data.home.logo} alt={data.home.abbr} className="h-9 w-9" />}
            <span className="text-xl font-bold text-white hover:text-emerald-300">{data.home.name}</span>
          </Link>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {loggedPicks !== null && <LoggedPickBadges picks={loggedPicks} />}
          {loggedPicks === null && data.edges.spread_play && (
            <Badge tone="emerald">
              Spread Play: {data.edges.spread_play.team} {fmtSpread(data.edges.spread_play.line)} ({data.edges.spread_play.edge.toFixed(1)} pts)
            </Badge>
          )}
          {loggedPicks === null && data.edges.ml_play && (
            <Badge tone="blue">
              ML Play: {data.edges.ml_play.team} {fmtMl(data.edges.ml_play.price)} ({fmtPct(data.edges.ml_play.edge_pct)})
            </Badge>
          )}
        </div>
      </div>

      {mlSummary && (
        <div className="rounded-lg border border-slate-800 bg-slate-900 px-4 py-2.5 text-sm text-slate-200">
          {mlSummary}
        </div>
      )}

      {p && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <StatTile label={`Model Spread (${data.home.abbr})`} value={fmtSpread(p.proj_spread_home)} sub={`${loggedPicks === null ? "FD" : "Latest market"}: ${fmtSpread(o?.spread_home)}`} />
          <StatTile label="Team Rating Diff" value={fmtSpread(p.home_rating - p.away_rating)} sub={`${data.home.abbr} vs ${data.away.abbr}`} />
          <StatTile label="Home Court" value={fmtSpread(p.hca_pts)} />
          <StatTile label="Rest / B2B Adj" value={fmtSpread(p.rest_adj_pts)} sub={`${data.away.abbr} ${data.away.rest_days ?? "-"}d · ${data.home.abbr} ${data.home.rest_days ?? "-"}d`} />
          <StatTile label="Out Injury Adj" value={fmtSpread(p.injury_adj_pts)} sub="Out players only" />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Four Factors & Efficiency">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs text-slate-400">
                <th className="py-1.5 text-left">Metric</th>
                <th className="py-1.5 text-right">
                  <Link to={`/teams/${data.away.abbr}`} className="hover:text-emerald-300">{data.away.abbr}</Link>
                </th>
                <th className="py-1.5 text-right">
                  <Link to={`/teams/${data.home.abbr}`} className="hover:text-emerald-300">{data.home.abbr}</Link>
                </th>
              </tr>
            </thead>
            <tbody>
              {statRows.map(([label, key, digits]) => (
                <tr key={key} className="border-b border-slate-900">
                  <td className="py-1.5 text-slate-300">{label}</td>
                  <td className="py-1.5 text-right font-mono">{fmtNum(data.away_stats?.[key] as number | null, digits)}</td>
                  <td className="py-1.5 text-right font-mono">{fmtNum(data.home_stats?.[key] as number | null, digits)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card title="Injuries">
          {allInjuries.length === 0 ? (
            <p className="text-sm text-slate-400">No listed ESPN injuries.</p>
          ) : (
            <div className="space-y-2">
              {allInjuries.map((inj, idx) => (
                <div
                  key={`${inj.team}-${inj.player_name}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/60 px-3 py-2 text-xs"
                >
                  <div>
                    <div className="flex items-center gap-1.5 font-medium text-white">
                      <Link to={`/teams/${inj.team}`} className="text-slate-400 hover:text-emerald-300">
                        {inj.team}
                      </Link>
                      {inj.player_id ? (
                        <Link
                          to={`/players/${encodeURIComponent(inj.player_id)}`}
                          className="hover:text-emerald-300"
                        >
                          {inj.player_name}
                        </Link>
                      ) : (
                        <span>{inj.player_name}</span>
                      )}
                      <Badge tone={inj.status.toLowerCase() === "out" ? "rose" : "amber"}>
                        {inj.status}
                      </Badge>
                    </div>
                    <div className="mt-0.5 text-slate-400">
                      {inj.mpg != null ? `${inj.mpg.toFixed(1)} MPG` : ""}
                      {inj.bpm != null ? ` · BPM ${inj.bpm.toFixed(1)}` : ""}
                      {inj.comment ? ` · ${inj.comment}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {inj.best_player_score != null && (
                      <span className={`rounded px-1.5 py-0.5 font-mono ${scoreColor(inj.best_player_score)}`}>
                        {inj.best_player_score.toFixed(1)}
                      </span>
                    )}
                    <span className={`font-mono font-semibold ${inj.moves_line ? "text-rose-400" : "text-slate-500"}`}>
                      {inj.moves_line ? `-${inj.impact_pts.toFixed(1)} pts` : "0.0"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
