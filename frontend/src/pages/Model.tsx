import { useEffect, useState } from "react";
import { fetchJson } from "../api";
import { fmtMl, fmtNum, fmtSpread } from "../fmt";
import { Badge, Card, StatTile } from "../ui";

interface BetSummary {
  bets?: number;
  wins?: number;
  losses?: number;
  pushes?: number;
  win_pct?: number | null;
  units?: number;
  roi_pct?: number | null;
}

interface LoggedRecord {
  wins: number;
  losses: number;
  pushes: number;
  pending: number;
}

interface ModelResponse {
  season: number;
  avg_clv: number | null;
  logged_record: { spread: LoggedRecord; ml: LoggedRecord };
  backtest: {
    games_evaluated: number;
    mae: number | null;
    brier: number | null;
    ats: BetSummary;
    ml: BetSummary;
    recent_plays: Array<{
      game_id: string;
      game_date: string;
      matchup: string;
      score: string;
      proj_spread: number;
      close_spread: number | null;
      ats_pick: { team: string; edge: number; result: string } | null;
      ml_pick: { team: string; price: number; edge: number; result: string } | null;
    }>;
  };
  logged_picks: Array<{
    id: number;
    game_date: string;
    away_team: string;
    home_team: string;
    market: "spread" | "ml";
    team: string;
    line: number | null;
    price: number;
    result: string | null;
  }>;
}

export default function Model() {
  const [data, setData] = useState<ModelResponse | null>(null);

  useEffect(() => {
    fetchJson<ModelResponse>("/api/model").then(setData);
  }, []);

  if (!data) return <div className="text-sm text-slate-400">Loading model record...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Model</h1>
        <p className="text-sm text-slate-400">Season record from logged Slate picks · Wins–Losses–Pushes</p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <LoggedRecordTile label="Logged Spread Record" record={data.logged_record.spread} />
        <LoggedRecordTile label="Logged Moneyline Record" record={data.logged_record.ml} />
        <StatTile label="Avg Logged CLV (recent)" value={fmtNum(data.avg_clv, 2)} />
      </div>

      <Card title="Recent Logged Slate Picks">
        {data.logged_picks.length === 0 ? (
          <p className="text-sm text-slate-400">No Slate picks logged this season.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Matchup</th>
                  <th className="py-2 pr-3">Logged Pick</th>
                  <th className="py-2">Result</th>
                </tr>
              </thead>
              <tbody>
                {data.logged_picks.map((p) => (
                  <tr key={p.id} className="border-b border-slate-900">
                    <td className="py-1.5 pr-3 font-mono text-slate-400">{p.game_date}</td>
                    <td className="py-1.5 pr-3 font-medium text-white">{p.away_team} @ {p.home_team}</td>
                    <td className="py-1.5 pr-3 font-mono text-slate-300">
                      {p.team} {p.market === "spread" ? `${fmtSpread(p.line)} (${fmtMl(p.price)})` : `ML ${fmtMl(p.price)}`}
                    </td>
                    <td className="py-1.5">
                      <Badge tone={p.result === "win" ? "emerald" : p.result === "loss" ? "rose" : "slate"}>
                        {p.result ?? "pending"}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Backtest data={data.backtest} />
    </div>
  );
}

function LoggedRecordTile({ label, record }: { label: string; record: LoggedRecord }) {
  return (
    <StatTile label={label} value={`${record.wins}-${record.losses}-${record.pushes}`} sub={`${record.pending} pending`} />
  );
}

function Backtest({ data: bt }: { data: ModelResponse["backtest"] }) {
  const atsRec = bt.ats.bets ? `${bt.ats.wins}-${bt.ats.losses}${bt.ats.pushes ? `-${bt.ats.pushes}` : ""}` : "0-0";
  const mlRec = bt.ml.bets ? `${bt.ml.wins}-${bt.ml.losses}${bt.ml.pushes ? `-${bt.ml.pushes}` : ""}` : "0-0";

  return (
    <section className="space-y-4 border-t border-slate-800 pt-6" aria-labelledby="backtest-heading">
      <div>
        <h2 id="backtest-heading" className="text-xl font-bold text-white">
          Backtest (closing lines, no injuries) — not real picks
        </h2>
        <p className="text-sm text-slate-400">
          Current-season-only walk-forward evaluation against ESPN closing spreads and moneylines.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Games Evaluated" value={String(bt.games_evaluated)} />
        <StatTile label="Margin MAE" value={bt.mae != null ? `${bt.mae.toFixed(2)} pts` : "—"} />
        <StatTile
          label="ATS (>= 2.0 pts)"
          value={atsRec}
          sub={bt.ats.roi_pct != null ? `${bt.ats.win_pct}% · ROI ${bt.ats.roi_pct}%` : "No graded bets"}
        />
        <StatTile
          label="ML (>= 3%, -200..+199)"
          value={mlRec}
          sub={bt.ml.roi_pct != null ? `${bt.ml.win_pct}% · ROI ${bt.ml.roi_pct}%` : "No graded bets"}
        />
      </div>

      <Card title="Recent Simulated Plays">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-3">Date</th>
                <th className="py-2 pr-3">Matchup</th>
                <th className="py-2 pr-3">Score</th>
                <th className="py-2 pr-3 text-right">Model</th>
                <th className="py-2 pr-3 text-right">Close</th>
                <th className="py-2 pr-3">ATS Pick</th>
                <th className="py-2">ML Pick</th>
              </tr>
            </thead>
            <tbody>
              {bt.recent_plays.map((r) => (
                <tr key={r.game_id} className="border-b border-slate-900">
                  <td className="py-1.5 pr-3 font-mono text-slate-400">{r.game_date}</td>
                  <td className="py-1.5 pr-3 font-medium text-white">{r.matchup}</td>
                  <td className="py-1.5 pr-3 font-mono text-slate-300">{r.score}</td>
                  <td className="py-1.5 pr-3 text-right font-mono">{fmtSpread(r.proj_spread)}</td>
                  <td className="py-1.5 pr-3 text-right font-mono">{fmtSpread(r.close_spread)}</td>
                  <td className="py-1.5 pr-3">
                    {r.ats_pick ? (
                      <Badge tone={r.ats_pick.result === "win" ? "emerald" : r.ats_pick.result === "loss" ? "rose" : "slate"}>
                        {r.ats_pick.team} ({r.ats_pick.edge}p) · {r.ats_pick.result}
                      </Badge>
                    ) : "—"}
                  </td>
                  <td className="py-1.5">
                    {r.ml_pick ? (
                      <Badge tone={r.ml_pick.result === "win" ? "emerald" : r.ml_pick.result === "loss" ? "rose" : "slate"}>
                        {r.ml_pick.team} {fmtMl(r.ml_pick.price)} ({r.ml_pick.edge}%) · {r.ml_pick.result}
                      </Badge>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </section>
  );
}
