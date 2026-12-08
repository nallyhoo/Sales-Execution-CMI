# Order module

## Monthly targets in Excel exports

The Summary sheet adds only Total CRT (pcs), Total TPP (USD), Daily Target CRT (pcs), and Daily Target TPP (USD). Target comparison contains selected-period targets, achievement percentages and statuses. Monthly targets are matched by employee ID and YYYY-MM, never fuzzy names. Daily target = monthly target / Monday-Friday days in that month; public holidays are included. Multi-day comparisons use every selected weekday, even if a report is missing. Multi-month ranges use the appropriate target and weekday divisor for each month. The displayed daily target is the average daily pace across selected weekdays. Weekend-only and zero-target percentages are n.a. Weekend orders remain part of range actuals.

Only employees represented in the filtered reports are included in the summary; this is not a full-roster target comparison. Missing target, unlinked account, missing amount or missing weekday report prevents a misleading achievement percentage. Available actual totals can still be partial. Targets are export-time snapshots; update the source and export again to refresh them. The Target inputs tab records the monthly inputs, weekdays and source row for review.

December target workbooks supplied on 3 December were imported as **December 2026**, with **23 weekdays**. The files specify the month but no year. CRT is interpreted as pcs and TPP as USD per the report units. Other months remain unknown until imported. Local target values are excluded from Git.

To import or replace a month's targets while retaining other months:

```powershell
python sales_targets.py --year 2026 --crt "C:\path\CRT_TARGET.xlsx" --tpp "C:\path\TPP_TARGET.xlsx"
```

The importer reads the Export sheet, excludes subtotal rows, rejects duplicate employee IDs, and writes reference/monthly_targets.csv. The API reads this file on each Excel export, so changing target inputs does not require a restart.

Both the original report and the new DAILY SALES REPORT are supported. Add the following before Remark:

```text
III. DAILY TOTALS
Total CRT: 10000 pcs
Total TPP: 500.25 USD
```

These are self-reported daily totals covering both depot and phone/Telegram channels. CRT must be nonnegative whole pieces; TPP must be nonnegative USD with at most two decimals. Comma thousands separators, Khmer digits, case variations, and a trailing dollar sign are accepted. Units are required. Missing totals on older reports remain Unknown. In the new totals section, missing, invalid or repeated fields are flagged for review and excluded from product sums. Free-text remarks are not parsed as totals. The app shows how many confirmed reports supplied each product amount, so partial sums are visible. Excel includes product columns and a Product totals sheet grouped by date, region and salesperson. Amounts cannot be verified against depot entries because those entries do not include amounts.

Saved raw messages are re-parsed on read, so existing saved new-format reports pick up totals without re-scraping or a database migration. Automatic sync also saves the parsed totals in the existing JSON field. Late submissions and latest-report selection follow the same rules as older reports.

Daily summaries are collected from the configured R1–R6 groups by the existing Telegram sync. The `daily_order_reports` table keeps message ID, sender ID, source group, submission and edit times, original text, and parsed fields. Repeat syncs update the same message rather than inserting duplicates. Edited messages that cease to be reports are removed on replay. Telegram deletions outside fetched history are not detected.

The explicit Date field determines the report date. Submission date is retained separately and later submissions are marked Late. Missing/unrecognised/future dates require review and are excluded from aggregate totals. The most recent submission per sender and stated date is counted; previous separate messages remain visible as older submissions. An edited version of the same Telegram message replaces that message's saved text.

Blank manager templates are excluded. Completed reports are retained even when unused rows still contain AAA/BBB/CCC; those placeholder rows are ignored as customer names. Declared totals remain self-reported; missing counts remain Unknown. Product-specific counts are summed only when an overall channel total is absent, with a warning when customer overlap is possible. Customer-list mismatches and uncertain product spellings are flagged. Summary orders are not automatically attributed to individual GPS visits.

Fetch summaries uses the selected start date through the present submission date, so it also finds cross-date submissions. Report date filters still use the chosen report interval. Normal auto-sync catches late reports when posted, regardless of the stated date. Edits older than its rolling replay window require a manual fetch from that earlier date.

Initial collection: messages submitted 18–19 November 2026. Use the UI to fetch earlier periods. Current parsing supports the English-labelled text reports; image-only reports and unrecognised formats require manual review and are not OCRed.

Supervisor exemptions confirmed by the user are stored in reference/report_exempt_supervisors.csv. Linked accounts match by Telegram ID; names without linked IDs match only the exact name (ignoring case and repeated spaces). These supervisors are excluded from the expected-summary denominator and missing-summary list. Optional reports remain visible and included in report totals. This exemption applies only to Order submission follow-up, not visit-gap alerts. The single-day coverage panel separately shows supervisor and required-sender counts.
