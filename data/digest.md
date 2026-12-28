# NEXUS daily digest — 2026-12-28 23:11 UTC

Descriptive summary of the paper record. Places no orders, gates nothing.

## Account

| metric | value |
|---|---|
| cash | 10027.16 |
| open positions | 0 |
| deployed (cost basis) | 0.00 |
| realized PnL | +27.16 |
| fees paid | 1.43 |
| paper equity (cash + deployed) | 10027.16 |

## Last 24h decisions

- filled (paper-entered): **0**
- rejected (filters): 0
- aegis-blocked: 0
- other: 0

## H-B1 evidence (D7)

| metric | value |
|---|---|
| settled trades (matched) | 20 |
| wins / losses | 20 / 0 |
| win rate | 1.0000 |
| breakeven win rate (mean entry) | 0.9842 |
| Wilson 95% lower bound | 0.9014 |
| margin vs breakeven | -0.0828 |
| realized PnL (all settled) | +27.16 |
| average win | +1.36 |
| worst single loss | +0.00 |

**Verdict: INSUFFICIENT** (fixed thresholds per DECISIONS.md D7;
zero authority — this line gates nothing, it only keeps the record honest).

Note: with 20 settled trades the Wilson bound cannot clear a ~0.97+ breakeven line yet. A 20/20 streak is expected under pure chance at these odds; D7 requires n ≥ 30 before the comparison is even considered.

## ORACLE (D6)

# ORACLE scorecard (D6)

Unanchored LLM forecasts vs market midpoints, paired Brier on settled
markets (last forecast per market). Zero authority per D1/D6.

| set | n | Brier LLM | Brier market | mean diff | 95% CI | verdict |
|---|---|---|---|---|---|---|
| overall | 0 | - | - | - | - | INSUFFICIENT (n < 100) |
| non-sports | 0 | - | - | - | - | INSUFFICIENT (n < 100) |

Sports settled markets (report only): 0
