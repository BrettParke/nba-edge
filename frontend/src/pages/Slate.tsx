import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { fetchJson, postRefresh } from "../api";
import { fmtMl, fmtPct, fmtSpread, fmtTime } from "../fmt";
import { LoggedPickBadges, type LoggedPick } from "../LoggedPickBadges";
import { Badge, Card } from "../ui";

interface TeamSide {
  abbr: string;
  name: string;
  logo?: string;
  record: string;
  power_score?: number;
  rest_days?: number;
  b2b: boolean;
  three_in_4: boolean;
}

interface SlateGame {
  game_id: string;
  game_date: string;
  tipoff_utc: string;
  status: string;
  home_score: number | null;
  away_score: number | null;
  logged_picks: LoggedPick[] | null;
  home: TeamSide;
  away: TeamSide;
  projection: {
    proj_margin: number;
    proj_spread_home: number;
    home_win_prob: number;
    away_win_prob: number;
    model_ml_home: number;
    model_ml_away: number;
  } | null;
  odds: {
    book: string;
    spread_home: number | null;
    ml_home: number | null;
    ml_away: number | null;
  } | null;
  edges: {
    spread_edge_home: number | null;
    home_ml_edge_pct: number | null;
    away_ml_edge_pct: number | null;
    spread_play: { side: string; team: string; line: number; edge: number } | null;
    ml_play: { side: string; team: string; price: number; model_ml: number; edge_pct: number } | null;
  };
}

interface SlateResponse {
  season: number;
  date: string;
  available_dates: string[];
  last_refresh: string | null;
  refresh_enabled?: boolean;
  refreshing?: boolean;
  plays_count: number;
  games: SlateGame[];
}

const slateDayLabels = ["Yesterday", "Today", "Tomorrow"];

