import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtNum, scoreColor } from "../fmt";
import { Badge, Card, StatTile } from "../ui";

interface TeamOption {
  abbr: string;
  name: string;
  conference: string;
  power_rank: number | null;
}

interface TeamSummary {
  abbr: string;
  name: string;
  conference: string;
  division: string;
  logo?: string;
  wins: number;
  losses: number;
  record: string;
  power_rank: number | null;
  off_rank: number | null;
  def_rank: number | null;
  two_way_rank: number | null;
  power_score: number | null;
  off_score: number | null;
  def_score: number | null;
  srs: number | null;
  net_rtg: number | null;
  seed: number | null;
  proj_w: number | null;
  proj_l: number | null;
  outlook: "Playoffs" | "Play-In" | "Lottery" | null;
  last10: string | null;
  last10_margin: number | null;
}

interface RosterPlayer {
  player_id: string;
  team_rank: number;
  league_rank: number | null;
  name: string;
  pos: string;
  age: number | null;
  games: number | null;
  games_started: number | null;
  mpg: number | null;
  pts: number | null;
  trb: number | null;
  ast: number | null;
  bpm: number | null;
  offense_score: number | null;
  defense_score: number | null;
  two_way_score: number | null;
  best_player_score: number | null;
  tier: string | null;
  injury_status: string | null;
  injury_comment: string | null;
}

interface RosterResponse {
  season: number;
  team: TeamSummary;
  roster: RosterPlayer[];
  teams: TeamOption[];
}

function injuryTone(status: string): "rose" | "amber" {
  return status.toLowerCase().includes("out") ? "rose" : "amber";
}

function outlookTone(outlook: TeamSummary["outlook"]): "emerald" | "amber" | "rose" | "slate" {
  if (outlook === "Playoffs") return "emerald";
  if (outlook === "Play-In") return "amber";
  if (outlook === "Lottery") return "rose";
  return "slate";
}

