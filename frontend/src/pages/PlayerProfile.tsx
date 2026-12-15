import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtMl, fmtNum, fmtSpread, scoreColor } from "../fmt";
import { Badge, Card, StatTile } from "../ui";

interface PlayerDetail {
  player_id: string;
  name: string;
  team: string;
  pos: string;
  age: number | null;
  games: number | null;
  games_started: number | null;
  mpg: number | null;
  pts: number | null;
  trb: number | null;
  ast: number | null;
  stl: number | null;
  blk: number | null;
  ts_pct: number | null;
  per: number | null;
  bpm: number | null;
  obpm: number | null;
  dbpm: number | null;
  vorp: number | null;
  offense_score: number | null;
  defense_score: number | null;
  two_way_score: number | null;
  best_player_score: number | null;
  workload_score: number | null;
  tier: string | null;
  qualified: number;
  pos_rank: number | null;
  overall_rank: number | null;
  percentiles: Record<string, number>;
  strengths: string[];
  weaknesses: string[];
}

interface TeamMini {
  abbr: string;
  name: string;
  conference?: string;
  division?: string;
  logo?: string;
  wins?: number | null;
  losses?: number | null;
  power_score?: number | null;
  net_rtg?: number | null;
  srs?: number | null;
}

interface InjuryDetail {
  player_name: string;
  status: string;
  comment: string;
  impact_pts: number;
  moves_line: boolean;
}

interface TeammateRow {
  player_id: string;
  name: string;
  pos: string;
  mpg: number | null;
  pts: number | null;
  trb: number | null;
  ast: number | null;
  best_player_score: number | null;
  tier: string | null;
}

interface UpcomingGame {
  game_id: string;
  game_date: string;
  status: string;
  is_home: boolean;
  opponent: string;
  opponent_name: string;
  opponent_logo?: string;
  proj_spread_team: number | null;
  fd_spread_team: number | null;
  model_ml_team: number | null;
  fd_ml_team: number | null;
}

interface PlayerProfileResponse {
  season: number;
  player: PlayerDetail;
  team: TeamMini;
  injury: InjuryDetail | null;
  teammates: TeammateRow[];
  upcoming_games: UpcomingGame[];
  award_ranks: { mvp: number | null; dpoy: number | null; smoy: number | null };
}

function pctBarTone(pct: number): string {
  if (pct >= 80) return "bg-emerald-500";
  if (pct >= 60) return "bg-sky-500";
  if (pct >= 40) return "bg-slate-400";
  if (pct >= 20) return "bg-amber-500";
  return "bg-rose-500";
}