export default function Slate() {
  const navigate = useNavigate();
  const [data, setData] = useState<SlateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const retry = useRef<number | undefined>(undefined);

  const load = (d?: string, quiet = false) => {
    window.clearTimeout(retry.current);
    if (!quiet) setLoading(true);
    const qs = d ? `?date=${encodeURIComponent(d)}` : "";
    fetchJson<SlateResponse>(`/api/slate${qs}`)
      .then((res) => {
        setData(res);
        // The server is still pulling fresh data; reload once it lands
        if (res.refreshing) retry.current = window.setTimeout(() => load(res.date, true), 10000);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    return () => window.clearTimeout(retry.current);
  }, []);

  const onRefresh = async () => {
    setRefreshing(true);
    try {
      await postRefresh();
      load(data?.date);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">NBA Daily Slate</h1>
          <p className="text-sm text-slate-400">
            Model vs FanDuel spreads and moneylines · {data ? `${data.plays_count} flagged plays` : "Loading..."}
            {data?.refreshing && " · Updating with the latest lines..."}
          </p>
        </div>
        {data?.refresh_enabled && (
          <button
            onClick={onRefresh}
            disabled={refreshing || loading}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            {refreshing ? "Refreshing..." : "Refresh Data"}
          </button>
        )}
      </div>

      {data && (
        <div role="group" aria-label="Slate date" className="flex flex-wrap gap-1.5">
          {data.available_dates.map((d, i) => (
            <button
              key={d}
              onClick={() => load(d)}
              aria-pressed={d === data.date}
              disabled={loading || refreshing}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition disabled:opacity-50 ${
                d === data.date
                  ? "bg-emerald-500 text-slate-950"
                  : "border border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700"
              }`}
            >
              {slateDayLabels[i]} <span className="font-normal">· {d}</span>
            </button>
          ))}
        </div>
      )}

      {loading && <div className="text-sm text-slate-400">Loading slate...</div>}

      {!loading && data && data.games.length === 0 && (
        <Card>
          <p className="text-sm text-slate-400">No NBA games scheduled for {data.date}.</p>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {data?.games.map((g) => {
          const sp = g.edges.spread_play;
          const ml = g.edges.ml_play;
          const loggedPicks = g.logged_picks;
          return (
            <div
              key={g.game_id}
              role="link"
              tabIndex={0}
              aria-label={`${g.away.name} at ${g.home.name} matchup`}
              onClick={() => navigate(`/game/${g.game_id}`)}
              onKeyDown={(e) => {
                if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
                  e.preventDefault();
                  navigate(`/game/${g.game_id}`);
                }
              }}
              className="block cursor-pointer rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500/60"
            >
              <Card className="h-full transition hover:border-slate-600">
                <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
                  <span>
                    {g.status === "final"
                      ? "Final"
                      : g.status === "live"
                      ? "Live"
                      : fmtTime(g.tipoff_utc)}
                  </span>
                  <div className="flex flex-wrap items-center justify-end gap-1.5">
                    {loggedPicks !== null && <LoggedPickBadges picks={loggedPicks} />}
                    {loggedPicks === null && sp && (
                      <Badge tone="emerald">
                        Spread: {sp.team} {fmtSpread(sp.line)} ({sp.edge.toFixed(1)} pts)
                      </Badge>
                    )}
                    {loggedPicks === null && ml && (
                      <Badge tone="blue">
                        ML: {ml.team} {fmtMl(ml.price)} ({fmtPct(ml.edge_pct)})
                      </Badge>
                    )}
                  </div>
                </div>

                <div className="space-y-2">
                  {[
                    { side: "away" as const, t: g.away, score: g.away_score },
                    { side: "home" as const, t: g.home, score: g.home_score },
                  ].map(({ side, t, score }) => {
                    const modelSp = g.projection
                      ? side === "home"
                        ? g.projection.proj_spread_home
                        : -g.projection.proj_spread_home
                      : null;
                    const fdSp = g.odds?.spread_home != null
                      ? side === "home"
                        ? g.odds.spread_home
                        : -g.odds.spread_home
                      : null;
                    const modelMl = g.projection
                      ? side === "home"
                        ? g.projection.model_ml_home
                        : g.projection.model_ml_away
                      : null;
                    const fdMl = g.odds
                      ? side === "home"
                        ? g.odds.ml_home
                        : g.odds.ml_away
                      : null;
                    const mlEdge = side === "home" ? g.edges.home_ml_edge_pct : g.edges.away_ml_edge_pct;

                    return (
                      <div
                        key={side}
                        className="grid grid-cols-12 items-center gap-2 rounded-lg bg-slate-950/60 px-3 py-2 text-sm"
                      >
                        <div className="col-span-5 flex items-center gap-2">
                          <Link
                            to={`/teams/${t.abbr}`}
                            onClick={(e) => e.stopPropagation()}
                            className="flex items-center gap-2 hover:text-emerald-300"
                          >
                            {t.logo && <img src={t.logo} alt={t.abbr} className="h-6 w-6 object-contain" />}
                            <div>
                              <div className="flex items-center gap-1.5 font-semibold text-white hover:text-emerald-300">
                                <span>{t.abbr}</span>
                                {t.b2b && <Badge tone="amber">B2B</Badge>}
                              </div>
                              <div className="text-xs text-slate-400">
                                {t.record}{t.power_score != null ? ` · Pwr ${t.power_score.toFixed(1)}` : ""}
                              </div>
                            </div>
                          </Link>
                        </div>

                        <div className="col-span-3 text-right">
                          <div className="text-[11px] text-slate-500">
                            Spread (Mod / {loggedPicks === null ? "FD" : "Latest"})
                          </div>
                          <div className="font-mono text-xs text-slate-200">
                            {fmtSpread(modelSp)} / {fmtSpread(fdSp)}
                          </div>
                        </div>

                        <div className="col-span-4 text-right">
                          {g.status === "final" ? (
                            <div className="text-lg font-bold text-white">{score}</div>
                          ) : (
                            <>
                              <div className="text-[11px] text-slate-500">
                                ML (Mod / {loggedPicks === null ? "FD" : "Latest"})
                              </div>
                              <div className="font-mono text-xs text-slate-200">
                                {fmtMl(modelMl)} / {fmtMl(fdMl)}
                                {mlEdge !== null && mlEdge >= 3 && (
                                  <span className="ml-1 text-emerald-400">({fmtPct(mlEdge)})</span>
                                )}
                              </div>
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Card>
            </div>
          );
        })}
      </div>
    </div>
  );
}
