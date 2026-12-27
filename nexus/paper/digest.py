"""
Daily NEXUS digest: one markdown newspaper per hb1-daily run.

Reads the journal, the paper account, and (optionally) the ORACLE report,
and writes a single human-readable `data/digest.md` committed to the state
branch. Descriptive only — like everything in the paper pipeline it places
no orders and gates nothing. Missing optional inputs render as explicit
"dormant / missing" lines rather than being skipped silently.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from nexus.paper.evidence import evidence_report, markdown_report as evidence_markdown


def _parse_ts(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def decision_summary(
    records: list[dict[str, Any]], *, now: datetime, window_hours: float = 24.0
) -> dict[str, int]:
    """Count hb1_decision outcomes inside the trailing window (default 24h)."""
    counts = {"filled": 0, "rejected": 0, "aegis_blocked": 0, "other": 0}
    cutoff = now - timedelta(hours=window_hours)
    for record in records:
        if not isinstance(record, dict) or record.get("type") != "hb1_decision":
            continue
        ts = _parse_ts(record.get("ts"))
        if ts is None or ts < cutoff:
            continue
        outcome = record.get("outcome")
        if outcome in counts:
            counts[outcome] += 1
        else:
            counts["other"] += 1
    return counts


def load_journal(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a torn final line must not kill the digest
    return records


def build_digest(
    records: list[dict[str, Any]],
    account: dict[str, Any],
    *,
    now: datetime,
    oracle_report: str | None = None,
) -> str:
    """Render the full digest. Deterministic given the same inputs and `now`."""
    evidence = evidence_report(records)
    counts = decision_summary(records, now=now)
    open_positions = account.get("positions") or {}
    deployed = sum(
        float(pos.get("cost_basis", 0.0)) for pos in open_positions.values()
        if isinstance(pos, dict)
    )
    cash = float(account.get("cash", 0.0))
    realized = float(account.get("realized_pnl", 0.0))
    fees = float(account.get("fees_paid", 0.0))

    lines = [
        f"# NEXUS daily digest — {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "Descriptive summary of the paper record. Places no orders, gates nothing.",
        "",
        "## Account",
        "",
        "| metric | value |",
        "|---|---|",
        f"| cash | {cash:.2f} |",
        f"| open positions | {len(open_positions)} |",
        f"| deployed (cost basis) | {deployed:.2f} |",
        f"| realized PnL | {realized:+.2f} |",
        f"| fees paid | {fees:.2f} |",
        f"| paper equity (cash + deployed) | {cash + deployed:.2f} |",
        "",
        "## Last 24h decisions",
        "",
        f"- filled (paper-entered): **{counts['filled']}**",
        f"- rejected (filters): {counts['rejected']}",
        f"- aegis-blocked: {counts['aegis_blocked']}",
        f"- other: {counts['other']}",
        "",
        evidence_markdown(evidence).rstrip(),
        "",
        "## ORACLE (D6)",
        "",
    ]
    if oracle_report and oracle_report.strip():
        lines.append(oracle_report.strip())
    else:
        lines.append(
            "Dormant — no report found (no provider key set, or no forecasts yet). "
            "Zero authority either way."
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the daily NEXUS digest")
    parser.add_argument("--journal", default="data/hb1_paper.jsonl")
    parser.add_argument("--account", default="data/hb1_account.json")
    parser.add_argument("--oracle-report", default="data/oracle_report.md")
    parser.add_argument("--out", default="data/digest.md")
    args = parser.parse_args()

    records = load_journal(args.journal)
    with open(args.account, encoding="utf-8") as handle:
        account = json.load(handle)
    oracle_path = Path(args.oracle_report)
    oracle_report = (
        oracle_path.read_text(encoding="utf-8") if oracle_path.exists() else None
    )
    digest = build_digest(
        records, account, now=datetime.now(timezone.utc), oracle_report=oracle_report
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(digest, encoding="utf-8")
    print(f"digest written: {out} ({len(digest)} bytes)")


if __name__ == "__main__":
    main()
