import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { fetchJson } from "../api";
import { fmtNum, scoreColor } from "../fmt";
import { Card } from "../ui";

interface PlayerRow {
  player_id: string;
  name: string;
  team: string;
  pos: string;
  age: number | null;
  games: number;
  mpg: number;
  pts: number;
  trb: number;
  ast: number;
  stl: number;
  blk: number;
  ts_pct: number | null;
  per: number | null;
  bpm: number | null;
  dbpm?: number | null;
  vorp: number | null;
  offense_score: number | null;
  defense_score: number | null;
  two_way_score: number | null;
  best_player_score: number | null;
  workload_score: number | null;
  tier: string;
  qualified: number;
  overall_rank: number | null;
}

interface WorstPlayerRow extends PlayerRow {
  worst_rank: number;
  league_rank: number | null;
}

interface WorstPlayersResponse {
  season: number;
  min_mpg: number;
  min_games: number;
  eligible_count: number;
  total_players: number;
  worst_overall: WorstPlayerRow[];
  worst_offense: WorstPlayerRow[];
  worst_defense: WorstPlayerRow[];
}

function worstPill(score: number | null | undefined): string {
  if (score == null) return "bg-slate-800 text-slate-300";
  if (score <= 30) return "bg-rose-600/35 text-rose-200 border border-rose-500/50";
  if (score <= 38) return "bg-rose-500/25 text-rose-300 border border-rose-500/40";
  return "bg-amber-500/15 text-amber-300 border border-amber-500/30";
}

