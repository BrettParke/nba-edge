import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtNum, scoreColor } from "../fmt";
import { Card } from "../ui";

interface TeamRow {
  team: string;
  name: string;
  conference: string;
  logo?: string;
  wins: number | null;
  losses: number | null;
  win_pct: number | null;
  power_rank: number;
  off_rank: number;
  def_rank: number;
  two_way_rank: number;
  power_score: number | null;
  off_score: number | null;
  def_score: number | null;
  off_rtg: number | null;
  def_rtg: number | null;
  net_rtg: number | null;
  srs: number | null;
  pace: number | null;
  efg_pct: number | null;
  opp_efg_pct: number | null;
}

interface UnitRankRow {
  rank: number;
  team: string;
  name: string;
  logo?: string;
  off_score?: number | null;
  off_rtg?: number | null;
  def_score?: number | null;
  def_rtg?: number | null;
}

interface AwardRow {
  player_id: string;
  name: string;
  team: string;
  pts?: number;
  bpm?: number;
  defense_score?: number;
  mvp_score?: number;
  dpoy_score?: number;
  smoy_score?: number;
}

interface TeamsResponse {
  season: number;
  teams: TeamRow[];
  best_offense: UnitRankRow[];
  best_defense: UnitRankRow[];
  awards: { mvp: AwardRow[]; dpoy: AwardRow[]; smoy: AwardRow[] };
}

function rankPill(rank: number | null | undefined): string {
  if (!rank) return "text-slate-400";
  if (rank <= 5) return "bg-emerald-500/25 text-emerald-300 border border-emerald-500/40";
  if (rank <= 10) return "bg-green-500/15 text-green-300 border border-green-500/30";
  if (rank <= 20) return "bg-slate-800/80 text-slate-300";
  if (rank <= 25) return "bg-amber-500/15 text-amber-300 border border-amber-500/30";
  return "bg-rose-500/20 text-rose-300 border border-rose-500/30";
}

