import { fmtMl, fmtSpread } from "./fmt";
import { Badge } from "./ui";

export interface LoggedPick {
  id: number;
  market: "spread" | "ml";
  team: string;
  line: number | null;
  price: number;
}

export function LoggedPickBadges({ picks }: { picks: LoggedPick[] }) {
  if (picks.length === 0) return <span className="text-xs text-slate-400">No logged picks</span>;

  return picks.map((pick) => (
    <Badge key={pick.id} tone={pick.market === "spread" ? "emerald" : "blue"}>
      {pick.market === "spread"
        ? `Logged Spread: ${pick.team} ${fmtSpread(pick.line)} (${fmtMl(pick.price)})`
        : `Logged ML: ${pick.team} ${fmtMl(pick.price)}`}
    </Badge>
  ));
}
