# Automation workflow — daily payout clock check

1. Export delivered parcels from each courier panel / your sheet to one CSV
   with columns: parcel_id, courier, delivered_date, expected_net,
   payout_date, payout_amount.
2. Run every morning (cron / Task Scheduler / GitHub Actions on a private
   repo — never commit real customer data to a public repo):

   ```bash
   python -m payout_clock_guard parcels.csv \
     --terms "Pathao=2,Steadfast=3,RedX=2" \
     --cash-on-hand 10000 --daily-burn 2000 \
     --format json --strict > payout-report.json
   ```

3. If the exit code is 1, send yourself the text report and paste the EN or
   BN escalation draft to the courier's support channel after review.
4. Weekly: compare each courier's on-time rate and oldest-days-late before
   shifting parcel volume between couriers.