export default function Teams() {
  const [data, setData] = useState<TeamsResponse | null>(null);

  useEffect(() => {
    fetchJson<TeamsResponse>("/api/teams").then(setData);
  }, []);

  if (!data) return <div className="text-sm text-slate-400">Loading teams...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">NBA Team Rankings & Award Races</h1>
        <p className="text-sm text-slate-400">
          Power = Win% + Net Rating + SRS. Offense/Defense blend ratings with Four Factors on a 0–100 scale.
        </p>
      </div>

      <Card title="30-Team Power Rankings">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-2">#</th>
                <th className="py-2 pr-3">Team</th>
                <th className="py-2 pr-2">Conf</th>
                <th className="py-2 pr-2">Record</th>
                <th className="py-2 pr-2 text-right">Win%</th>
                <th className="py-2 pr-2 text-right">Net Rtg</th>
                <th className="py-2 pr-2 text-right">SRS</th>
                <th className="py-2 pr-2 text-right">Off Rtg</th>
                <th className="py-2 pr-2 text-right">Def Rtg</th>
                <th className="py-2 pr-2 text-right">Off Rk</th>
                <th className="py-2 pr-2 text-right">Def Rk</th>
                <th className="py-2 pr-2 text-right">2-Way Rk</th>
                <th className="py-2 text-right">Power</th>
              </tr>
            </thead>
            <tbody>
              {data.teams.map((t, idx) => (
                <tr key={t.team} className="border-b border-slate-900 hover:bg-slate-800/40">
                  <td className="py-1.5 pr-2 font-mono text-slate-500">{t.power_rank ?? idx + 1}</td>
                  <td className="py-1.5 pr-3">
                    <Link
                      to={`/teams/${t.team}`}
                      className="flex items-center gap-2 font-medium text-white hover:text-emerald-300"
                    >
                      {t.logo && <img src={t.logo} alt={t.team} className="h-5 w-5 object-contain" />}
                      <span>{t.name}</span>
                    </Link>
                  </td>
                  <td className="py-1.5 pr-2 text-slate-400">{t.conference}</td>
                  <td className="py-1.5 pr-2 font-mono text-slate-300">
                    {t.wins != null && t.losses != null ? `${t.wins}-${t.losses}` : "—"}
                  </td>
                  <td className="py-1.5 pr-2 text-right font-mono text-slate-300">
                    {t.win_pct != null ? t.win_pct.toFixed(3).replace(/^0/, "") : "—"}
                  </td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.net_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.srs, 2)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.off_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.def_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`inline-block min-w-[2rem] rounded px-1.5 py-0.5 text-center font-mono ${rankPill(t.off_rank)}`}>
                      {t.off_rank}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`inline-block min-w-[2rem] rounded px-1.5 py-0.5 text-center font-mono ${rankPill(t.def_rank)}`}>
                      {t.def_rank}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`inline-block min-w-[2rem] rounded px-1.5 py-0.5 text-center font-mono ${rankPill(t.two_way_rank)}`}>
                      {t.two_way_rank}
                    </span>
                  </td>
                  <td className="py-1.5 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${scoreColor(t.power_score)}`}>
                      {fmtNum(t.power_score)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Best Offense (Top 10)">
          <div className="space-y-1.5 text-xs">
            {(data.best_offense || []).map((t) => (
              <Link
                key={t.team}
                to={`/teams/${t.team}`}
                className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5 hover:bg-slate-800/60"
              >
                <div className="flex items-center gap-2">
                  <span className="w-4 font-mono text-slate-500">{t.rank}</span>
                  {t.logo && <img src={t.logo} alt={t.team} className="h-4 w-4 object-contain" />}
                  <span className="font-medium text-white">{t.name}</span>
                </div>
                <div className="flex items-center gap-3 font-mono">
                  <span className="text-slate-400">ORtg {fmtNum(t.off_rtg)}</span>
                  <span className="font-semibold text-emerald-400">{fmtNum(t.off_score)}</span>
                </div>
              </Link>
            ))}
          </div>
        </Card>

        <Card title="Best Defense (Top 10)">
          <div className="space-y-1.5 text-xs">
            {(data.best_defense || []).map((t) => (
              <Link
                key={t.team}
                to={`/teams/${t.team}`}
                className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5 hover:bg-slate-800/60"
              >
                <div className="flex items-center gap-2">
                  <span className="w-4 font-mono text-slate-500">{t.rank}</span>
                  {t.logo && <img src={t.logo} alt={t.team} className="h-4 w-4 object-contain" />}
                  <span className="font-medium text-white">{t.name}</span>
                </div>
                <div className="flex items-center gap-3 font-mono">
                  <span className="text-slate-400">DRtg {fmtNum(t.def_rtg)}</span>
                  <span className="font-semibold text-emerald-400">{fmtNum(t.def_score)}</span>
                </div>
              </Link>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        {[
          { title: "MVP Race", list: data.awards.mvp, key: "mvp_score" as const },
          { title: "Defensive Player of the Year", list: data.awards.dpoy, key: "dpoy_score" as const },
          { title: "Sixth Man of the Year", list: data.awards.smoy, key: "smoy_score" as const },
        ].map((board) => (
          <Card key={board.title} title={board.title}>
            <div className="space-y-1.5 text-xs">
              {board.list.map((p, idx) => (
                <div key={p.player_id} className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5">
                  <div>
                    <span className="mr-2 font-mono text-slate-500">{idx + 1}</span>
                    <Link
                      to={`/players/${encodeURIComponent(p.player_id)}`}
                      className="font-medium text-white hover:text-emerald-300"
                    >
                      {p.name}
                    </Link>
                    <Link to={`/teams/${p.team}`} className="ml-1.5 text-slate-400 hover:text-emerald-300">
                      {p.team}
                    </Link>
                  </div>
                  <span className="font-mono font-semibold text-emerald-400">{fmtNum(p[board.key])}</span>
                </div>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
