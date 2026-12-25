# SPDX-License-Identifier: MIT
"""Payout Clock Guard core logic.

Offline audit of courier COD payout timing for Bangladesh F-commerce
sellers. The seller supplies their own parcel list and their own agreed
payout terms per courier; this module never assumes a courier's rates
or payout schedule.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

# Bangladesh weekend: Friday (4) and Saturday (5) in date.weekday().
BD_WEEKEND = (4, 5)

VERDICTS = (
    "PAID_ON_TIME",
    "PAID_LATE",
    "SHORT_PAID",
    "OVERPAID",
    "NOT_YET_DUE",
    "DUE_TODAY",
    "OVERDUE",
    "STUCK",
    "MISSING_DATE",
)


def parse_date(value: str) -> Optional[date]:
    value = (value or "").strip()
    if not value:
        return None
    for fmt_sep in ("-", "/"):
        parts = value.split(fmt_sep)
        if len(parts) == 3:
            try:
                y, m, d = (int(p) for p in parts)
                return date(y, m, d)
            except ValueError:
                return None
    return None


def parse_money(value: str) -> float:
    text = (value or "").strip().replace(",", "").replace("Tk", "").replace("৳", "")
    if not text:
        return 0.0
    # Bangla digits to ASCII
    bangla = "০১২৩৪৫৬৭৮৯"
    text = "".join(str(bangla.index(ch)) if ch in bangla else ch for ch in text)
    try:
        return float(text)
    except ValueError:
        return 0.0


def add_days(start: date, days: int, business_days: bool = False) -> date:
    if not business_days:
        return start + timedelta(days=days)
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() not in BD_WEEKEND:
            remaining -= 1
    return current


@dataclass
class Parcel:
    parcel_id: str
    courier: str
    delivered_date: Optional[date]
    expected_net: float
    payout_date: Optional[date] = None
    payout_amount: float = 0.0


@dataclass
class Finding:
    parcel: Parcel
    verdict: str
    expected_date: Optional[date]
    days_late: int = 0
    outstanding: float = 0.0
    shortfall: float = 0.0

    def to_dict(self) -> dict:
        p = self.parcel
        return {
            "parcel_id": p.parcel_id,
            "courier": p.courier,
            "delivered_date": p.delivered_date.isoformat() if p.delivered_date else "",
            "expected_date": self.expected_date.isoformat() if self.expected_date else "",
            "expected_net": round(p.expected_net, 2),
            "payout_date": p.payout_date.isoformat() if p.payout_date else "",
            "payout_amount": round(p.payout_amount, 2),
            "verdict": self.verdict,
            "days_late": self.days_late,
            "outstanding": round(self.outstanding, 2),
            "shortfall": round(self.shortfall, 2),
        }


@dataclass
class Policy:
    terms: Dict[str, int] = field(default_factory=dict)  # courier(lower) -> days
    default_terms: int = 3
    grace_days: int = 1
    stuck_days: int = 7
    business_days: bool = False
    tolerance: float = 1.0  # taka rounding tolerance

    def terms_for(self, courier: str) -> int:
        return self.terms.get(courier.strip().lower(), self.default_terms)


def read_parcels(text: str) -> List[Parcel]:
    reader = csv.DictReader(io.StringIO(text))
    parcels: List[Parcel] = []
    for row in reader:
        if not row:
            continue
        norm = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
        parcel_id = norm.get("parcel_id", "").strip() or norm.get("order_id", "").strip()
        if not parcel_id:
            continue
        parcels.append(
            Parcel(
                parcel_id=parcel_id,
                courier=norm.get("courier", "").strip() or "unknown",
                delivered_date=parse_date(norm.get("delivered_date", "")),
                expected_net=parse_money(norm.get("expected_net", "")),
                payout_date=parse_date(norm.get("payout_date", "")),
                payout_amount=parse_money(norm.get("payout_amount", "")),
            )
        )
    return parcels


def audit(parcels: Iterable[Parcel], policy: Policy, today: date) -> List[Finding]:
    findings: List[Finding] = []
    for p in parcels:
        if p.delivered_date is None:
            findings.append(Finding(p, "MISSING_DATE", None, outstanding=p.expected_net))
            continue
        expected = add_days(p.delivered_date, policy.terms_for(p.courier), policy.business_days)
        deadline = expected + timedelta(days=policy.grace_days)
        if p.payout_date is not None and p.payout_amount > 0:
            shortfall = p.expected_net - p.payout_amount
            late = max(0, (p.payout_date - deadline).days)
            if shortfall > policy.tolerance:
                verdict = "SHORT_PAID"
            elif shortfall < -policy.tolerance:
                verdict = "OVERPAID"
            elif late > 0:
                verdict = "PAID_LATE"
            else:
                verdict = "PAID_ON_TIME"
            findings.append(
                Finding(p, verdict, expected, days_late=late,
                        outstanding=max(0.0, shortfall), shortfall=max(0.0, shortfall))
            )
            continue
        # Unpaid
        overdue_by = (today - deadline).days
        if today < expected:
            verdict, late = "NOT_YET_DUE", 0
        elif overdue_by <= 0:
            verdict, late = "DUE_TODAY", 0
        elif overdue_by >= policy.stuck_days:
            verdict, late = "STUCK", overdue_by
        else:
            verdict, late = "OVERDUE", overdue_by
        findings.append(Finding(p, verdict, expected, days_late=late, outstanding=p.expected_net))
    return findings


def aging_bucket(days_late: int) -> str:
    if days_late <= 0:
        return "current"
    if days_late <= 3:
        return "1-3d"
    if days_late <= 7:
        return "4-7d"
    if days_late <= 14:
        return "8-14d"
    return "15d+"


def summarize(findings: List[Finding], today: date,
              cash_on_hand: float = 0.0, daily_burn: float = 0.0) -> dict:
    counts: Dict[str, int] = defaultdict(int)
    outstanding = overdue_taka = stuck_taka = shortfall_taka = 0.0
    buckets: Dict[str, dict] = {b: {"parcels": 0, "taka": 0.0}
                                for b in ("current", "1-3d", "4-7d", "8-14d", "15d+")}
    couriers: Dict[str, dict] = {}
    forecast: Dict[str, float] = {}
    for i in range(7):
        forecast[(today + timedelta(days=i)).isoformat()] = 0.0

    for f in findings:
        counts[f.verdict] += 1
        outstanding += f.outstanding
        shortfall_taka += f.shortfall
        if f.verdict in ("OVERDUE", "STUCK"):
            overdue_taka += f.outstanding
            bucket = aging_bucket(f.days_late)
            buckets[bucket]["parcels"] += 1
            buckets[bucket]["taka"] += f.outstanding
        if f.verdict == "STUCK":
            stuck_taka += f.outstanding
        if f.verdict in ("NOT_YET_DUE", "DUE_TODAY") and f.expected_date:
            key = f.expected_date.isoformat()
            if key in forecast:
                forecast[key] += f.outstanding
            elif f.expected_date < today:
                forecast[today.isoformat()] += f.outstanding

        c = couriers.setdefault(f.parcel.courier, {
            "parcels": 0, "expected": 0.0, "received": 0.0, "outstanding": 0.0,
            "overdue_taka": 0.0, "paid": 0, "paid_late": 0, "_late_days": 0,
            "oldest_days_late": 0,
        })
        c["parcels"] += 1
        c["expected"] += f.parcel.expected_net
        c["received"] += f.parcel.payout_amount
        c["outstanding"] += f.outstanding
        if f.verdict in ("OVERDUE", "STUCK"):
            c["overdue_taka"] += f.outstanding
        if f.verdict in ("PAID_ON_TIME", "PAID_LATE", "SHORT_PAID", "OVERPAID"):
            c["paid"] += 1
        if f.verdict == "PAID_LATE":
            c["paid_late"] += 1
            c["_late_days"] += f.days_late
        c["oldest_days_late"] = max(c["oldest_days_late"], f.days_late)

    for c in couriers.values():
        c["avg_days_late_when_late"] = round(c["_late_days"] / c["paid_late"], 1) if c["paid_late"] else 0.0
        c["on_time_rate"] = round((c["paid"] - c["paid_late"]) / c["paid"] * 100, 1) if c["paid"] else None
        del c["_late_days"]
        for k in ("expected", "received", "outstanding", "overdue_taka"):
            c[k] = round(c[k], 2)
    for b in buckets.values():
        b["taka"] = round(b["taka"], 2)

    runway = None
    if daily_burn > 0:
        inflow_3d = sum(v for k, v in forecast.items()
                        if k <= (today + timedelta(days=2)).isoformat())
        runway = {
            "cash_on_hand": round(cash_on_hand, 2),
            "daily_burn": round(daily_burn, 2),
            "runway_days_cash_only": round(cash_on_hand / daily_burn, 1),
            "expected_inflow_next_3d": round(inflow_3d, 2),
            "runway_days_with_inflow": round((cash_on_hand + inflow_3d) / daily_burn, 1),
            "overdue_taka_vs_cash": round(overdue_taka / cash_on_hand, 2) if cash_on_hand else None,
        }

    return {
        "today": today.isoformat(),
        "parcels": len(findings),
        "counts": dict(counts),
        "outstanding_taka": round(outstanding, 2),
        "overdue_taka": round(overdue_taka, 2),
        "stuck_taka": round(stuck_taka, 2),
        "shortfall_taka": round(shortfall_taka, 2),
        "aging_buckets": buckets,
        "couriers": couriers,
        "forecast_next_7d": {k: round(v, 2) for k, v in forecast.items()},
        "runway": runway,
    }


def escalation_drafts(findings: List[Finding], top: int = 5) -> List[dict]:
    """One EN + one BN draft per courier with overdue/stuck parcels."""
    by_courier: Dict[str, List[Finding]] = defaultdict(list)
    for f in findings:
        if f.verdict in ("OVERDUE", "STUCK"):
            by_courier[f.parcel.courier].append(f)
    drafts = []
    for courier, items in sorted(by_courier.items()):
        items.sort(key=lambda f: -f.days_late)
        total = sum(f.outstanding for f in items)
        listed = ", ".join(
            f"{f.parcel.parcel_id} (Tk {f.outstanding:,.0f}, {f.days_late}d late)"
            for f in items[:top]
        )
        more = f" and {len(items) - top} more" if len(items) > top else ""
        drafts.append({
            "courier": courier,
            "parcels": len(items),
            "taka": round(total, 2),
            "en": (f"Hello {courier} support, {len(items)} delivered parcel payout(s) "
                   f"totalling Tk {total:,.0f} are past our agreed payout date: "
                   f"{listed}{more}. Please confirm the payout date for each. Thank you."),
            "bn": (f"আসসালামু আলাইকুম {courier} সাপোর্ট, ডেলিভারি সম্পন্ন {len(items)}টি "
                   f"পার্সেলের মোট {total:,.0f} টাকা পেমেন্ট নির্ধারিত তারিখ পেরিয়ে গেছে: "
                   f"{listed}{more}। অনুগ্রহ করে প্রতিটির পেমেন্টের তারিখ জানাবেন। ধন্যবাদ।"),
        })
    return drafts


def has_problems(summary: dict) -> bool:
    counts = summary["counts"]
    return any(counts.get(v, 0) for v in ("OVERDUE", "STUCK", "SHORT_PAID", "MISSING_DATE"))