export default function Rosters() {
  const [searchParams, setSearchParams] = useSearchParams();
  const teamParam = (searchParams.get("team") || "PHI").toUpperCase();
  const [data, setData] = useState<RosterResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    fetchJson<RosterResponse>(`/api/rosters/${encodeURIComponent(teamParam)}`)
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, [teamParam]);

  const handleSelectTeam = (abbr: string) => {
    setSearchParams({ team: abbr });
  };

  if (error) return <div className="text-sm text-rose-400">Failed to load roster: {error}</div>;
  if (!data) return <div className="text-sm text-slate-400">Loading team roster...</div>;

  const t = data.team;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Team Rosters & Player Stats</h1>
          <p className="text-sm text-slate-400">
            Pick a team to view its roster sorted by Overall rating. League Rank is the player&apos;s rank among all NBA players.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="roster-team-select" className="text-xs font-medium uppercase tracking-wider text-slate-400">
            Select team
          </label>
          <select
            id="roster-team-select"
            value={t.abbr}
            onChange={(e) => handleSelectTeam(e.target.value)}
            className="rounded-lg border border-sky-500/50 bg-slate-900 px-3 py-2 text-sm font-semibold text-white focus:border-sky-400 focus:outline-none"
          >
            {data.teams.map((opt) => (
              <option key={opt.abbr} value={opt.abbr}>
                {opt.abbr} — {opt.name} {opt.power_rank ? `(#${opt.power_rank})` : ""}
              </option>
            ))}
          </select>
        </div>
      </div>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            {t.logo && <img src={t.logo} alt={t.abbr} className="h-12 w-12 object-contain" />}
            <div>
              <div className="flex items-center gap-2">
                <Link to={`/teams/${t.abbr}`} className="text-xl font-bold text-white hover:text-emerald-300">
                  {t.name}
                </Link>
                {t.outlook && <Badge tone={outlookTone(t.outlook)}>{t.outlook}</Badge>}
              </div>
              <div className="text-xs text-slate-400">
                {t.conference}ern Conference · {t.division} Division
                {t.seed ? ` · Projected #${t.seed} Seed` : ""}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <Badge tone="slate">Record {t.record}</Badge>
            {t.proj_w != null && t.proj_l != null && (
              <Badge tone="blue">Proj {t.proj_w}-{t.proj_l}</Badge>
            )}
            {t.last10 && t.last10 !== "—" && (
              <Badge tone="slate">
                L10 {t.last10}
                {t.last10_margin != null ? ` (${t.last10_margin > 0 ? "+" : ""}${fmtNum(t.last10_margin)})` : ""}
              </Badge>
            )}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <StatTile
            label="Power Rank"
            value={t.power_rank ? `#${t.power_rank}` : "—"}
            sub={t.power_score != null ? `Score ${fmtNum(t.power_score)}` : undefined}
          />
          <StatTile
            label="Offense Rank"
            value={t.off_rank ? `#${t.off_rank}` : "—"}
            sub={t.off_score != null ? `Score ${fmtNum(t.off_score)}` : undefined}
          />
          <StatTile
            label="Defense Rank"
            value={t.def_rank ? `#${t.def_rank}` : "—"}
            sub={t.def_score != null ? `Score ${fmtNum(t.def_score)}` : undefined}
          />
          <StatTile
            label="2-Way Rank"
            value={t.two_way_rank ? `#${t.two_way_rank}` : "—"}
            sub={t.srs != null ? `SRS ${t.srs > 0 ? "+" : ""}${fmtNum(t.srs, 2)}` : undefined}
          />
        </div>
      </Card>

      <Card title={`${t.name} Roster (${data.roster.length})`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-2">Team #</th>
                <th className="py-2 pr-2">NBA #</th>
                <th className="py-2 pr-3">Player</th>
                <th className="py-2 pr-2">Pos</th>
                <th className="py-2 pr-2 text-right">Age</th>
                <th className="py-2 pr-2 text-right">G</th>
                <th className="py-2 pr-2 text-right">GS</th>
                <th className="py-2 pr-2 text-right">MPG</th>
                <th className="py-2 pr-2 text-right">PTS</th>
                <th className="py-2 pr-2 text-right">TRB</th>
                <th className="py-2 pr-2 text-right">AST</th>
                <th className="py-2 pr-2 text-right">BPM</th>
                <th className="py-2 pr-2 text-right">Off</th>
                <th className="py-2 pr-2 text-right">Def</th>
                <th className="py-2 pr-2 text-right">2-Way</th>
                <th className="py-2 pr-2 text-right">Rating</th>
                <th className="py-2">Tier</th>
              </tr>
            </thead>
            <tbody>
              {data.roster.map((p) => (
                <tr key={p.player_id} className="border-b border-slate-900 hover:bg-slate-800/40">
                  <td className="py-1.5 pr-2 font-mono font-semibold text-slate-300">{p.team_rank}</td>
                  <td className="py-1.5 pr-2 font-mono text-slate-400">{p.league_rank ?? "—"}</td>
                  <td className="py-1.5 pr-3">
                    <div className="flex items-center gap-2">
                      <Link
                        to={`/players/${encodeURIComponent(p.player_id)}`}
                        className="font-medium text-white hover:text-emerald-300"
                      >
                        {p.name}
                      </Link>
                      {p.injury_status && (
                        <Badge tone={injuryTone(p.injury_status)}>{p.injury_status}</Badge>
                      )}
                    </div>
                  </td>
                  <td className="py-1.5 pr-2 text-slate-400">{p.pos || "—"}</td>
                  <td className="py-1.5 pr-2 text-right font-mono text-slate-300">{p.age ?? "—"}</td>
                  <td className="py-1.5 pr-2 text-right font-mono text-slate-300">{p.games ?? "—"}</td>
                  <td className="py-1.5 pr-2 text-right font-mono text-slate-300">{p.games_started ?? "—"}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.mpg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.pts)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.trb)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.ast)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.bpm)}</td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono ${scoreColor(p.offense_score)}`}>
                      {fmtNum(p.offense_score)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono ${scoreColor(p.defense_score)}`}>
                      {fmtNum(p.defense_score)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono ${scoreColor(p.two_way_score)}`}>
                      {fmtNum(p.two_way_score)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${scoreColor(p.best_player_score)}`}>
                      {fmtNum(p.best_player_score)}
                    </span>
                  </td>
                  <td className="py-1.5 text-slate-400">{p.tier || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
