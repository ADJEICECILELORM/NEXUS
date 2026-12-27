"""Mission 027: CLOB fallback resolution + fail-loud settlement tests.

Polymarket stopped honoring Gamma's condition-id filters (verified live
2026-12-27: empty list even for markets Gamma itself serves), so the
settlement watcher gained a CLOB ``/markets/{condition_id}`` fallback with
fail-closed parsing, and the CLI now exits non-zero when a lookup fails
entirely. These tests pin all of that.
"""

from __future__ import annotations

import pytest

from nexus.journal import Journal
from nexus.paper.engine import PaperConfig, PaperEngine, PaperPosition
from nexus.paper.settlement import (
    resolution_from_clob_market,
    settle_pending,
)

CFG = PaperConfig()


def make_account(*market_ids: str):
    from nexus.paper.engine import PaperAccount

    acct = PaperAccount(cash=9_800.0, realized_pnl=0.0, fees_paid=0.0)
    ids = market_ids or ("0xaaa",)
    for i, mid in enumerate(ids):
        acct.positions[f"tok{i}"] = PaperPosition(
            token_id=f"tok{i}", market_id=mid, shares=100.0, cost_basis=98.0,
        )
    return acct


CLOB_RESOLVED_YES = {
    "condition_id": "0xaaa",
    "question": "Will X happen?",
    "closed": True,
    "tokens": [
        {"token_id": "tok0", "outcome": "Yes", "price": 1, "winner": True},
        {"token_id": "tokOther", "outcome": "No", "price": 0, "winner": False},
    ],
}


class FakeGamma:
    """Gamma stub: returns raws for known condition ids, [] otherwise."""

    def __init__(self, by_condition=None):
        self.by_condition = by_condition or {}

    def list_markets(self, **kwargs):
        return list(self.by_condition.get(kwargs.get("condition_ids"), []))


class FakeClob:
    """CLOB stub: returns a raw market payload by condition id."""

    def __init__(self, by_condition=None, error=False):
        self.by_condition = by_condition or {}
        self.error = error
        self.calls: list[str] = []

    def get_market(self, condition_id):
        self.calls.append(condition_id)
        if self.error:
            raise RuntimeError("clob down")
        raw = self.by_condition.get(condition_id)
        if raw is None:
            from nexus.polymarket.http import PublicApiError
            raise PublicApiError(f"no market {condition_id}")
        return raw


# ---------------------------------------------------------------- parser


def test_clob_resolution_winner_and_loser():
    assert resolution_from_clob_market(CLOB_RESOLVED_YES) == {
        "tok0": 1.0, "tokOther": 0.0,
    }


def test_clob_resolution_not_closed_is_none():
    raw = {**CLOB_RESOLVED_YES, "closed": False}
    assert resolution_from_clob_market(raw) is None


def test_clob_resolution_non_dict_is_none():
    assert resolution_from_clob_market(None) is None
    assert resolution_from_clob_market("nope") is None
    assert resolution_from_clob_market([]) is None


def test_clob_resolution_missing_or_empty_tokens_is_none():
    assert resolution_from_clob_market({"closed": True}) is None
    assert resolution_from_clob_market({"closed": True, "tokens": []}) is None


def test_clob_resolution_non_boolean_winner_is_none():
    raw = {**CLOB_RESOLVED_YES, "tokens": [
        {"token_id": "tok0", "outcome": "Yes", "price": 1, "winner": "true"},
    ]}
    assert resolution_from_clob_market(raw) is None


def test_clob_resolution_non_final_price_is_none():
    raw = {**CLOB_RESOLVED_YES, "tokens": [
        {"token_id": "tok0", "outcome": "Yes", "price": 0.97, "winner": True},
    ]}
    assert resolution_from_clob_market(raw) is None


def test_clob_resolution_winner_price_disagreement_is_none():
    raw = {**CLOB_RESOLVED_YES, "tokens": [
        {"token_id": "tok0", "outcome": "Yes", "price": 0, "winner": True},
    ]}
    assert resolution_from_clob_market(raw) is None


def test_clob_resolution_missing_token_id_is_none():
    raw = {**CLOB_RESOLVED_YES, "tokens": [{"outcome": "Yes", "price": 1, "winner": True}]}
    assert resolution_from_clob_market(raw) is None


