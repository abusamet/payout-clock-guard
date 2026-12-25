<p align="center"><img src="assets/banner.svg" alt="Payout Clock Guard banner" width="100%"></p>

<h1 align="center">Payout Clock Guard</h1>

<p align="center"><b>Your parcel delivered days ago — so where is the COD money, and how long can you keep spending?</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License MIT">
  <img src="https://img.shields.io/github/actions/workflow/status/abusamet/payout-clock-guard/ci.yml?branch=main" alt="CI">
  <img src="https://img.shields.io/badge/version-0.1.0-blue" alt="Version 0.1.0">
  <img src="https://img.shields.io/badge/python-3.9%2B-yellow" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
</p>

## Why This Exists

A delivered COD parcel is not money in hand. Couriers pay out on their own cycle, banks and mobile-money rails stall (Bangladeshi sellers reported sales proceeds stuck with couriers for days during the December 2026 bank cyber-disruption), and meanwhile ad spend and supplier bills keep leaving the account every day. Most sellers discover the gap when the bKash balance runs dry — not when the payout first went late.

Payout Clock Guard audits **timing**, using **your own agreed payout terms per courier** (nothing is hard-coded): which delivered parcels are past their payout date, how much taka is overdue or stuck, which courier pays late most often, what inflow to expect in the next 7 days, and how many days of cash runway you have. It runs fully offline on a CSV you export — no account, no API key, no customer data leaves your machine.

> Companion tools by the same author check *amounts* (statement reconciliation) and *parcel status* (SLA aging). This one checks the **payout clock and your cash runway**.

## Key Features

- **Nine verdicts per parcel** — `PAID_ON_TIME`, `PAID_LATE`, `SHORT_PAID`, `OVERPAID`, `NOT_YET_DUE`, `DUE_TODAY`, `OVERDUE`, `STUCK`, `MISSING_DATE`
- **Your terms, per courier** — `--terms "Pathao=2,Steadfast=3"` plus grace days and a stuck threshold; optional business-day counting that skips the Bangladesh Fri/Sat weekend
- **Aging buckets** — overdue taka split 1–3d / 4–7d / 8–14d / 15d+
- **Per-courier scorecard** — outstanding, overdue taka, on-time rate, average days late, oldest late parcel
- **7-day inflow forecast** — expected payout taka by date from parcels not yet due
- **Cash runway** — days of cover from cash on hand and daily burn (ads + operations), with and without the next 3 days of expected inflow
- **EN/BN escalation drafts** — a ready-to-review message per courier listing the oldest late parcels (you send it; the tool never messages anyone)
- **Bangla digits and comma taka** accepted in the CSV; text, JSON, and CSV output; `--strict` exit code for automation
- **Zero dependencies** — Python 3.9+ standard library only

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture diagram" width="100%"></p>

Your parcel CSV and your per-courier terms feed a deterministic verdict engine (expected date = delivered date + terms, deadline = expected + grace). Findings roll up into aging buckets, a per-courier scorecard, a 7-day inflow forecast, an optional cash-runway calculation, and EN/BN escalation drafts.

## Quick Start

```bash
git clone https://github.com/abusamet/payout-clock-guard.git
cd payout-clock-guard
python -m payout_clock_guard examples/parcels.csv \
  --terms "Pathao=2,Steadfast=3,RedX=2,CarryBee=3" \
  --today 2026-12-25 --cash-on-hand 10000 --daily-burn 2000
```

Output (verified against the bundled fictional example):

```text
Payout Clock Guard — 2026-12-25
Parcels: 7  Outstanding: Tk 7,850  Overdue: Tk 5,600  Stuck: Tk 3,000  Short-paid: Tk 150
Verdicts: DUE_TODAY=1, NOT_YET_DUE=1, OVERDUE=1, PAID_LATE=1, PAID_ON_TIME=1, SHORT_PAID=1, STUCK=1
...
Cash runway: 5.0 day(s) on cash alone, 6.0 day(s) incl. next-3-day inflow (Tk 2,100) at Tk 2,000/day burn.
```

### Your CSV

```csv
parcel_id,courier,delivered_date,expected_net,payout_date,payout_amount
DEMO-101,Pathao,2026-12-20,1500,2026-12-22,1500
DEMO-103,Steadfast,2026-12-10,3000,,
```

`expected_net` is what you expect to receive for that parcel after courier charges — from your own records. Leave `payout_date`/`payout_amount` blank until paid.

Useful flags: `--business-days`, `--grace-days 2`, `--stuck-days 5`, `--format json|csv`, `--strict` (exit 1 when anything is overdue, stuck, short-paid, or missing a date).

## Agentic Prompts & Automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — a ready system prompt that turns the JSON report into a short Bangla/Banglish/English cash-flow briefing for an AI agent, with a hard rule against inventing courier schedules or payment dates.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — a daily morning check (cron / Task Scheduler / private CI) that alerts you only when `--strict` fails.

## Honest Limitations

- Terms are only as good as what you enter: the tool does not know any courier's real payout schedule and never claims to.
- `expected_net` comes from your sheet; if it is wrong, short-paid flags will be wrong. Amount-level statement matching is a different job.
- The forecast assumes couriers pay on the expected date; overdue taka is shown separately, not counted as inflow.
- Not on PyPI — clone and run. No users, stars, or benchmarks are claimed.

## Roadmap

- Partial-payout rows (one parcel paid in two instalments)
- Holiday calendar input for business-day counting
- Optional HTML report

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Keep it dependency-free, add tests, and never hard-code a courier's rates or schedule.

## License

MIT — Copyright (c) 2026 Abu Samet Ibna Haque. See [LICENSE](LICENSE).
