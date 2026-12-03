# Order module

Daily summaries are collected from the configured R1–R6 groups by the existing Telegram sync. The `daily_order_reports` table keeps message ID, sender ID, source group, submission and edit times, original text, and parsed fields. Repeat syncs update the same message rather than inserting duplicates. Edited messages that cease to be reports are removed on replay. Telegram deletions outside fetched history are not detected.

The explicit Date field determines the report date. Submission date is retained separately and later submissions are marked Late. Missing/unrecognised/future dates require review and are excluded from aggregate totals. The most recent submission per sender and stated date is counted; previous separate messages remain visible as older submissions. An edited version of the same Telegram message replaces that message's saved text.

Blank manager templates are excluded. Completed reports are retained even when unused rows still contain AAA/BBB/CCC; those placeholder rows are ignored as customer names. Declared totals remain self-reported; missing counts remain Unknown. Product-specific counts are summed only when an overall channel total is absent, with a warning when customer overlap is possible. Customer-list mismatches and uncertain product spellings are flagged. Summary orders are not automatically attributed to individual GPS visits.

Fetch summaries uses the selected start date through the present submission date, so it also finds cross-date submissions. Report date filters still use the chosen report interval. Normal auto-sync catches late reports when posted, regardless of the stated date. Edits older than its rolling replay window require a manual fetch from that earlier date.

Initial collection: messages submitted 18–19 November 2026. Use the UI to fetch earlier periods. Current parsing supports the English-labelled text reports; image-only reports and unrecognised formats require manual review and are not OCRed.

Supervisor exemptions confirmed by the user are stored in reference/report_exempt_supervisors.csv. Linked accounts match by Telegram ID; names without linked IDs match only the exact name (ignoring case and repeated spaces). These supervisors are excluded from the expected-summary denominator and missing-summary list. Optional reports remain visible and included in report totals. This exemption applies only to Order submission follow-up, not visit-gap alerts. The single-day coverage panel separately shows supervisor and required-sender counts.
