import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtNum } from "../fmt";
import { Badge, Card } from "../ui";

interface OutlookTeam {
  seed: number;
  team: string;
  name: string;
  conference: string;
  division: string;
  logo?: string;
  wins: number;
  losses: number;
  record: string;
  last10: string;
  last10_margin: number | null;
  srs: number | null;
  remaining_games: number;
  rem_sos: number | null;
  proj_w_exact: number;
  proj_w: number;
  proj_l: number;
  outlook: "Playoffs" | "Play-In" | "Lottery";
}

interface OutlookResponse {
  season: number;
  east: OutlookTeam[];
  west: OutlookTeam[];
}

function projWinColor(w: number): string {
  if (w >= 52) return "bg-emerald-500/25 text-emerald-300 border border-emerald-500/40";
  if (w >= 44) return "bg-green-500/20 text-green-300 border border-green-500/30";
  if (w >= 34) return "bg-slate-800 text-slate-200 border border-slate-700";
  if (w >= 26) return "bg-amber-500/15 text-amber-300 border border-amber-500/30";
  return "bg-rose-500/20 text-rose-300 border border-rose-500/30";
}

function outlookTone(outlook: OutlookTeam["outlook"]): "emerald" | "amber" | "rose" {
  if (outlook === "Playoffs") return "emerald";
  if (outlook === "Play-In") return "amber";
  return "rose";
}

function ConferenceTable({ title, rows }: { title: string; rows: OutlookTeam[] }) {
  return (
    <Card title={title}>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400">
              <th className="py-2 pr-2">Seed</th>
              <th className="py-2 pr-3">Team</th>
              <th className="py-2 pr-2">Record</th>
              <th className="py-2 pr-2">Last 10</th>
              <th className="py-2 pr-2 text-right">L10 Margin</th>
              <th className="py-2 pr-2 text-right">Proj W</th>
              <th className="py-2 pr-2 text-right">Proj L</th>
              <th className="py-2 text-right">Outlook</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => {
              const cutoff = t.seed === 6 || t.seed === 10;
              return (
                <tr
                  key={t.team}
                  className={`hover:bg-slate-800/40 ${
                    cutoff ? "border-b-2 border-dashed border-slate-700" : "border-b border-slate-900"
                  }`}
                >
                  <td className="py-1.5 pr-2 font-mono text-slate-400">{t.seed}</td>
                  <td className="py-1.5 pr-3">
                    <Link
                      to={`/rosters?team=${t.team}`}
                      className="flex items-center gap-2 font-medium text-white hover:text-emerald-300"
                    >
                      {t.logo && <img src={t.logo} alt={t.team} className="h-5 w-5 object-contain" />}
                      <span className="truncate">{t.name}</span>
                    </Link>
                  </td>
                  <td className="py-1.5 pr-2 font-mono text-slate-300">{t.record}</td>
                  <td className="py-1.5 pr-2 font-mono text-slate-300">{t.last10}</td>
                  <td
                    className={`py-1.5 pr-2 text-right font-mono ${
                      t.last10_margin == null
                        ? "text-slate-500"
                        : t.last10_margin > 0
                        ? "text-emerald-400"
                        : t.last10_margin < 0
                        ? "text-rose-400"
                        : "text-slate-300"
                    }`}
                  >
                    {t.last10_margin == null
                      ? "—"
                      : `${t.last10_margin > 0 ? "+" : ""}${fmtNum(t.last10_margin)}`}
                  </td>
                  <td className="py-1.5 pr-2 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${projWinColor(t.proj_w)}`}>
                      {t.proj_w}
                    </span>
                  </td>
                  <td className="py-1.5 pr-2 text-right font-mono text-slate-300">{t.proj_l}</td>
                  <td className="py-1.5 text-right">
                    <Badge tone={outlookTone(t.outlook)}>{t.outlook}</Badge>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export default function Outlook() {
  const [data, setData] = useState<OutlookResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchJson<OutlookResponse>("/api/outlook")
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <div className="text-sm text-rose-400">Failed to load team outlook: {error}</div>;
  if (!data) return <div className="text-sm text-slate-400">Loading team outlook...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Team Outlook — Form & Projections</h1>
        <p className="text-sm text-slate-400">
          Last-10-game form and projected 82-game finish (current wins + remaining schedule win probability from
          schedule-adjusted margin / SRS). Seeds ordered by projected wins.
        </p>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <ConferenceTable title="Eastern Conference" rows={data.east} />
        <ConferenceTable title="Western Conference" rows={data.west} />
      </div>
    </div>
  );
}
