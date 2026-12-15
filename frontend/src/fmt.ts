export function fmtSpread(val: number | null | undefined): string {
  if (val === null || val === undefined) return "—";
  if (val === 0) return "PK";
  return val > 0 ? `+${val.toFixed(1)}` : val.toFixed(1);
}

export function fmtMl(val: number | null | undefined): string {
  if (val === null || val === undefined) return "—";
  const r = Math.round(val);
  return r > 0 ? `+${r}` : `${r}`;
}

export function fmtPct(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined) return "—";
  return `${val >= 0 ? "+" : ""}${val.toFixed(digits)}%`;
}

export function fmtNum(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined) return "—";
  return val.toFixed(digits);
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  } catch {
    return "";
  }
}

export function scoreColor(score: number | null | undefined): string {
  if (score === null || score === undefined) return "bg-slate-800 text-slate-300";
  if (score >= 82) return "bg-emerald-500/25 text-emerald-300 border border-emerald-500/40";
  if (score >= 68) return "bg-green-500/20 text-green-300 border border-green-500/30";
  if (score >= 52) return "bg-slate-800 text-slate-200 border border-slate-700";
  if (score >= 38) return "bg-amber-500/15 text-amber-300 border border-amber-500/30";
  return "bg-rose-500/20 text-rose-300 border border-rose-500/30";
}