function WorstBoard({
  title,
  scoreLabel,
  metricLabel,
  rows,
  scoreOf,
  metricOf,
}: {
  title: string;
  scoreLabel: string;
  metricLabel: string;
  rows: WorstPlayerRow[];
  scoreOf: (p: WorstPlayerRow) => number | null;
  metricOf: (p: WorstPlayerRow) => string;
}) {
  return (
    <Card title={title}>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400">
              <th className="py-2 pr-1.5">#</th>
              <th className="py-2 pr-2">Player</th>
              <th className="py-2 pr-1.5">Tm</th>
              <th className="py-2 pr-1.5 text-right">MPG</th>
              <th className="py-2 pr-1.5 text-right">{scoreLabel}</th>
              <th className="py-2 pr-1.5 text-right">Rk</th>
              <th className="py-2 text-right">{metricLabel}</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-4 text-center text-slate-500">
                  No eligible regulars match the current filters.
                </td>
              </tr>
            ) : (
              rows.map((p) => (
                <tr key={p.player_id} className="border-b border-slate-900 hover:bg-slate-800/40">
                  <td className="py-1.5 pr-1.5 font-mono text-slate-500">{p.worst_rank}</td>
                  <td className="py-1.5 pr-2 font-medium text-white">
                    <Link to={`/players/${encodeURIComponent(p.player_id)}`} className="hover:text-emerald-300">
                      {p.name}
                    </Link>
                  </td>
                  <td className="py-1.5 pr-1.5 text-slate-400">
                    <Link to={`/teams/${p.team}`} className="hover:text-emerald-300">
                      {p.team}
                    </Link>
                  </td>
                  <td className="py-1.5 pr-1.5 text-right font-mono text-slate-300">{fmtNum(p.mpg)}</td>
                  <td className="py-1.5 pr-1.5 text-right">
                    <span className={`rounded px-1.5 py-0.5 font-mono font-bold ${worstPill(scoreOf(p))}`}>
                      {fmtNum(scoreOf(p))}
                    </span>
                  </td>
                  <td className="py-1.5 pr-1.5 text-right font-mono text-slate-400">{p.league_rank ?? "—"}</td>
                  <td className="py-1.5 text-right font-mono text-slate-300">{metricOf(p)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export default function Players() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") === "worst" ? "worst" : "rankings";
  const [players, setPlayers] = useState<PlayerRow[]>([]);
  const [q, setQ] = useState("");
  const [pos, setPos] = useState("ALL");
  const [qualified, setQualified] = useState(true);
  const [sort, setSort] = useState("best_player_score");

  const [minMpg, setMinMpg] = useState(20);
  const [minGames, setMinGames] = useState(10);
  const [worst, setWorst] = useState<WorstPlayersResponse | null>(null);
  const [worstError, setWorstError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams({ sort, qualified: String(qualified) });
    if (pos !== "ALL") params.set("pos", pos);
    if (q.trim()) params.set("q", q.trim());
    fetchJson<{ players: PlayerRow[] }>(`/api/players?${params.toString()}`).then((res) => {
      setPlayers(res.players);
    });
  }, [q, pos, qualified, sort]);

  useEffect(() => {
    if (activeTab !== "worst") return;
    let cancelled = false;
    setWorstError(null);
    const safeMpg = Math.min(48, Math.max(0, Number.isFinite(minMpg) ? minMpg : 0));
    const safeGames = Math.min(82, Math.max(0, Math.trunc(Number.isFinite(minGames) ? minGames : 0)));
    fetchJson<WorstPlayersResponse>(`/api/players/worst?min_mpg=${safeMpg}&min_games=${safeGames}&limit=15`)
      .then((res) => {
        if (!cancelled) setWorst(res);
      })
      .catch((err) => {
        if (!cancelled) setWorstError(err instanceof Error ? err.message : "Failed to load worst players.");
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, minMpg, minGames]);

  const setTab = (tab: "rankings" | "worst") => {
    if (tab === "worst") {
      setSearchParams({ tab: "worst" });
    } else {
      setSearchParams({});
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">
            {activeTab === "worst" ? "Worst Players — Regulars Only" : "Player Rankings"}
          </h1>
          <p className="text-sm text-slate-400">
            {activeTab === "worst"
              ? "The least effective players who still get real minutes. #1 = worst. Ratings use the same scales as the main rankings."
              : "Live Proof Sports player ratings (Offense, Defense, Two-Way, Rating) powering Out-injury adjustments."}
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => setTab("rankings")}
            className={`rounded-md px-3 py-1.5 transition ${
              activeTab === "rankings" ? "bg-slate-800 text-white" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Rankings
          </button>
          <button
            type="button"
            onClick={() => setTab("worst")}
            className={`rounded-md px-3 py-1.5 transition ${
              activeTab === "worst" ? "bg-rose-500/20 text-rose-300" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Worst Players
          </button>
        </div>
      </div>

      {activeTab === "worst" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/70 px-4 py-3 text-xs text-slate-300">
            <div>
              Regulars only: <span className="font-semibold text-white">{minMpg}+ MPG</span>,{" "}
              <span className="font-semibold text-white">{minGames}+ games</span>, qualified
              {worst && (
                <>
                  {" · "}
                  <span className="font-semibold text-emerald-400">{worst.eligible_count}</span> players eligible
                  {" · "}Rk = league rank among all {worst.total_players} players (higher = worse)
                </>
              )}
            </div>
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-1.5">
                <span className="text-slate-400">Min MPG</span>
                <input
                  type="number"
                  step="any"
                  min={0}
                  max={48}
                  value={minMpg}
                  onChange={(e) => setMinMpg(Math.min(48, Math.max(0, Number(e.target.value) || 0)))}
                  className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-white"
                />
              </label>
              <label className="flex items-center gap-1.5">
                <span className="text-slate-400">Min G</span>
                <input
                  type="number"
                  step={1}
                  min={0}
                  max={82}
                  value={minGames}
                  onChange={(e) => setMinGames(Math.min(82, Math.max(0, Math.trunc(Number(e.target.value) || 0))))}
                  className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-white"
                />
              </label>
            </div>
          </div>

          {worstError ? (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
              {worstError}
            </div>
          ) : !worst ? (
            <div className="text-sm text-slate-400">Loading worst players...</div>
          ) : (
            <div className="grid gap-4 lg:grid-cols-3">
              <WorstBoard
                title="Worst Overall"
                scoreLabel="Rating"
                metricLabel="BPM"
                rows={worst.worst_overall}
                scoreOf={(p) => p.best_player_score}
                metricOf={(p) => fmtNum(p.bpm)}
              />
              <WorstBoard
                title="Worst Offense"
                scoreLabel="Off"
                metricLabel="TS%"
                rows={worst.worst_offense}
                scoreOf={(p) => p.offense_score}
                metricOf={(p) => (p.ts_pct != null ? p.ts_pct.toFixed(3).replace(/^0/, "") : "—")}
              />
              <WorstBoard
                title="Worst Defense"
                scoreLabel="Def"
                metricLabel="DBPM"
                rows={worst.worst_defense}
                scoreOf={(p) => p.defense_score}
                metricOf={(p) => fmtNum(p.dbpm)}
              />
            </div>
          )}
        </div>
      ) : (
        <Card title={`All Players (${players.length})`}>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search player..."
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            />
            <select
              value={pos}
              onChange={(e) => setPos(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              {["ALL", "PG", "SG", "SF", "PF", "C"].map((p) => (
                <option key={p} value={p}>{p === "ALL" ? "All Positions" : p}</option>
              ))}
            </select>
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              <option value="best_player_score">Sort: Rating</option>
              <option value="offense_score">Sort: Offense</option>
              <option value="defense_score">Sort: Defense</option>
              <option value="two_way_score">Sort: Two-Way</option>
              <option value="bpm">Sort: BPM</option>
              <option value="pts">Sort: PPG</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input type="checkbox" checked={qualified} onChange={(e) => setQualified(e.target.checked)} />
              Qualified only
            </label>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-2">#</th>
                  <th className="py-2 pr-3">Player</th>
                  <th className="py-2 pr-2">Tm</th>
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
                {players.slice(0, 150).map((p, i) => (
                  <tr key={p.player_id} className="border-b border-slate-900 hover:bg-slate-800/40">
                    <td className="py-1.5 pr-2 font-mono text-slate-500">{p.overall_rank ?? i + 1}</td>
                    <td className="py-1.5 pr-3 font-medium text-white">
                      <Link to={`/players/${encodeURIComponent(p.player_id)}`} className="hover:text-emerald-300">
                        {p.name}
                      </Link>
                    </td>
                    <td className="py-1.5 pr-2 text-slate-300">
                      <Link to={`/teams/${p.team}`} className="hover:text-emerald-300">
                        {p.team}
                      </Link>
                    </td>
                    <td className="py-1.5 pr-2 text-slate-400">{p.pos}</td>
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
                    <td className="py-1.5 text-slate-400">{p.tier}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
