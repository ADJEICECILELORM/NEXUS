"""Adversarial bug-hunt tests (2026-11-28 full sweep).

Each test targets a specific way the live chains could silently misbehave.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from nexus.journal import Journal
from nexus.oracle import scorecard
from nexus.oracle.llm import FakeLlm, LlmError
from nexus.oracle.scorecard import llm_from_env
from nexus.paper.aegis import Aegis, AegisConfig, AegisState
from nexus.paper.engine import PaperConfig, PaperEngine
from nexus.paper.state import load_account, save_account
from nexus.polymarket.clob import Book, BookLevel
from nexus.polymarket.gamma import Market

NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)


def _book(yes_ask=0.97, yes_bid=0.95, yes_ask_size=1_000.0, yes_bid_size=1_000.0,
          token_id="t"):
    return Book(
        token_id=token_id,
        bids=[BookLevel(price=yes_bid, size=yes_bid_size)],
        asks=[BookLevel(price=yes_ask, size=yes_ask_size)],
    )


# ---------------------------------------------------------------- engine


def test_buy_rejects_when_cash_insufficient():
    eng = PaperEngine(PaperConfig(starting_cash=10.0))
    fill = eng.buy("t", "m", 200.0, _book())
    assert fill is None
    assert eng.account.cash == 10.0


def test_sell_rejects_non_positive_shares():
    eng = PaperEngine()
    eng.buy("t", "m", 100.0, _book())
    assert eng.sell("t", 0.0, _book()) is None
    assert eng.sell("t", -5.0, _book()) is None
    # nothing was sold: position intact
    assert eng.account.positions["t"].shares > 0


def test_settle_unknown_token_is_noop():
    eng = PaperEngine()
    assert eng.settle("missing", 1.0) == 0.0
    assert eng.account.cash == eng.cfg.starting_cash


def test_buy_twice_within_cap_accumulates_position():
    eng = PaperEngine()
    f1 = eng.buy("t", "m", 100.0, _book())
    f2 = eng.buy("t", "m", 90.0, _book())
    assert f1 is not None and f2 is not None
    # third buy would exceed the 200 cap
    assert eng.buy("t", "m", 20.0, _book()) is None


# ---------------------------------------------------------------- aegis


def test_aegis_kill_persists_across_save_load_and_blocks_new_day():
    eng = PaperEngine()
    aegis = Aegis(eng.account, AegisConfig(), AegisState(), None)
    aegis.state.killed = True
    aegis.state.kill_reason = "test"
    aegis.state.day = "2020-01-01"
    aegis.save("/tmp/bh_aegis.json")
    aegis2 = Aegis.load(eng.account, "/tmp/bh_aegis.json", AegisConfig(), None)
    # a new day must NOT silently revive a killed governor
    ok, reason = aegis2.pre_trade_check("t", 100.0, "Will X?", now=NOW)
    assert not ok and reason == "kill_switch_active"


def test_aegis_day_rollover_resets_daily_pnl_but_not_kill():
    eng = PaperEngine()
    st = AegisState(day="2026-11-27", day_realized_pnl=-50.0)
    aegis = Aegis(eng.account, AegisConfig(), st, None)
    ok, _ = aegis.pre_trade_check("t", 100.0, "Will X?",
                                  now=datetime(2026, 11, 28, 1, 0, tzinfo=timezone.utc))
    assert ok
    assert aegis.state.day == "2026-11-28"
    assert aegis.state.day_realized_pnl == 0.0


def test_aegis_theme_release_only_for_settled_token():
    eng = PaperEngine()
    aegis = Aegis(eng.account, AegisConfig(), AegisState(), None)
    aegis.apply_fill("t1", 200.0, "Will Bitcoin be above $100k?")
    aegis.apply_fill("t2", 100.0, "Will Ethereum be above $5k?")
    aegis.apply_settlement("t1", "Will Bitcoin be above $100k?", 50.0)
    themes = aegis.state.theme_exposure
    # each keyword theme holds its own bucket; bitcoin bucket released t1 only
    assert "t1" not in themes.get("bitcoin", {})
    assert themes["ethereum"]["t2"] == 100.0


# ---------------------------------------------------------------- oracle


def test_oracle_records_outcome_label_for_non_yes_no_markets(tmp_path):
    """Bug hunt 2026-11-28: live check found markets with outcomes like
    ['Imperial', 'PVISION'] - no Yes/No labels. The prompt must define what
    'YES' means for the tracked token, and the record must store the label."""
    journal = Journal(tmp_path / "oracle.jsonl")

    class FakeGamma:
        def markets_keyset(self, **kw):
            yield Market(
                id="esports1", question="CS: Imperial vs PVISION (BO3)",
                slug="s", condition_id="cond-esports1",
                outcomes=["Imperial", "PVISION"],
                clob_token_ids=["tok-imperial", "tok-pvision"],
                end_date=(NOW + timedelta(days=7)).isoformat(),
            )

    class FakeClob:
        def get_midpoint(self, token_id):
            return 0.97

    seen = {}

    class RecordingLlm(FakeLlm):
        def __init__(self):
            super().__init__(0.6)

        def forecast(self, question, rules):
            seen["question"] = question
            seen["rules"] = rules
            return 0.6

    summary = scorecard.run_forecasts(FakeGamma(), FakeClob(), RecordingLlm(),
                                      journal, now=NOW)
    assert summary["forecast"] == 1
    rec = next(r for r in journal.read() if r["type"] == "oracle_forecast")
    assert rec["yes_token_id"] == "tok-imperial"
    assert rec.get("outcome_label") == "Imperial"
    assert "Imperial" in seen["rules"]


def test_oracle_yes_token_uses_label_when_no_first(tmp_path):
    """If outcomes are ['No', 'Yes'] (reversed), the tracked YES token must be
    the one labeled Yes, not blindly tokens[0]."""
    journal = Journal(tmp_path / "oracle.jsonl")

    market = Market(
        id="rev1", question="Will X happen?", slug="s", condition_id="c1",
        outcomes=["No", "Yes"],
        clob_token_ids=["tok-no", "tok-yes"],
        end_date=(NOW + timedelta(days=7)).isoformat(),
    )

    class FakeGamma:
        def markets_keyset(self, **kw):
            yield market

    class FakeClob:
        def get_midpoint(self, token_id):
            return 0.97

    scorecard.run_forecasts(FakeGamma(), FakeClob(), FakeLlm(0.5), journal, now=NOW)
    rec = next(r for r in journal.read() if r["type"] == "oracle_forecast")
    assert rec["yes_token_id"] == "tok-yes"
    assert rec["outcome_label"] == "Yes"


def test_llm_from_env_ignores_empty_string_envs():
    """Bug hunt 2026-11-28: GitHub Actions sets a secret env var to the EMPTY
    STRING when the secret does not exist. os.environ.get(k, default) then
    returns '' and would produce base_url='' / model='' - breaking the
    OpenAI-compat path. Empty-string envs must fall back to defaults."""
    import os
    for var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY",
                "OPENAI_BASE_URL", "ORACLE_MODEL"):
        os.environ[var] = ""
    try:
        client, model, provider = llm_from_env()
        assert client is None  # empty keys are not keys
        os.environ["OPENAI_API_KEY"] = "real-key"
        client, model, provider = llm_from_env()
        assert provider == "openai-compat"
        assert model == "llama-3.3-70b-versatile"          # not ""
        assert client.base_url == "https://api.groq.com/openai/v1"  # not ""
    finally:
        for var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY",
                    "OPENAI_BASE_URL", "ORACLE_MODEL"):
            os.environ.pop(var, None)


# ---------------------------------------------------------------- state


def test_account_roundtrip_preserves_everything(tmp_path):
    eng = PaperEngine()
    eng.buy("t1", "m1", 100.0, _book())
    path = tmp_path / "acc.json"
    save_account(eng.account, path)
    acc2 = load_account(path, PaperConfig())
    assert acc2.cash == pytest.approx(eng.account.cash)
    assert acc2.realized_pnl == pytest.approx(eng.account.realized_pnl)
    assert acc2.fees_paid == pytest.approx(eng.account.fees_paid)
    pos = acc2.positions["t1"]
    assert pos.shares == pytest.approx(eng.account.positions["t1"].shares)
    assert pos.cost_basis == pytest.approx(eng.account.positions["t1"].cost_basis)
