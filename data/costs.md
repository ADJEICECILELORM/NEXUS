# H-B1 zone: measured executable costs

Source: decision-time book snapshots from the paper harness journal
(`nexus.paper.hb1_harness`). Costs the D2 backtest assumed vs. costs
the market actually quotes. Updated as the harness accumulates days.

D2 assumed half-spread: **0.002** (pre-registered).

## Overall

| metric | n | min | median | mean | max |
|---|---|---|---|---|---|
| half-spread | 105 | 0.0005 | 0.01 | 0.009214 | 0.0235 |
| $100 slippage | 99 | 0.0005 | 0.01164 | 0.010117 | 0.02705 |
| ask depth (USD) | 105 | 0.93 | 2821.31 | 12694.643333 | 132323.26 |

Decisions: 105 | entered: 20 | rejected: 3

## By day

| day | decisions | median half-spread | median $100 slip | median depth |
|---|---|---|---|---|
| 2026-11-27 | 1 | 0.0215 | 0.0215 | 13024.69 |
| 2026-11-28 | 6 | 0.018 | 0.018 | 1411.54 |
| 2026-12-01 | 13 | 0.0015 | 0.002077 | 1121.84 |
| 2026-12-08 | 4 | 0.011 | 0.01225 | 1328.91 |
| 2026-12-10 | 37 | 0.005 | 0.008484 | 3826.56 |
| 2026-12-11 | 41 | 0.013 | 0.0131 | 2805.19 |
| 2026-12-14 | 3 | 0.0055 | 0.0055 | 1372.34 |

Median half-spread is **5.0x** the D2 assumption. If this persists as n grows, a labeled D-amendment re-grades F3 at measured costs per the D4/D5 pattern - no claims move until then.

