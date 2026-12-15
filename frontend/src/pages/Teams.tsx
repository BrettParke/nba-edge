import { useEffect, useState } from "react";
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
  awards: { mvp: AwardRow[]; dpoy: AwardRow[]; smoy: AwardRow[] };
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
        <h1 className="text-2xl font-bold text-white">Team Power Rankings & Award Races</h1>
        <p className="text-sm text-slate-400">
          Proof Sports team Power/Off/Def scores paired with Basketball-Reference Four Factors.
        </p>
      </div>

      <Card title="30-Team Power Rankings">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-2">#</th>
                <th className="py-2 pr-3">Team</th>
                <th className="py-2 pr-2">W-L</th>
                <th className="py-2 pr-2 text-right">Power</th>
                <th className="py-2 pr-2 text-right">Off</th>
                <th className="py-2 pr-2 text-right">Def</th>
                <th className="py-2 pr-2 text-right">ORtg</th>
                <th className="py-2 pr-2 text-right">DRtg</th>
                <th className="py-2 pr-2 text-right">NRtg</th>
                <th className="py-2 pr-2 text-right">SRS</th>
                <th className="py-2 pr-2 text-right">Pace</th>
                <th className="py-2 text-right">eFG%</th>
              </tr>
            </thead>
            <tbody>
              {data.teams.map((t, idx) => (
                <tr key={t.team} className="border-b border-slate-900 hover:bg-slate-800/40">
                  <td className="py-1.5 pr-2 font-mono text-slate-500">{idx + 1}</td>
                  <td className="py-1.5 pr-3">
                    <div className="flex items-center gap-2 font-medium text-white">
                      {t.logo && <img src={t.logo} alt={t.team} className="h-5 w-5 object-contain" />}
                      <span>{t.name}</span>
                    </div>
                  </td>
                  <td className="py-1.5 pr-2 font-mono text-slate-300">
                    {t.wins != null && t.losses != null ? `${t.wins}-${t.losses}` : "—"}
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${scoreColor(t.power_score)}`}>
                      {fmtNum(t.power_score)}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.off_score)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.def_score)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.off_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.def_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.net_rtg)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.srs, 2)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{fmtNum(t.pace)}</td>
                  <td className="py-1.5 text-right font-mono">{fmtNum(t.efg_pct, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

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
                    <span className="font-medium text-white">{p.name}</span>
                    <span className="ml-1.5 text-slate-400">{p.team}</span>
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
