"""
H-B1 evidence statistics (D7 protocol).

Turns settled journal records into the one honest sentence about H-B1:
"with n settled trades, here is the win rate, its Wilson 95% lower bound,
and whether that bound clears the breakeven line." Zero authority per D7:
this module gates no trades and changes no behavior — it only prevents the
operator from reading noise as edge.

Key fact (D7): for a token bought at entry price p, a win returns 1 - p per
share and a loss returns -p, so the breakeven win rate equals the entry
price itself. Entering at 0.98 requires winning 98% of the time just to
break even; a 20/20 streak does not clear that bar statistically.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

Z_95 = 1.96              # two-sided 95% normal quantile (D7, fixed)
MIN_SAMPLE = 30          # minimum matched settled trades for a verdict (D7)

VERDICT_INSUFFICIENT = "INSUFFICIENT"
VERDICT_PROVISIONAL_EDGE = "PROVISIONAL EDGE"
VERDICT_NO_EVIDENCE = "NO EVIDENCE OF EDGE YET"


def wilson_lower_bound(wins: int, n: int, z: float = Z_95) -> float | None:
    """
    Lower bound of the Wilson score interval for a proportion, or None when
    n == 0. Pure math; deterministic; no rounding applied here.
    """
    if n <= 0:
        return None
    if wins < 0 or wins > n:
        raise ValueError(f"wins={wins} out of range for n={n}")
    p_hat = wins / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = p_hat + z2 / (2.0 * n)
    spread = z * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * n * n)) / n)
    lower = (center - spread) / denom
    return max(0.0, min(1.0, lower))


def settled_trades(
    records: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Split journal records into (matched, unmatched) settled trades.

    A settled trade is an ``hb1_settlement`` record. It is *matched* when a
    preceding ``hb1_decision`` record with ``outcome == "filled"`` (the
    harness's entered vocabulary; "entered" tolerated) and the same
    ``token_id`` exists (first entry wins); that decision supplies the
    entry price used for the breakeven line. ``settle`` records emitted by
    the PaperEngine are ignored — they duplicate the same trade the watcher
    already recorded, and counting both would double the sample.
    """
    entry_price: dict[str, float] = {}
    for record in records:
        if (
            isinstance(record, dict)
            and record.get("type") == "hb1_decision"
            and record.get("outcome") in ("filled", "entered")
            and isinstance(record.get("token_id"), str)
        ):
            token_id = record["token_id"]
            if token_id not in entry_price:
                price = record.get("price")
                if isinstance(price, (int, float)) and 0.0 < float(price) < 1.0:
                    entry_price[token_id] = float(price)

    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict) or record.get("type") != "hb1_settlement":
            continue
        token_id = record.get("token_id")
        if isinstance(token_id, str) and token_id in entry_price:
            matched.append({**record, "entry_price": entry_price[token_id]})
        else:
            unmatched.append(dict(record))
    return matched, unmatched


def evidence_report(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """
    Full D7 evidence summary over journal records. Deterministic; see
    module docstring and DECISIONS.md D7 for the fixed protocol.
    """
    matched, unmatched = settled_trades(records)
    n = len(matched)
    wins = sum(1 for trade in matched if float(trade.get("outcome_price", 0.0)) >= 0.5)
    losses = n - wins
    pnls = [float(trade.get("pnl", 0.0)) for trade in matched] + [
        float(trade.get("pnl", 0.0)) for trade in unmatched
    ]
    total_pnl = round(sum(pnls), 6)
    win_pnls = [p for p in pnls if p > 0]
    loss_pnls = [p for p in pnls if p <= 0]

    lower = wilson_lower_bound(wins, n)
    breakeven: float | None = None
    if matched:
        breakeven = sum(t["entry_price"] for t in matched) / n

    if n < MIN_SAMPLE or lower is None or breakeven is None:
        verdict = VERDICT_INSUFFICIENT
    elif lower >= breakeven:
        verdict = VERDICT_PROVISIONAL_EDGE
    else:
        verdict = VERDICT_NO_EVIDENCE

    return {
        "settled": n,
        "matched": n,
        "unmatched": len(unmatched),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / n, 6) if n else None,
        "breakeven_win_rate": round(breakeven, 6) if breakeven is not None else None,
        "wilson_lower_95": round(lower, 6) if lower is not None else None,
        "margin_vs_breakeven": (
            round(lower - breakeven, 6) if lower is not None and breakeven is not None else None
        ),
        "total_pnl": total_pnl,
        "avg_win": round(sum(win_pnls) / len(win_pnls), 6) if win_pnls else None,
        "avg_loss": round(sum(loss_pnls) / len(loss_pnls), 6) if loss_pnls else None,
        "worst_loss": round(min(loss_pnls), 6) if loss_pnls else 0.0,
        "verdict": verdict,
    }


def markdown_report(report: dict[str, Any]) -> str:
    """
    Render the D7 evidence summary as markdown. The skew disclosure (worst
    loss vs average win) is mandatory per D7 rule 5.
    """
    lines = [
        "## H-B1 evidence (D7)",
        "",
        "| metric | value |",
        "|---|---|",
        f"| settled trades (matched) | {report['settled']} |",
        f"| wins / losses | {report['wins']} / {report['losses']} |",
    ]
    if report["win_rate"] is not None:
        lines.append(f"| win rate | {report['win_rate']:.4f} |")
    if report["breakeven_win_rate"] is not None:
        lines.append(
            f"| breakeven win rate (mean entry) | {report['breakeven_win_rate']:.4f} |"
        )
    if report["wilson_lower_95"] is not None:
        lines.append(f"| Wilson 95% lower bound | {report['wilson_lower_95']:.4f} |")
    if report["margin_vs_breakeven"] is not None:
        sign = "+" if report["margin_vs_breakeven"] >= 0 else ""
        lines.append(f"| margin vs breakeven | {sign}{report['margin_vs_breakeven']:.4f} |")
    lines.append(f"| realized PnL (all settled) | {report['total_pnl']:+.2f} |")
    if report["avg_win"] is not None:
        lines.append(f"| average win | {report['avg_win']:+.2f} |")
    if report["avg_loss"] is not None:
        lines.append(f"| average loss | {report['avg_loss']:+.2f} |")
    lines.append(f"| worst single loss | {report['worst_loss']:+.2f} |")
    if report["unmatched"]:
        lines.append(f"| unmatched settlements (PnL only) | {report['unmatched']} |")
    lines += [
        "",
        f"**Verdict: {report['verdict']}** (fixed thresholds per DECISIONS.md D7;",
        "zero authority — this line gates nothing, it only keeps the record honest).",
    ]
    if report["verdict"] == VERDICT_INSUFFICIENT:
        lines.append("")
        lines.append(
            f"Note: with {report['settled']} settled trades the Wilson bound cannot "
            f"clear a ~0.97+ breakeven line yet. A 20/20 streak is expected under "
            f"pure chance at these odds; D7 requires n ≥ {MIN_SAMPLE} before the "
            "comparison is even considered."
        )
    return "\n".join(lines) + "\n"
