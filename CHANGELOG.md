# Changelog

All notable changes to NEXUS. Dates are UTC.

## 0.14 — Evidence report (D7) + daily digest (2026-12-27, Mission 028)

- **D7 pre-registered** in docs/DECISIONS.md BEFORE any verdict: H-B1
  evidence protocol — breakeven win rate = mean entry price (entry 0.98
  requires winning 98% of the time), Wilson 95% lower bound (z = 1.96),
  fixed verdicts only: INSUFFICIENT (n < 30) / PROVISIONAL EDGE (lower
  bound >= breakeven) / NO EVIDENCE OF EDGE YET. Skew disclosure mandatory
  (worst loss vs average win). Zero authority — descriptive monitoring.
- `nexus/paper/evidence.py`: settled-trade extraction (matches
  `hb1_settlement` to its originating `filled` decision; engine `settle`
  duplicates ignored), Wilson bound, verdict, markdown rendering.
- `nexus/paper/digest.py`: one-page daily newspaper (account, last-24h
  decision counts, D7 evidence, ORACLE status) written to
  `data/digest.md`; wired into hb1-daily and committed to the state branch.
- Live verification on the real journal: 20/20 wins at mean entry 0.9842 →
  Wilson lower bound 0.9014, margin −8.3% → **INSUFFICIENT**. The streak is
  formally not evidence, exactly as D7 intends.
- Tests: **129 passing** (18 new).

## 0.13 — Settlement repair: CLOB fallback + fail-loud (2026-12-27, Mission 027)

- **Defect found and fixed**: the settlement watcher had never settled a
  single position. Polymarket stopped honoring Gamma's condition-id filters
  (`/markets?condition_ids=...` returns an empty list even for markets Gamma
  itself serves - verified live 2026-12-27), and the watcher swallowed the
  empty lookups: every daily run stayed green with `lookup_failed: 20` and
  `realized_pnl: 0.0` while positions expired uncredited.
- `nexus/polymarket/clob.py`: new `ClobPublicClient.get_market(condition_id)`
  - exact read-only lookup by the stored condition id. Verified live against
    held positions: the endpoint accepts them verbatim and returns per-token
    `winner` flags on resolution.
- `nexus/paper/settlement.py`: new `resolution_from_clob_market()` (fail-closed:
  requires `closed: True`, boolean `winner`, final 1.0/0.0 prices consistent
  with the winner flags; anything ambiguous stays open). `settle_pending()`
  tries Gamma first (unchanged), falls back to CLOB when Gamma yields nothing,
  and records `resolved_via` (`gamma`|`clob`) in each `hb1_settlement` journal
  entry plus a `resolved_via_clob` summary count.
- **Fail loud (the real fix)**: `main()` now exits 2 when `lookup_failed > 0`
  (after saving progress) - a settlement gap is a red Actions run, never a
  silent green one again.
- Live verification on a copy of the real state: 20/20 held positions resolved
  via CLOB, 20/20 settled, **realized pnl +$27.16** (20 wins, 0 losses, all at
  final price 1.0) - NEXUS's first settled evidence for H-B1.
- Tests: **111 passing** (17 new in `tests/test_settlement_clob.py`).

## 0.12 — ORACLE goes free-tier (2026-11-28)

- ORACLE no longer requires a paid key. `nexus/oracle/llm.py` gains a Gemini
  client (Google AI Studio free tier, no credit card) and a generic
  OpenAI-compatible client (Groq / OpenRouter free models / Ollama).
- `llm_from_env()` auto-selects by whichever key exists (Anthropic > Gemini >
  OpenAI-compatible); `ORACLE_MODEL` overrides, model string recorded per
  forecast; provider/model switch = new phase, scores never pool (D6 note
  added to DECISIONS, labeled).
- Workflow passes GEMINI_API_KEY / OPENAI_API_KEY / OPENAI_BASE_URL /
  ORACLE_MODEL secrets; still silently skips when no key is present.
- Tests: **83 passing**.

## 0.11 — ORACLE scorecard (2026-11-28)

- **D6 pre-registered** in `docs/DECISIONS.md` BEFORE any forecast: unanchored
  LLM P(YES) on the same daily window as the H-B1 harness, market midpoint as
  baseline, paired Brier on settled markets (last forecast per market),
  PASS = n>=100 AND mean diff < 0 AND bootstrap 95% CI of the diff entirely
  below 0 (overall + non-sports split). Zero authority during measurement.
- `nexus/oracle/llm.py`: stdlib Anthropic Messages client (retry on 429/5xx,
  hard fail 4xx), strict `PROBABILITY:` parsing (explicit % sign tolerated,
  out-of-range = error), deterministic FakeLlm for tests.
- `nexus/oracle/scorecard.py`: forecast pass (same D2 window, one forecast per
  market per UTC day, <=30/day cost guard, market midpoint captured at
  forecast time), settlement scoring (reuses `resolution_from_market`,
  idempotent via already-scored set), D6 verdict + bootstrap CI (seeded),
  markdown report. CLI: `python -m nexus.oracle.scorecard
  forecast|score|report`.
