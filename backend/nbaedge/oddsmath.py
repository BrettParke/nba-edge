"""Pure helpers for American odds, probabilities, edges, and grading."""
from __future__ import annotations

from math import erfc, floor, sqrt
from statistics import median
from typing import Iterable


def implied_prob(american: float | None) -> float | None:
    if american is None or american == 0:
        return None
    return 100 / (american + 100) if american > 0 else -american / (-american + 100)


def to_american(prob: float) -> int:
    prob = min(max(prob, 1e-6), 1 - 1e-6)
    return round(-100 * prob / (1 - prob)) if prob >= 0.5 else round(100 * (1 - prob) / prob)


def no_vig(price_a: float | None, price_b: float | None) -> tuple[float, float] | None:
    pa, pb = implied_prob(price_a), implied_prob(price_b)
    if pa is None or pb is None:
        return None
    s = pa + pb
    return pa / s, pb / s


def target_price(model_prob: float, other_price: float | None, edge_pct: float) -> int | None:
    """American price at which model probability beats the market by edge_pct percentage points."""
    other = implied_prob(other_price)
    q = model_prob - edge_pct / 100
    if other is None or not 0 < q < 1:
        return None
    raw = q * other / (1 - q)
    return to_american(raw) if 0 < raw < 1 else None


def payout(american: float) -> float:
    return american / 100 if american > 0 else 100 / -american


def ev_pct(fair_prob: float, american: float) -> float:
    return 100 * (fair_prob * payout(american) - (1 - fair_prob))


def prob_edge_pct(model_prob: float, american: float | None, other_american: float | None = None) -> float | None:
    """Model win probability minus fair market win probability (in percentage points)."""
    if american is None:
        return None
    if other_american is not None:
        nv = no_vig(american, other_american)
        if nv is not None:
            return round(100 * (model_prob - nv[0]), 2)
    ip = implied_prob(american)
    return round(100 * (model_prob - ip), 2) if ip is not None else None


def win_prob_from_margin(margin_mean: float, margin_sd: float = 11.8) -> float:
    """Probability that home wins (margin > 0), excluding ties (NBA has OT)."""
    pos = erfc((0.5 - margin_mean) / (margin_sd * sqrt(2))) / 2
    neg = erfc((margin_mean + 0.5) / (margin_sd * sqrt(2))) / 2
    denom = pos + neg
    return pos / denom if denom > 0 else 0.5


def line_probabilities(mean: float, sd: float, line: float) -> tuple[float, float, float]:
    """Return (above, below, push) probabilities for integer score margin against line."""
    upper = floor(line) + 0.5
    lower = upper - 1 if line == floor(line) else upper
    above = erfc((upper - mean) / (sd * sqrt(2))) / 2
    below = erfc((mean - lower) / (sd * sqrt(2))) / 2
    push = max(0.0, 1 - above - below) if lower != upper else 0.0
    return above, below, push


def round_half(x: float) -> float:
    return round(x * 2) / 2


def grade_spread(margin: float, home_spread: float, side: str) -> str:
    """margin = home_score - away_score; home_spread is home's betting line (e.g. -4.5)."""
    m = margin + home_spread
    if m == 0:
        return "push"
    return "win" if (m > 0) == (side == "home") else "loss"


def grade_ml(margin: float, side: str) -> str:
    if margin == 0:
        return "push"
    return "win" if (margin > 0) == (side == "home") else "loss"


def _med(vals: Iterable[float | None]) -> float | None:
    v = [x for x in vals if x is not None]
    return float(median(v)) if v else None


def med_price(vals: Iterable[float | None]) -> float | None:
    p = _med(implied_prob(x) for x in vals if x is not None)
    return None if p is None else float(round(to_american(p)))


def summarize_bets(results: Iterable[str], price: float = -110) -> dict:
    w = l = p = 0
    for r in results:
        if r == "win":
            w += 1
        elif r == "loss":
            l += 1
        elif r == "push":
            p += 1
    n = w + l + p
    units = w * payout(price) - l
    return dict(
        bets=n, wins=w, losses=l, pushes=p,
        win_pct=round(100 * w / (w + l), 1) if (w + l) else None,
        units=round(units, 2),
        roi_pct=round(100 * units / n, 1) if n else None,
    )


def summarize_priced(results: Iterable[str], prices: Iterable[float]) -> dict:
    w = l = p = 0
    units = 0.0
    taken: list[float] = []
    for r, price in zip(results, prices):
        if r == "win":
            w += 1
            units += payout(price)
        elif r == "loss":
            l += 1
            units -= 1.0
        elif r == "push":
            p += 1
        else:
            continue
        taken.append(price)
    n = w + l + p
    return dict(
        bets=n, wins=w, losses=l, pushes=p,
        win_pct=round(100 * w / (w + l), 1) if (w + l) else None,
        units=round(units, 2),
        roi_pct=round(100 * units / n, 1) if n else None,
        median_price=med_price(taken),
    )
