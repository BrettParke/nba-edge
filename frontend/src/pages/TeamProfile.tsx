import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtMl, fmtNum, fmtSpread, scoreColor } from "../fmt";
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
  off_rtg: number | null;
  def_rtg: number | null;
  net_rtg: number | null;
  srs: number | null;
  pace?: number | null;
  efg_pct?: number | null;
  tov_pct?: number | null;
  orb_pct?: number | null;
  ft_fga?: number | null;
  opp_efg_pct?: number | null;
  opp_tov_pct?: number | null;
  drb_pct?: number | null;
  opp_ft_fga?: number | null;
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
  mpg: number | null;
  pts: number | null;
  trb: number | null;
  ast: number | null;
  bpm: number | null;
  vorp: number | null;
  offense_score: number | null;
  defense_score: number | null;
  two_way_score: number | null;
  best_player_score: number | null;
  tier: string | null;
  injury_status: string | null;
}

interface InjuryItem {
  player_id: string | null;
  player_name: string;
  position: string;
  status: string;
  comment: string;
  best_player_score: number | null;
  mpg: number | null;
  bpm: number | null;
  impact_pts: number;
  moves_line: boolean;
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

interface RecentGame {
  game_id: string;
  game_date: string;
  is_home: boolean;
  opponent: string;
  opponent_name: string;
  opponent_logo?: string;
  team_score: number;
  opp_score: number;
  margin: number;
  result: "W" | "L";
  close_spread_team: number | null;
  ats_result: "W" | "L" | "P" | null;
}

interface TeamProfileResponse {
  season: number;
  team: TeamSummary;
  teams: TeamOption[];
  ats_record: { wins: number; losses: number; pushes: number };
  roster: RosterPlayer[];
  injuries: InjuryItem[];
  upcoming_games: UpcomingGame[];
  recent_games: RecentGame[];
}

function outlookTone(outlook: TeamSummary["outlook"]): "emerald" | "amber" | "rose" | "slate" {
  if (outlook === "Playoffs") return "emerald";
  if (outlook === "Play-In") return "amber";
  if (outlook === "Lottery") return "rose";
  return "slate";
}

function injuryTone(status: string): "rose" | "amber" {
  return status.toLowerCase().includes("out") ? "rose" : "amber";
}

export default function TeamProfile() {
  const { teamAbbr } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<TeamProfileResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!teamAbbr) return;
    setError(null);
    setData(null);
    fetchJson<TeamProfileResponse>(`/api/teams/${encodeURIComponent(teamAbbr)}`)
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, [teamAbbr]);

  if (error) {
    return (
      <div className="space-y-3">
        <Link to="/teams" className="text-xs text-slate-400 hover:text-white">
          ← Back to Teams
        </Link>
        <div className="text-sm text-rose-400">Team not found ({error}).</div>
      </div>
    );
  }
  if (!data) return <div className="text-sm text-slate-400">Loading team profile...</div>;

  const { team: t, ats_record: ats, roster, injuries, upcoming_games: upcoming, recent_games: recent } = data;
  const hasAts = ats.wins + ats.losses + ats.pushes > 0;

  const fourFactors: Array<[string, number | null | undefined, number]> = [
    ["ORtg", t.off_rtg, 1],
    ["DRtg", t.def_rtg, 1],
    ["Net Rtg", t.net_rtg, 1],
    ["SRS", t.srs, 2],
    ["Pace", t.pace, 1],
    ["eFG%", t.efg_pct, 3],
    ["TOV%", t.tov_pct, 1],
    ["ORB%", t.orb_pct, 1],
    ["FT/FGA", t.ft_fga, 3],
    ["Opp eFG%", t.opp_efg_pct, 3],
    ["Opp TOV%", t.opp_tov_pct, 1],
    ["DRB%", t.drb_pct, 1],
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/teams" className="text-xs text-slate-400 hover:text-white">
          ← Back to Teams
        </Link>
        <select
          value={t.abbr}
          onChange={(e) => navigate(`/teams/${e.target.value}`)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
        >
          {data.teams.map((opt) => (
            <option key={opt.abbr} value={opt.abbr}>
              {opt.abbr} — {opt.name} {opt.power_rank ? `(#${opt.power_rank})` : ""}
            </option>
          ))}
        </select>
      </div>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            {t.logo && <img src={t.logo} alt={t.abbr} className="h-12 w-12 object-contain" />}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold text-white">{t.name}</h1>
                {t.outlook && <Badge tone={outlookTone(t.outlook)}>{t.outlook}</Badge>}
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                {t.conference}ern Conference · {t.division} Division
                {t.seed ? ` · Projected #${t.seed} Seed` : ""}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5 text-xs">
            <Badge tone="slate">Record {t.record}</Badge>
            {hasAts && (
              <Badge tone="emerald">
                ATS {ats.wins}-{ats.losses}{ats.pushes > 0 ? `-${ats.pushes}` : ""}
              </Badge>
            )}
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

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <StatTile label="Power Rank" value={t.power_rank ? `#${t.power_rank}` : "—"} sub={`Score ${fmtNum(t.power_score)}`} />
          <StatTile label="Offense Rank" value={t.off_rank ? `#${t.off_rank}` : "—"} sub={`ORtg ${fmtNum(t.off_rtg)}`} />
          <StatTile label="Defense Rank" value={t.def_rank ? `#${t.def_rank}` : "—"} sub={`DRtg ${fmtNum(t.def_rtg)}`} />
          <StatTile label="2-Way Rank" value={t.two_way_rank ? `#${t.two_way_rank}` : "—"} sub={`Net ${fmtNum(t.net_rtg)}`} />
          <StatTile label="SRS" value={fmtNum(t.srs, 2)} sub={t.pace != null ? `Pace ${fmtNum(t.pace)}` : undefined} />
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Four Factors & Efficiency">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {fourFactors.map(([label, val, digits]) => (
              <div key={label} className="rounded-lg bg-slate-950/60 px-3 py-2">
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className="mt-0.5 font-mono text-sm font-semibold text-white">
                  {fmtNum(val as number | null, digits)}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Injury Report">
          {injuries.length === 0 ? (
            <p className="text-sm text-slate-400">No listed ESPN injuries.</p>
          ) : (
            <div className="space-y-2">
              {injuries.map((inj, idx) => (
                <div
                  key={`${inj.player_name}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/60 px-3 py-2 text-xs"
                >
                  <div>
                    <div className="flex items-center gap-1.5 font-medium text-white">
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
                      <Badge tone={injuryTone(inj.status)}>{inj.status}</Badge>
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

      <Card title={`Roster (${roster.length})`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-2">#</th>
                <th className="py-2 pr-2">NBA #</th>
                <th className="py-2 pr-3">Player</th>
                <th className="py-2 pr-2">Pos</th>
                <th className="py-2 pr-2 text-right">MPG</th>
                <th className="py-2 pr-2 text-right">PTS</th>
                <th className="py-2 pr-2 text-right">TRB</th>
                <th className="py-2 pr-2 text-right">AST</th>
                <th className="py-2 pr-2 text-right">BPM</th>
                <th className="py-2 pr-2 text-right">VORP</th>
                <th className="py-2 pr-2 text-right">Off</th>
                <th className="py-2 pr-2 text-right">Def</th>
                <th className="py-2 pr-2 text-right">2-Way</th>
                <th className="py-2 pr-2 text-right">Rating</th>
                <th className="py-2">Tier</th>
              </tr>
            </thead>
            <tbody>
              {roster.map((p) => (
                <tr key={p.player_id} className="border-b border-slate-900 hover:bg-slate-800/40">
                  <td className="py-1.5 pr-2 font-mono text-slate-400">{p.team_rank}</td>
                  <td className="py-1.5 pr-2 font-mono text-slate-500">{p.league_rank ?? "—"}</td>
                  <td className="py-1.5 pr-3">
                    <div className="flex items-center gap-2">
                      <Link
                        to={`/players/${encodeURIComponent(p.player_id)}`}
                        className="font-medium text-white hover:text-emerald-300"
                      >
                        {p.name}
                      </Link>
                      {p.injury_status && <Badge tone={injuryTone(p.injury_status)}>{p.injury_status}</Badge>}
                    </div>
                  </td>
                  <td className="py-1.5 pr-2 text-slate-400">{p.pos || "—"}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.mpg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.pts)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.trb)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.ast)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.bpm)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(p.vorp)}</td>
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

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Upcoming Games">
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
                      <span>{g.opponent}</span>
                    </Link>
                  </div>
                  <Link to={`/game/${g.game_id}`} className="font-mono text-slate-300 hover:text-emerald-300">
                    {g.proj_spread_team != null ? `Mod ${fmtSpread(g.proj_spread_team)}` : "Matchup →"}
                    {g.fd_spread_team != null ? ` / FD ${fmtSpread(g.fd_spread_team)}` : ""}
                    {g.fd_ml_team != null ? ` · ML ${fmtMl(g.fd_ml_team)}` : ""}
                  </Link>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="Recent Games (Last 10)">
          {recent.length === 0 ? (
            <p className="text-sm text-slate-400">No completed games yet.</p>
          ) : (
            <div className="space-y-1.5 text-xs">
              {recent.map((g) => (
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
                      <span>{g.opponent}</span>
                    </Link>
                  </div>
                  <div className="flex items-center gap-2 font-mono">
                    <Link to={`/game/${g.game_id}`} className="hover:text-emerald-300">
                      <span className={g.result === "W" ? "font-bold text-emerald-400" : "font-bold text-rose-400"}>
                        {g.result}
                      </span>{" "}
                      <span className="text-slate-200">{g.team_score}-{g.opp_score}</span>
                    </Link>
                    {g.close_spread_team != null && (
                      <Badge tone={g.ats_result === "W" ? "emerald" : g.ats_result === "L" ? "rose" : "slate"}>
                        {fmtSpread(g.close_spread_team)} {g.ats_result}
                      </Badge>
                    )}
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