- Wired into `hb1_daily.yml`: forecast + score + report steps run daily;
  the forecast step silently skips while `ANTHROPIC_API_KEY` repo secret is
  absent, so nothing else is blocked on the key.
- Tests: **80 passing** (16 new ORACLE tests).

## 0.10 — AEGIS rebuild (2026-11-27)

- `nexus/paper/aegis.py`: event-driven risk governor, rebuilt from scratch
  per D1 and the V2_AUDIT defect list. Fixes every recorded v2 defect:
  checks attach to real ledger events (fills/settlements, not submission
  intents); the caller passes the market question so correlated-theme
  exposure actually buckets (v2's silent bypass); the daily loss bucket is
  UTC; the kill switch + daily PnL + per-token theme exposure persist to
  disk across runs; settlement releases exactly the settled token's
  committed exposure.
- Mechanical checks, in order: kill switch → non-positive size → position
  cap ($200 per F4) → max open positions → theme cap (15% of bankroll) →
  daily realized loss (−10% bankroll kills the day).
- Word-boundary keyword matching for themes (substring matching misfired:
  "something" contains "eth").
- Wired into the harness (pre-trade gate + fill ingestion) and the
  settlement watcher (settlement ingestion + kill evaluation); both
  persist AEGIS state daily.
- Tests: **64 passing** (10 new AEGIS tests).

## 0.9 — Settlement watcher + daily runner (2026-11-27)

- `nexus/paper/settlement.py`: resolves open paper positions — looks up
  each position's market on Gamma by condition_id, and when the market is
  closed with final 1/0 outcome prices, settles through
  `PaperEngine.settle()` and journals an `hb1_settlement` record. Closed-
  without-final-prices and lookup failures keep the position open (safe).
- `nexus/paper/state.py`: account persistence (`save_account`/
  `load_account`) so the paper book survives across daily runs.
- `.github/workflows/hb1_daily.yml`: daily chain at 13:00 UTC — settle,
  then harness scan, then commit journal + account to the `hb1-paper`
  state branch. Also triggers on main pushes (App tokens cannot call
  workflow_dispatch). 30-day paper record starts now.
- `nexus/paper/cost_report.py`: aggregates the harness's decision-time
  book snapshots (half-spread, $100 slippage, ask depth) into JSON or a
  markdown report; wired into the daily chain (`data/costs.md`). This is
  the accumulating measured-cost dataset for the zone — if the ~10x gap
  vs the D2 assumption persists, a labeled D-amendment re-grades F3 at
  measured costs (D4/D5 pattern).
- `docs/RESEARCH.md`: second-pass landscape survey (2026-11-27) —
  polybot, poly-maker (maker math to bank for MIDAS), skharchikov
  ensemble, PMXT; practitioner post-mortems confirm F1/F4; gap analysis
  (nobody publishes pre-registered results or executable-cost data).
- Tests: **54 passing**.

## 0.8 — H-B1 paper harness + v2 audit (2026-11-27)

- `nexus/paper/hb1_harness.py`: daily pass that scans open binary markets
  inside the D2 lag window (7d ± 1d, targeted via keyset `end_date_min/max`
  + `order=endDate`), takes decision-time book snapshots for both tokens,
  and paper-enters any token with book midpoint ≥ 0.97 through the
  PaperEngine ($200 cap per F4). Every decision — entered or rejected — is
  journaled with half-spread, ask depth, and $100 slippage.
- **First live pass (2026-11-27 13:16 UTC)**: 300 markets scanned, 164 in
  window, 4 candidates found and paper-entered (crypto price markets ending
  Dec 3). First cost datapoints: half-spreads 0.0195–0.0225 — ~10× the D2
  assumed 0.002 and ~2.5× F4's top-volume median. Small markets are thin;
  the harness will accumulate the real cost distribution.
- **HTTP layer fix**: Cloudflare now blocks the default Python-urllib
  User-Agent on clob.polymarket.com (403 error 1010, verified live). A
  browser-like UA is sent by default; verified 200 with book payloads.
- `docs/V2_AUDIT.md`: line-level triage of `nexus_v2_final.zip` (operator
  uploaded it to `ADJEICECILELORM/nexus-zip`). All 5 external-audit claims
  confirmed (dead market-data wiring, ZEUS records unfilled orders, AEGIS
  close/kill path never called, WATCHDOG never restarts, security holes)
  plus 6 new defects. Verdicts: keep roles ORACLE/MIDAS/AEGIS + HERALD as
  signal feed; rebuild bodies; kill ARGUS/LINK/MACRO/GA/deploy/wallets.
- Full rebuild of the codebase pushed to GitHub after the sandbox wipe
  (commits 9deb7af..4719276); CI green, 37 tests. 44 tests now.

## 0.7 — Paper engine (2026-11-26)

- `nexus/paper/engine.py`: `PaperEngine` with `PaperConfig` (starting cash
  10,000, taker fee 0.05, min order $5, per-position cap $200 per F4's
  size-limited verdict), `PaperPosition`, `PaperFill`, `PaperAccount`.
- `buy()` walks the book via `fill_from_book` and rejects with explicit codes:
  `below_min_order`, `position_cap`, `no_liquidity`, `insufficient_book_depth`,
  `insufficient_cash`. `sell()` uses proportional cost-basis accounting.
  `settle()` resolves at 1.0/0.0 with no fee. `unrealized()`/`equity()` mark
  against supplied books.
- Paper-only: no network access anywhere in the module. Every fill, rejection,
  and settlement is journaled.
- Tests: **37 passing** (6 new paper tests).

## 0.6 — Dormant tail measurement (2026-11-26)

- `nexus/research/dormant.py`: H-A2 classifier (dead / one-sided / dormant /
  live) with $500 depth check, event-level scanning, aggregate + markdown
  report, CLI (`--max-events --sleep --out`).
- **FINDINGS F5**: 87.5% of 1,009 long-tail outcome books lack a live
  two-sided state; dormant median spread 0.003, bid depth $19 vs ask depth
  $257k. Parked with no claims — the maker zone exists but is thin.

## 0.5 — Capacity measurement (2026-11-26)

- `nexus/research/capacity.py`: D4/D5 snapshot tooling — candidate sampling,
  dual-book snapshots (half-spread, $100/$500 slippage via `fill_from_book`,
  USD depth), aggregate + report, CLI.
- `fill_from_book` extracted from `ClobPublicClient.estimate_fill` into a pure
  shared function used by both the live estimator and the paper broker.
- **FINDINGS F4**: measured median half-spread 0.00825 = 4.1× the D2
  assumption → F3's PASS suspended per D4 and **re-graded with the measured
  cost → PASS again** (n=57, mean +0.00840, Wilson lo +0.00690). Viability is
  size-limited.

## 0.4 — Keyset fix + H-B1 OOS PASS (2026-11-26)

- **Bug fix**: `GammaClient.markets_keyset` sent the cursor as `cursor`; the
  keyset endpoint requires **`after_cursor`** (offset is rejected with 422;
  `cursor` was silently ignored, producing 100% page overlap). Fixed, with a
  regression test (`test_markets_keyset_uses_after_cursor`).
- D3 power extension executed: 6,000 markets collected, backfill for both
  outcome tokens.
- **FINDINGS F3**: H-B1 OOS **PASS** at lag=7d — n=131, mean +0.00763/share,
  0 flips, Wilson lower bound +0.00641.
- Tests: 31 passing.

## 0.3 — Calibration (2026-11-26)

- `nexus/research/calibration.py`: lag × band calibration cells with Wilson
  CIs, staleness filter (3d), decided-market flip analysis at p ≥ 0.97, Brier
  score, CLI.
- **FINDINGS F2**: market Brier 0.0882; calibrated in 31/35 cells; 0/420
  decided-market flips at ≥7d lag; flips concentrate at ≤3d.
- `nexus/research/backfill.py`: per-token history fetch from Data API v2
  (interval=max), skip-if-present, `--force` override, commit every 25 tokens.
- Tests: 30 passing.

## 0.2 — Phase 1 kickoff (2026-11-25)

- `nexus/research/store.py`: SQLite research store (schema v1:
  `resolved_markets`, `price_points`), idempotent upserts, `all_token_ids`
  covers both outcome tokens with winner flags.
- `nexus/research/collect.py`: resolved-market collector with winner index
  (exact ≥0.999 price rule).
- `nexus/research/negrisk.py`: negRisk event-edge scanner (long_gap /
  short_gap, ≥3 priced books), CLI + markdown report.
- `nexus/research/dataapi.py`: Data API v2 client (`/v2/prices-history`).
- **FINDINGS F1**: static negRisk arb **KILLED** — all 9 complete events
  negative in both directions at top-of-book. Secondary signal: dormant
  long-tail books → H-A2.
- **FINDINGS F0**: API ground-truth notes (gamma keyset/cursor semantics, gzip
  requirements, CLOB endpoints, fee model).

## 0.1 — Foundation (2026-11-25)

- Project skeleton: `nexus` package, stdlib-only HTTP layer
  (`nexus/polymarket/http.py` with gzip + retry/backoff), Gamma client
  (`Market` dataclass with tolerant double-encoded-JSON normalization, offset
  iterator + keyset endpoint), CLOB public client (`Book`, midpoint, price),
  append-only JSONL `Journal`.
- Docs: README, ARCHITECTURE, ROADMAP, RESEARCH (verified API surface +
  7-project landscape survey), DECISIONS (D1–D3), FINDINGS (F0–F2).
- CI: GitHub Actions workflow (Python 3.12, pytest).