export default function PlayerProfile() {
  const { playerId } = useParams();
  const [data, setData] = useState<PlayerProfileResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!playerId) return;
    setError(null);
    setData(null);
    fetchJson<PlayerProfileResponse>(`/api/players/${encodeURIComponent(playerId)}`)
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, [playerId]);

  if (error) {
    return (
      <div className="space-y-3">
        <Link to="/players" className="text-xs text-slate-400 hover:text-white">
          ← Back to Players
        </Link>
        <div className="text-sm text-rose-400">Player not found ({error}).</div>
      </div>
    );
  }
  if (!data) return <div className="text-sm text-slate-400">Loading player profile...</div>;

  const { player: p, team: t, injury, teammates, upcoming_games: upcoming, award_ranks: awards } = data;
  const pctEntries = Object.entries(p.percentiles || {});

  const statRows: Array<[string, string]> = [
    ["Games", p.games != null ? String(p.games) : "—"],
    ["Starts", p.games_started != null ? String(p.games_started) : "—"],
    ["Minutes / G", fmtNum(p.mpg)],
    ["Points / G", fmtNum(p.pts)],
    ["Rebounds / G", fmtNum(p.trb)],
    ["Assists / G", fmtNum(p.ast)],
    ["Steals / G", fmtNum(p.stl)],
    ["Blocks / G", fmtNum(p.blk)],
    ["True Shooting", p.ts_pct != null ? `${(p.ts_pct * 100).toFixed(1)}%` : "—"],
    ["PER", fmtNum(p.per)],
    ["BPM", fmtNum(p.bpm)],
    ["VORP", fmtNum(p.vorp)],
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/players" className="text-xs text-slate-400 hover:text-white">
          ← Back to Players
        </Link>
        <Link
          to={`/players?a=${encodeURIComponent(p.player_id)}`}
          className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
        >
          Compare Head-to-Head
        </Link>
      </div>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            {t.logo && (
              <Link to={`/teams/${t.abbr}`}>
                <img src={t.logo} alt={t.abbr} className="h-12 w-12 object-contain" />
              </Link>
            )}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold text-white">{p.name}</h1>
                {p.tier && <Badge tone="emerald">{p.tier}</Badge>}
                {injury && (
                  <Badge tone={injury.status.toLowerCase().includes("out") ? "rose" : "amber"}>
                    {injury.status}
                  </Badge>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                <Link to={`/teams/${t.abbr}`} className="font-medium text-emerald-400 hover:text-emerald-300">
                  {t.name} ({t.abbr})
                </Link>
                {t.wins != null && t.losses != null && <span>· {t.wins}-{t.losses}</span>}
                {p.pos && <span>· {p.pos}</span>}
                {p.age != null && <span>· Age {p.age}</span>}
                {p.overall_rank != null && <span>· NBA #{p.overall_rank}</span>}
                {p.pos_rank != null && p.pos && <span>· {p.pos} #{p.pos_rank}</span>}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {awards.mvp && <Badge tone="emerald">MVP #{awards.mvp}</Badge>}
            {awards.dpoy && <Badge tone="blue">DPOY #{awards.dpoy}</Badge>}
            {awards.smoy && <Badge tone="amber">6MOY #{awards.smoy}</Badge>}
            {p.qualified === 1 ? <Badge tone="slate">Qualified</Badge> : <Badge tone="slate">Unqualified</Badge>}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <StatTile label="Overall Rating" value={fmtNum(p.best_player_score)} sub={p.overall_rank ? `NBA #${p.overall_rank}` : undefined} />
          <StatTile label="Offense" value={fmtNum(p.offense_score)} />
          <StatTile label="Defense" value={fmtNum(p.defense_score)} />
          <StatTile label="Two-Way" value={fmtNum(p.two_way_score)} />
          <StatTile label="Workload" value={fmtNum(p.workload_score)} sub={p.mpg != null ? `${fmtNum(p.mpg)} MPG` : undefined} />
        </div>
      </Card>

      {injury && (
        <Card
          title="Injury Report & Line Impact"
          right={
            <Badge tone={injury.moves_line ? "rose" : "amber"}>
              {injury.moves_line ? `Moves Line: -${injury.impact_pts.toFixed(1)} pts` : "0.0 pts model impact"}
            </Badge>
          }
        >
          <p className="text-sm text-slate-300">
            <span className="font-semibold text-white">{injury.status}</span>
            {injury.comment ? ` — ${injury.comment}` : ""}
          </p>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Season Stats">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {statRows.map(([label, val]) => (
              <div key={label} className="rounded-lg bg-slate-950/60 px-3 py-2">
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className="mt-0.5 font-mono text-sm font-semibold text-white">{val}</div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Percentile Profile">
          {pctEntries.length === 0 ? (
            <p className="text-sm text-slate-400">No percentile breakdown available.</p>
          ) : (
            <div className="space-y-2 text-xs">
              {pctEntries.map(([cat, val]) => {
                const clamped = Math.max(0, Math.min(100, val));
                return (
                  <div key={cat} className="grid grid-cols-12 items-center gap-2">
                    <span className="col-span-5 truncate text-slate-300">{cat}</span>
                    <div className="col-span-5 h-2 overflow-hidden rounded bg-slate-800">
                      <div className={`h-full ${pctBarTone(clamped)}`} style={{ width: `${clamped}%` }} />
                    </div>
                    <span className="col-span-2 text-right font-mono text-slate-200">{val}th</span>
                  </div>
                );
              })}
            </div>
          )}

          {(p.strengths.length > 0 || p.weaknesses.length > 0) && (
            <div className="mt-4 space-y-2 border-t border-slate-800 pt-3 text-xs">
              {p.strengths.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-slate-400">Strengths:</span>
                  {p.strengths.map((s) => (
                    <Badge key={s} tone="emerald">{s}</Badge>
                  ))}
                </div>
              )}
              {p.weaknesses.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-slate-400">Weaknesses:</span>
                  {p.weaknesses.map((w) => (
                    <Badge key={w} tone="rose">{w}</Badge>
                  ))}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title={`Key ${t.abbr} Teammates`}
          right={
            <Link to={`/teams/${t.abbr}`} className="text-xs text-emerald-400 hover:text-emerald-300">
              Full {t.abbr} Profile →
            </Link>
          }
        >
          {teammates.length === 0 ? (
            <p className="text-sm text-slate-400">No teammates found.</p>
          ) : (
            <div className="space-y-1.5 text-xs">
              {teammates.map((tm) => (
                <Link
                  key={tm.player_id}
                  to={`/players/${encodeURIComponent(tm.player_id)}`}
                  className="flex items-center justify-between rounded-lg bg-slate-950/60 px-3 py-2 hover:bg-slate-800/60"
                >
                  <div>
                    <span className="font-medium text-white">{tm.name}</span>
                    <span className="ml-2 text-slate-400">
                      {tm.pos} · {fmtNum(tm.pts)} PTS · {fmtNum(tm.mpg)} MPG
                    </span>
                  </div>
                  <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${scoreColor(tm.best_player_score)}`}>
                    {fmtNum(tm.best_player_score)}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card title={`Upcoming ${t.abbr} Games`}>
          {upcoming.length === 0 ? (
            <p className="text-sm text-slate-400">No upcoming games scheduled.</p>
          ) : (
            <div className="space-y-1.5 text-xs">
              {upcoming.map((g) => (
                <div
                  key={g.game_id}
                  className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/60 px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-slate-500">{g.game_date}</span>
                    <span className="text-slate-400">{g.is_home ? "vs" : "@"}</span>
                    <Link
                      to={`/teams/${g.opponent}`}
                      className="flex items-center gap-1.5 font-medium text-white hover:text-emerald-300"
                    >
                      {g.opponent_logo && <img src={g.opponent_logo} alt={g.opponent} className="h-4 w-4 object-contain" />}
                      <span>{g.opponent_name}</span>
                    </Link>
                  </div>
                  <Link
                    to={`/game/${g.game_id}`}
                    className="font-mono text-slate-300 hover:text-emerald-300"
                  >
                    {g.proj_spread_team != null ? `Mod ${fmtSpread(g.proj_spread_team)}` : "Matchup →"}
                    {g.fd_spread_team != null ? ` · FD ${fmtSpread(g.fd_spread_team)}` : ""}
                    {g.fd_ml_team != null ? ` (${fmtMl(g.fd_ml_team)})` : ""}
                  </Link>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
