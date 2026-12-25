# SPDX-License-Identifier: MIT
from datetime import date

from payout_clock_guard.cli import main, parse_terms
from payout_clock_guard.core import (Policy, add_days, aging_bucket, audit,
                                     escalation_drafts, has_problems,
                                     parse_date, parse_money, read_parcels,
                                     summarize)

TODAY = date(2026, 12, 25)
CSV = """parcel_id,courier,delivered_date,expected_net,payout_date,payout_amount
P1,Pathao,2026-12-20,1500,2026-12-22,1500
P2,Pathao,2026-12-18,2000,2026-12-24,2000
P3,Steadfast,2026-12-10,3000,,
P4,Steadfast,2026-12-21,1200,,
P5,RedX,2026-12-24,900,,
P6,RedX,2026-12-19,1000,2026-12-22,850
P7,Pathao,,700,,
"""
POLICY = Policy(terms={"pathao": 2, "steadfast": 3, "redx": 2}, grace_days=1, stuck_days=7)


def findings():
    return audit(read_parcels(CSV), POLICY, TODAY)


def by_id():
    return {f.parcel.parcel_id: f for f in findings()}


def test_parse_date_and_money():
    assert parse_date("2026-12-25") == TODAY
    assert parse_date("") is None
    assert parse_money("1,500") == 1500
    assert parse_money("১৫০০") == 1500
    assert parse_money("") == 0


def test_business_days_skip_fri_sat():
    # 2026-12-24 is Thursday; +1 business day skips Fri/Sat -> Sunday 27th
    assert add_days(date(2026, 12, 24), 1, business_days=True) == date(2026, 12, 27)
    assert add_days(date(2026, 12, 24), 1) == date(2026, 12, 25)


def test_paid_on_time_and_late():
    f = by_id()
    assert f["P1"].verdict == "PAID_ON_TIME"
    assert f["P2"].verdict == "PAID_LATE" and f["P2"].days_late == 3


def test_stuck_overdue_not_yet_due():
    f = by_id()
    assert f["P3"].verdict == "STUCK" and f["P3"].days_late == 11
    assert f["P4"].verdict == "DUE_TODAY"  # expected 24th, grace to 25th
    assert f["P5"].verdict == "NOT_YET_DUE"


def test_short_paid_and_missing_date():
    f = by_id()
    assert f["P6"].verdict == "SHORT_PAID" and f["P6"].shortfall == 150
    assert f["P7"].verdict == "MISSING_DATE"


def test_due_today_within_grace():
    parcels = read_parcels("parcel_id,courier,delivered_date,expected_net\nP9,Pathao,2026-12-22,500\n")
    f = audit(parcels, POLICY, TODAY)[0]
    assert f.verdict == "DUE_TODAY"


def test_overpaid():
    parcels = read_parcels(
        "parcel_id,courier,delivered_date,expected_net,payout_date,payout_amount\n"
        "P9,Pathao,2026-12-20,500,2026-12-21,600\n")
    assert audit(parcels, POLICY, TODAY)[0].verdict == "OVERPAID"


def test_summary_totals_and_buckets():
    s = summarize(findings(), TODAY)
    assert s["parcels"] == 7
    assert s["stuck_taka"] == 3000
    assert s["shortfall_taka"] == 150
    assert s["aging_buckets"]["8-14d"]["taka"] == 3000
    assert s["couriers"]["Steadfast"]["overdue_taka"] >= 3000
    assert s["couriers"]["Pathao"]["on_time_rate"] == 50.0


def test_forecast_and_runway():
    s = summarize(findings(), TODAY, cash_on_hand=10000, daily_burn=2000)
    assert s["forecast_next_7d"]["2026-12-26"] == 900  # P5 due 26th
    assert s["runway"]["runway_days_cash_only"] == 5.0
    assert s["runway"]["expected_inflow_next_3d"] == 2100  # P4 due today 1200 + P5 900


def test_no_runway_without_burn():
    assert summarize(findings(), TODAY)["runway"] is None


def test_escalation_drafts_en_bn():
    drafts = escalation_drafts(findings())
    steadfast = [d for d in drafts if d["courier"] == "Steadfast"][0]
    assert "P3" in steadfast["en"] and "আসসালামু" in steadfast["bn"]


def test_aging_buckets():
    assert aging_bucket(0) == "current"
    assert aging_bucket(2) == "1-3d"
    assert aging_bucket(20) == "15d+"


def test_has_problems_and_terms_parsing():
    assert has_problems(summarize(findings(), TODAY))
    assert parse_terms("Pathao=2, Steadfast=3") == {"pathao": 2, "steadfast": 3}


def test_cli_text_json_csv_strict(tmp_path, capsys):
    path = tmp_path / "p.csv"
    path.write_text(CSV, encoding="utf-8")
    base = [str(path), "--terms", "Pathao=2,Steadfast=3,RedX=2", "--today", "2026-12-25"]
    assert main(base) == 0
    assert "STUCK" in capsys.readouterr().out
    assert main(base + ["--format", "json"]) == 0
    assert '"stuck_taka": 3000' in capsys.readouterr().out
    assert main(base + ["--format", "csv"]) == 0
    assert "parcel_id" in capsys.readouterr().out
    assert main(base + ["--strict"]) == 1
