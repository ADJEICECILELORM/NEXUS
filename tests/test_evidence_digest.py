"""Mission 028: D7 evidence protocol + daily digest tests."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from nexus.paper.digest import build_digest, decision_summary, load_journal
from nexus.paper.evidence import (
    MIN_SAMPLE,
    VERDICT_INSUFFICIENT,
    VERDICT_NO_EVIDENCE,
    VERDICT_PROVISIONAL_EDGE,
    evidence_report,
    markdown_report,
    settled_trades,
    wilson_lower_bound,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def decision(token_id: str, price: float, outcome: str = "filled",
             ts: str = "2026-12-27T10:00:00+00:00") -> dict:
    return {
        "type": "hb1_decision", "token_id": token_id, "market_id": "0xm",
        "outcome": outcome, "price": price, "entry_usd": 200.0, "ts": ts,
    }


def settlement(token_id: str, price: float, pnl: float,
               ts: str = "2026-12-28T08:00:00+00:00") -> dict:
    return {
        "type": "hb1_settlement", "token_id": token_id, "market_id": "0xm",
        "outcome_price": price, "pnl": pnl, "resolved_via": "clob", "ts": ts,
    }


# ------------------------------------------------------------ Wilson math


def test_wilson_perfect_record_n20():
    # 20/20: the interval must stay honest — even a perfect streak of 20
    # has a 95% lower bound near 0.90, far below a 0.98 breakeven line.
    lower = wilson_lower_bound(20, 20)
    assert lower == pytest.approx(0.901420, abs=1e-5)
    assert 0.89 < lower < 0.91


def test_wilson_fifty_fifty_n100():
    lower = wilson_lower_bound(50, 100)
    assert lower == pytest.approx(0.4038, abs=0.01)


def test_wilson_zero_sample_is_none():
    assert wilson_lower_bound(0, 0) is None


def test_wilson_rejects_out_of_range():
    with pytest.raises(ValueError):
        wilson_lower_bound(11, 10)
    with pytest.raises(ValueError):
        wilson_lower_bound(-1, 10)


# ------------------------------------------------------- trade extraction


def test_settled_trades_match_entry_decisions_first_only():
    records = [
        decision("tokA", 0.98),
        decision("tokA", 0.99),          # second entry ignored (first wins)
        settlement("tokA", 1.0, 2.0),
        settlement("tokB", 1.0, 1.0),    # no decision -> unmatched
        {"type": "settle", "token_id": "tokC", "pnl": 5.0},  # engine dup -> ignored
    ]
    matched, unmatched = settled_trades(records)
    assert len(matched) == 1
    assert matched[0]["entry_price"] == 0.98
    assert len(unmatched) == 1
    assert unmatched[0]["token_id"] == "tokB"


def test_settled_trades_ignores_non_entered_decisions():
    records = [
        decision("tokA", 0.98, outcome="aegis_blocked"),
        settlement("tokA", 1.0, 2.0),
    ]
    matched, unmatched = settled_trades(records)
    assert matched == []
    assert len(unmatched) == 1


def test_settled_trades_ignores_invalid_entry_prices():
    records = [
        decision("tokA", 1.5),           # impossible price -> not usable
        settlement("tokA", 1.0, 2.0),
    ]
    matched, _ = settled_trades(records)
    assert matched == []


# ---------------------------------------------------------- verdict logic


def twenty_wins_at(entry: float) -> list[dict]:
    records = [decision(f"tok{i}", entry) for i in range(20)]
    records += [settlement(f"tok{i}", 1.0, 2.0) for i in range(20)]
    return records


def test_report_twenty_wins_at_098_is_insufficient():
    """The headline case: 20/20 wins at 0.98 entries must NOT read as edge."""
    report = evidence_report(twenty_wins_at(0.98))
    assert report["settled"] == 20
    assert report["wins"] == 20
    assert report["win_rate"] == 1.0
    assert report["breakeven_win_rate"] == pytest.approx(0.98)
    assert report["wilson_lower_95"] < 0.98
    assert report["verdict"] == VERDICT_INSUFFICIENT


def test_report_empty_journal_is_insufficient():
    report = evidence_report([])
    assert report["settled"] == 0
    assert report["verdict"] == VERDICT_INSUFFICIENT
    assert report["total_pnl"] == 0.0
    assert report["worst_loss"] == 0.0


def test_report_provisional_edge_when_lower_clears_breakeven():
    # Enter at 0.50 (breakeven 50%); 40 wins in 40 -> lower bound ~0.907 >> 0.50
    records = [decision(f"tok{i}", 0.50) for i in range(40)]
    records += [settlement(f"tok{i}", 1.0, 50.0) for i in range(40)]
    report = evidence_report(records)
    assert report["settled"] == 40
    assert report["wilson_lower_95"] >= report["breakeven_win_rate"]
    assert report["verdict"] == VERDICT_PROVISIONAL_EDGE


def test_report_no_evidence_when_lower_below_breakeven():
    # 35 trades at 0.90 entry, only 31 wins (88.6%): lower bound ~0.76 < 0.90
    records = [decision(f"tok{i}", 0.90) for i in range(35)]
    for i in range(35):
        won = i < 31
        records.append(settlement(f"tok{i}", 1.0 if won else 0.0,
                                  10.0 if won else -90.0))
    report = evidence_report(records)
    assert report["wins"] == 31
    assert report["verdict"] == VERDICT_NO_EVIDENCE
    assert report["worst_loss"] == pytest.approx(-90.0)


def test_report_pnl_includes_unmatched_and_skew_disclosure():
    records = twenty_wins_at(0.98)
    records.append(settlement("tokX", 0.0, -190.0))  # unmatched loss
    report = evidence_report(records)
    assert report["unmatched"] == 1
    assert report["worst_loss"] == pytest.approx(-190.0)
    assert report["total_pnl"] == pytest.approx(20 * 2.0 - 190.0)


# ---------------------------------------------------------------- markdown


def test_markdown_report_contains_verdict_and_skew():
    text = markdown_report(evidence_report(twenty_wins_at(0.98)))
    assert "**Verdict: INSUFFICIENT**" in text
    assert "worst single loss" in text
    assert "average win" in text
    assert "D7" in text
    assert "zero authority" in text


# ----------------------------------------------------------------- digest


def journal_file(tmp_path, records):
    path = tmp_path / "j.jsonl"
    path.write_text("\n".join(__import__("json").dumps(r) for r in records) + "\n")
    return path


def test_decision_summary_counts_only_last_24h(tmp_path):
    records = [
        decision("tokA", 0.98, ts="2026-12-28T11:00:00+00:00"),   # in window
        decision("tokB", 0.98, outcome="aegis_blocked",
                 ts="2026-12-28T06:00:00+00:00"),                 # in window
        decision("tokC", 0.98, ts="2026-12-26T06:00:00+00:00"),   # outside
        settlement("tokA", 1.0, 2.0),                             # not a decision
    ]
    counts = decision_summary(records, now=NOW)
    assert counts == {"filled": 1, "rejected": 0, "aegis_blocked": 1,
                      "other": 0}


def test_decision_summary_bad_ts_ignored():
    records = [decision("tokA", 0.98, ts="not-a-date")]
    counts = decision_summary(records, now=NOW)
    assert counts["filled"] == 0


def test_load_journal_skips_torn_lines(tmp_path):
    path = tmp_path / "j.jsonl"
    path.write_text('{"type": "x"}\nNOT JSON\n\n{"type": "y"}\n')
    records = load_journal(path)
    assert [r["type"] for r in records] == ["x", "y"]


def test_build_digest_full_render(tmp_path):
    records = twenty_wins_at(0.98)
    records.append(settlement("tokX", 0.0, -190.0))
    account = {
        "cash": 10027.16, "realized_pnl": 27.16, "fees_paid": 1.43,
        "positions": {
            "tok1": {"token_id": "tok1", "market_id": "0x1",
                     "shares": 200.0, "cost_basis": 198.0},
        },
    }
    digest = build_digest(records, account, now=NOW,
                          oracle_report="# ORACLE scorecard\n\n| set | n |")
    assert "# NEXUS daily digest — 2026-12-28" in digest
    assert "| cash | 10027.16 |" in digest
    assert "| open positions | 1 |" in digest
    assert "| paper equity (cash + deployed) | 10225.16 |" in digest
    assert "aegis-blocked: 0" in digest
    assert "**Verdict: INSUFFICIENT**" in digest
    assert "| set | n |" in digest              # oracle report embedded
    assert "worst single loss | -190.00" in digest


def test_build_digest_without_oracle_report(tmp_path):
    digest = build_digest([], {"cash": 10000.0, "realized_pnl": 0.0,
                               "fees_paid": 0.0, "positions": {}},
                          now=NOW, oracle_report=None)
    assert "Dormant" in digest
    assert "**Verdict: INSUFFICIENT**" in digest