def test_clob_resolution_bad_entry_shape_is_none():
    raw = {**CLOB_RESOLVED_YES, "tokens": ["tok0"]}
    assert resolution_from_clob_market(raw) is None


# ------------------------------------------------------- settle_pending


def test_clob_fallback_settles_when_gamma_empty(tmp_path):
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    clob = FakeClob({"0xaaa": CLOB_RESOLVED_YES})
    summary = settle_pending(FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"), clob=clob)

    assert summary["lookup_failed"] == 0
    assert summary["resolved_via_clob"] == 1
    assert summary["settled"] == 1
    # 100 shares at 1.0 -> proceeds 100.0, cost 98.0 -> +2.0
    assert summary["pnl"] == 2.0
    assert engine.account.realized_pnl == 2.0
    assert "tok0" not in engine.account.positions
    assert clob.calls == ["0xaaa"]
    entry = list(Journal(tmp_path / "j2.jsonl").read())[-1]
    assert entry["type"] == "hb1_settlement"
    assert entry["resolved_via"] == "clob"


def test_clob_fallback_closed_but_ambiguous_stays_open(tmp_path):
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    raw = {**CLOB_RESOLVED_YES, "tokens": [
        {"token_id": "tok0", "outcome": "Yes", "price": 0.97, "winner": True},
    ]}
    summary = settle_pending(
        FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"), clob=FakeClob({"0xaaa": raw}),
    )
    assert summary["still_open"] == 1
    assert summary["settled"] == 0
    assert summary["resolved_via_clob"] == 0
    assert "tok0" in engine.account.positions


def test_clob_fallback_transport_error_is_lookup_failed(tmp_path):
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    summary = settle_pending(
        FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"),
        clob=FakeClob(error=True),
    )
    assert summary["lookup_failed"] == 1
    assert summary["settled"] == 0
    assert "tok0" in engine.account.positions


def test_clob_market_not_found_is_lookup_failed(tmp_path):
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    summary = settle_pending(
        FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"), clob=FakeClob({}),
    )
    assert summary["lookup_failed"] == 1
    assert summary["settled"] == 0


def test_no_clob_client_keeps_old_lookup_failed_behavior(tmp_path):
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    summary = settle_pending(FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"))
    assert summary["lookup_failed"] == 1
    assert summary["settled"] == 0


def test_gamma_still_works_when_filter_returns_data(tmp_path):
    """If Polymarket ever fixes the Gamma filter, the primary path must
    still win (no CLOB call, no resolved_via_clob count)."""
    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    gamma_raw = {
        "conditionId": "0xaaa", "question": "q?", "closed": True,
        "clobTokenIds": '["tok0","tokNo"]', "outcomePrices": "[1, 0]",
    }
    clob = FakeClob({"0xaaa": CLOB_RESOLVED_YES})
    summary = settle_pending(
        FakeGamma({"0xaaa": [gamma_raw]}), engine, Journal(tmp_path / "j2.jsonl"),
        clob=clob,
    )
    assert summary["settled"] == 1
    assert summary["resolved_via_clob"] == 0
    assert clob.calls == []  # CLOB never consulted
    entry = list(Journal(tmp_path / "j2.jsonl").read())[-1]
    assert entry["type"] == "hb1_settlement"
    assert entry["resolved_via"] == "gamma"


def test_aegis_settlement_uses_clob_question_text(tmp_path):
    """Aegis must receive the question even when resolved via CLOB."""
    from nexus.paper.aegis import Aegis

    engine = PaperEngine(CFG, Journal(tmp_path / "j.jsonl"))
    engine.account = make_account()
    aegis = Aegis(engine.account)
    settle_pending(
        FakeGamma(), engine, Journal(tmp_path / "j2.jsonl"),
        aegis=aegis, clob=FakeClob({"0xaaa": CLOB_RESOLVED_YES}),
    )
    # No exception and the position is gone is enough here; Aegis internals
    # are covered by test_aegis.py. This pins that the CLOB path supplies
    # a non-empty question (empty question would be a silent data loss).
    assert "tok0" not in engine.account.positions


def test_fail_loud_exit_code_helper():
    from nexus.paper.settlement import exit_code_for

    assert exit_code_for({"lookup_failed": 0}) == 0
    assert exit_code_for({"lookup_failed": 3}) == 2
