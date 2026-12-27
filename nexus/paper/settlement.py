"""
Settlement watcher for the H-B1 paper harness.

Daily job: resolve every open paper position's market and settle it in the
PaperEngine at its true outcome (1.0/0.0). Two resolution sources, tried in
order and both read-only:

1. Gamma ``/markets?condition_ids=...`` (original path; Polymarket stopped
   honoring the condition-id filters around 2026-12, returning an empty
   list even for markets it serves elsewhere - verified live 2026-12-27).
2. CLOB ``/markets/{condition_id}`` - exact lookup by the stored condition
   id, with per-token ``winner`` flags. The stored ``market_id`` is accepted
   by this endpoint verbatim (verified live 2026-12-27 against held
   positions). This is the fallback that actually resolves today.

A market only settles when the source unambiguously says it is closed with
final 1.0/0.0 outcomes; anything ambiguous stays open (fail-closed). When a
position's market cannot be looked up at all, the summary counts it in
``lookup_failed`` and the CLI exits non-zero - a settlement gap must be a
loud red run, never a silent green one (Mission 027).

Paper only. No orders are ever placed.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

from nexus.journal import Journal
from nexus.polymarket.clob import ClobPublicClient
from nexus.polymarket.gamma import GammaClient, Market
from nexus.paper.aegis import Aegis
from nexus.paper.engine import PaperEngine
from nexus.paper.state import save_account

WIN_THRESHOLD = 0.999     # final winner price (matches winner_index in research)
LOSE_THRESHOLD = 0.001    # final loser price


def resolution_from_clob_market(raw: Any) -> Optional[dict[str, float]]:
    """
    Final outcome map {token_id: 1.0 | 0.0} from a CLOB ``/markets/{id}``
    payload, or None unless the market is unambiguously resolved.

    Fail-closed rules: payload must be a mapping with ``closed: True``; the
    ``tokens`` list must be non-empty; every token needs a boolean ``winner``
    and a final price consistent with it (1.0 iff winner). Any violation -
    missing fields, non-boolean winner, non-final price, winner/price
    disagreement - returns None and the position stays open.
    """
    if not isinstance(raw, dict) or raw.get("closed") is not True:
        return None
    tokens = raw.get("tokens")
    if not isinstance(tokens, list) or not tokens:
        return None
    out: dict[str, float] = {}
    for entry in tokens:
        if not isinstance(entry, dict):
            return None
        token_id = entry.get("token_id")
        winner = entry.get("winner")
        price = entry.get("price")
        if not isinstance(token_id, str) or not token_id:
            return None
        if not isinstance(winner, bool) or not isinstance(price, (int, float)):
            return None
        if winner and price >= WIN_THRESHOLD:
            out[token_id] = 1.0
        elif not winner and price <= LOSE_THRESHOLD:
            out[token_id] = 0.0
        else:
            return None  # closed but final prices disagree with winner flags
    return out


def resolution_from_market(market: Market) -> Optional[dict[str, float]]:
    """
    Final outcome map {token_id: 1.0 | 0.0} for a resolved binary market,
    or None if the market is not closed / prices are not final.
    """
    if not market.closed:
        return None
    prices = market.outcome_prices
    tokens = market.clob_token_ids
    if len(prices) < 2 or len(tokens) < 2:
        return None
    out: dict[str, float] = {}
    for token, price in zip(tokens, prices):
        if price is None:
            return None
        if price >= WIN_THRESHOLD:
            out[token] = 1.0
        elif price <= LOSE_THRESHOLD:
            out[token] = 0.0
        else:
            return None  # unresolved / non-binary final prices
    return out


def settle_pending(
    gamma: GammaClient,
    engine: PaperEngine,
    journal: Journal,
    *,
    aegis: Aegis | None = None,
    clob: Any | None = None,
) -> dict:
    """
    Settle every open position whose market has resolved. Positions sharing
    a market are looked up once. Resolution tries Gamma first; when Gamma
    yields nothing (its condition-id filters no longer match anything), the
    CLOB exact lookup is used as fallback when a ``clob`` client is given.
    Returns a summary dict; ``lookup_failed`` counts markets neither source
    could fetch, and ``resolved_via_clob`` counts CLOB fallback resolutions.
    """
    positions = dict(engine.account.positions)
    by_market: dict[str, list[str]] = {}
    for token_id, pos in positions.items():
        by_market.setdefault(pos.market_id, []).append(token_id)

    summary: dict = {
        "open_positions": len(positions),
        "markets_checked": 0,
        "still_open": 0,
        "lookup_failed": 0,
        "resolved_via_clob": 0,
        "settled": 0,
        "pnl": 0.0,
    }

    for market_id, token_ids in by_market.items():
        summary["markets_checked"] += 1
        source = "gamma"
        outcomes: Optional[dict[str, float]] = None
        question: str = ""
        try:
            raws = gamma.list_markets(condition_ids=market_id, limit=5)
        except Exception:
            raws = []
        if raws:
            market = Market.from_raw(raws[0])
            question = str(market.question or "")
            outcomes = resolution_from_market(market)
            if outcomes is None:
                # Gamma saw the market but it is not unambiguously resolved.
                summary["still_open"] += 1
                continue
        elif clob is not None:
            # Gamma yielded nothing (dead filter or transport error): exact
            # CLOB lookup by the stored condition id.
            try:
                raw = clob.get_market(market_id)
            except Exception:
                raw = None
            if raw is None:
                summary["lookup_failed"] += 1
                continue
            question = str(raw.get("question") or "")
            source = "clob"
            outcomes = resolution_from_clob_market(raw)
            if outcomes is None:
                # CLOB saw the market but it is not unambiguously resolved.
                summary["still_open"] += 1
                continue
            summary["resolved_via_clob"] += 1
        else:
            summary["lookup_failed"] += 1
            continue
        for token_id in token_ids:
            price = outcomes.get(token_id)
            if price is None:
                continue
            delta = engine.settle(token_id, price)
            summary["settled"] += 1
            summary["pnl"] += delta
            if aegis is not None:
                aegis.apply_settlement(token_id, question, delta)
            journal.append({
                "type": "hb1_settlement",
                "market_id": market_id,
                "token_id": token_id,
                "outcome_price": price,
                "pnl": round(delta, 6),
                "resolved_via": source,
            })

    summary["pnl"] = round(summary["pnl"], 6)
    summary["cash"] = round(engine.account.cash, 2)
    summary["realized_pnl"] = round(engine.account.realized_pnl, 6)
    return summary


def exit_code_for(summary: dict) -> int:
    """
    Process exit code for a settlement summary. 0 = nothing to escalate;
    2 = at least one market could not be looked up by any source, meaning
    the resolution pipeline itself is broken (unresolved-but-seen markets
    are normal and return 0). Fail loud, per Mission 027.
    """
    return 2 if summary.get("lookup_failed", 0) > 0 else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="H-B1 settlement watcher")
    parser.add_argument("--account", default="data/hb1_account.json")
    parser.add_argument("--journal", default="data/hb1_paper.jsonl")
    parser.add_argument("--aegis", default="data/hb1_aegis.json")
    args = parser.parse_args()

    from nexus.paper.engine import PaperConfig
    from nexus.paper.state import load_account

    journal = Journal(args.journal)
    cfg = PaperConfig()
    engine = PaperEngine(cfg, journal)
    engine.account = load_account(args.account, cfg)
    aegis = Aegis.load(engine.account, args.aegis, journal=journal)

    summary = settle_pending(
        GammaClient(), engine, journal, aegis=aegis, clob=ClobPublicClient(),
    )
    save_account(engine.account, args.account)
    aegis.save(args.aegis)
    print(json.dumps(summary, indent=1))
    # Fail loud (Mission 027): a market that cannot be looked up at all is a
    # broken resolution source, not a normal empty day. Progress made this
    # run is already saved above; the non-zero exit turns the daily run red
    # so the gap is visible in Actions instead of hiding behind a green check.
    code = exit_code_for(summary)
    if code != 0:
        sys.exit(code)


if __name__ == "__main__":
    main()
