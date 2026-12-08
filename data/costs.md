# H-B1 zone: measured executable costs

Source: decision-time book snapshots from the paper harness journal
(`nexus.paper.hb1_harness`). Costs the D2 backtest assumed vs. costs
the market actually quotes. Updated as the harness accumulates days.

D2 assumed half-spread: **0.002** (pre-registered).

## Overall

| metric | n | min | median | mean | max |
|---|---|---|---|---|---|
| half-spread | 24 | 0.0005 | 0.0045 | 0.008479 | 0.0235 |
| $100 slippage | 24 | 0.0005 | 0.005522 | 0.009491 | 0.0235 |
| ask depth (USD) | 24 | 203.37 | 1411.54 | 10912.61 | 88944.27 |

Decisions: 24 | entered: 14 | rejected: 3

## By day

| day | decisions | median half-spread | median $100 slip | median depth |
|---|---|---|---|---|
| 2026-11-27 | 1 | 0.0215 | 0.0215 | 13024.69 |
| 2026-11-28 | 6 | 0.018 | 0.018 | 1411.54 |
| 2026-12-01 | 13 | 0.0015 | 0.002077 | 1121.84 |
| 2026-12-08 | 4 | 0.011 | 0.01225 | 1328.91 |

Median half-spread is **2.2x** the D2 assumption. If this persists as n grows, a labeled D-amendment re-grades F3 at measured costs per the D4/D5 pattern - no claims move until then.

