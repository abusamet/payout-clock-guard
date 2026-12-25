# SPDX-License-Identifier: MIT
"""Command line interface for Payout Clock Guard."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import date

from .core import (Policy, audit, escalation_drafts, has_problems,
                   parse_date, read_parcels, summarize)


def parse_terms(text: str) -> dict:
    terms = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"bad --terms entry {part!r}, expected courier=days")
        name, days = part.split("=", 1)
        terms[name.strip().lower()] = int(days)
    return terms


def render_text(summary: dict, findings, drafts) -> str:
    lines = [f"Payout Clock Guard — {summary['today']}",
             f"Parcels: {summary['parcels']}  Outstanding: Tk {summary['outstanding_taka']:,.0f}  "
             f"Overdue: Tk {summary['overdue_taka']:,.0f}  Stuck: Tk {summary['stuck_taka']:,.0f}  "
             f"Short-paid: Tk {summary['shortfall_taka']:,.0f}"]
    counts = summary["counts"]
    lines.append("Verdicts: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    lines.append("\nAging of overdue taka:")
    for bucket, data in summary["aging_buckets"].items():
        if data["parcels"]:
            lines.append(f"  {bucket}: {data['parcels']} parcel(s), Tk {data['taka']:,.0f}")
    lines.append("\nBy courier:")
    for name, c in sorted(summary["couriers"].items()):
        rate = f"{c['on_time_rate']}%" if c["on_time_rate"] is not None else "n/a"
        lines.append(f"  {name}: {c['parcels']} parcels, outstanding Tk {c['outstanding']:,.0f}, "
                     f"overdue Tk {c['overdue_taka']:,.0f}, on-time {rate}, "
                     f"oldest {c['oldest_days_late']}d late")
    lines.append("\nExpected inflow, next 7 days:")
    for day, taka in summary["forecast_next_7d"].items():
        if taka:
            lines.append(f"  {day}: Tk {taka:,.0f}")
    if summary["runway"]:
        r = summary["runway"]
        lines.append(f"\nCash runway: {r['runway_days_cash_only']} day(s) on cash alone, "
                     f"{r['runway_days_with_inflow']} day(s) incl. next-3-day inflow "
                     f"(Tk {r['expected_inflow_next_3d']:,.0f}) at Tk {r['daily_burn']:,.0f}/day burn.")
    problems = [f for f in findings if f.verdict in
                ("STUCK", "OVERDUE", "SHORT_PAID", "MISSING_DATE")]
    if problems:
        lines.append("\nNeeds attention (oldest first):")
        for f in sorted(problems, key=lambda x: -x.days_late):
            lines.append(f"  {f.parcel.parcel_id} [{f.parcel.courier}] {f.verdict} "
                         f"Tk {f.outstanding:,.0f} outstanding, {f.days_late}d late, "
                         f"expected {f.expected_date or 'unknown'}")
    for d in drafts:
        lines.append(f"\nEscalation draft — {d['courier']} (EN):\n  {d['en']}")
        lines.append(f"Escalation draft — {d['courier']} (BN):\n  {d['bn']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="payout-clock-guard",
        description="Audit courier COD payout timing: overdue/stuck taka, aging, "
                    "7-day inflow forecast and cash runway. Offline, your own terms.")
    parser.add_argument("csv_file", help="parcel CSV (parcel_id,courier,delivered_date,"
                                         "expected_net,payout_date,payout_amount)")
    parser.add_argument("--terms", default="",
                        help="your agreed payout days per courier, e.g. 'Pathao=2,Steadfast=3'")
    parser.add_argument("--default-terms", type=int, default=3)
    parser.add_argument("--grace-days", type=int, default=1)
    parser.add_argument("--stuck-days", type=int, default=7)
    parser.add_argument("--business-days", action="store_true",
                        help="count terms in business days (skips Fri/Sat)")
    parser.add_argument("--today", default="", help="YYYY-MM-DD (default: today)")
    parser.add_argument("--cash-on-hand", type=float, default=0.0)
    parser.add_argument("--daily-burn", type=float, default=0.0,
                        help="daily ad + operating spend in taka, for runway")
    parser.add_argument("--format", choices=("text", "json", "csv"), default="text")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 if any overdue/stuck/short-paid/missing-date parcel")
    args = parser.parse_args(argv)

    try:
        terms = parse_terms(args.terms)
    except ValueError as exc:
        parser.error(str(exc))
    today = parse_date(args.today) if args.today else date.today()
    if today is None:
        parser.error("--today must be YYYY-MM-DD")

    with open(args.csv_file, encoding="utf-8-sig") as fh:
        parcels = read_parcels(fh.read())
    policy = Policy(terms=terms, default_terms=args.default_terms,
                    grace_days=args.grace_days, stuck_days=args.stuck_days,
                    business_days=args.business_days)
    findings = audit(parcels, policy, today)
    summary = summarize(findings, today, args.cash_on_hand, args.daily_burn)
    drafts = escalation_drafts(findings)

    if args.format == "json":
        print(json.dumps({"summary": summary,
                          "findings": [f.to_dict() for f in findings],
                          "drafts": drafts}, ensure_ascii=False, indent=2))
    elif args.format == "csv":
        out = io.StringIO()
        rows = [f.to_dict() for f in findings]
        if rows:
            writer = csv.DictWriter(out, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(out.getvalue(), end="")
    else:
        print(render_text(summary, findings, drafts))

    return 1 if (args.strict and has_problems(summary)) else 0


if __name__ == "__main__":
    sys.exit(main())
