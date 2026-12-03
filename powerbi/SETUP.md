# Power BI report setup

## Ready-made local report

Open `SalesExecution/SalesExecution.pbip` in Power BI Desktop, then click Refresh.
The project includes three report pages and the configured model. See
`SalesExecution/OPEN_ME.md` for opening, moving, refreshing, or saving it as PBIX.
No company workspace or sharing permission is needed for this local workflow.

The manual instructions below are an alternative for rebuilding the model/visuals
yourself; they are not required to open the supplied project.

## Local first version

Install/open Power BI Desktop, then:

1. Transform data → New Source → Blank Query → Advanced Editor. Paste
   `Visits.Local.pq`; name the query **Visits**. Repeat for `SyncStatus.Local.pq`,
   naming it **SyncStatus**. Update the project folder in both if needed.
2. Close & Apply. Keep SyncStatus disconnected; no relationship is needed.
3. Add each measure from `measures.dax` individually. Format GPS Coverage as a
   percentage and Oldest Group Sync (ICT) as a date/time. Do not display the sync
   date card before SyncStatus contains rows. Groups Synced should be 6.
4. Set latitude/longitude data categories to Latitude/Longitude and summarization
   to Don't summarize. Keep sender, employee and message IDs as text.
5. View → Themes → Browse for themes → `SalesExecution.theme.json`.
6. Create a 16:9 page using the layout below. Save as `SalesExecution.pbix`.

The CSV model uses Import mode. Run the scraper, then press Refresh in Desktop to
see updates. It is not live. A published import model has separate refresh requirements.

## Layout matching the supplied screenshot

| Position | Visual | Fields / measures |
|---|---|---|
| Top | Slicers | visit_date (Between), region, salesman, bu, province, district, commune |
| Upper cards | Cards | Total Check-ins, Active Salespeople, Visits with GPS, Missing GPS |
| Main left | Azure Maps markers | latitude, longitude; visit_id for point identity; depot, salesman, visit_time_local and gps_status as tooltips |
| Main right | Horizontal bar chart | region; Total Check-ins, descending |
| Right below | Horizontal bar chart | province; Total Check-ins; exclude unknown provinces and label the exclusion |
| Bottom right | Table | region, employee_id, sender_id, salesman, Total Check-ins, Missing GPS, GPS Needs Review |
| Footer | Cards | Oldest Group Sync (ICT), Groups Synced (expected 6) |

Azure Maps must be enabled by your tenant and can transmit location fields to the
map service. Use approved company settings. If unavailable, keep the location table
until the map visual is enabled. Confirm that selecting a region filters the map and
table. Check total check-ins against the CSV row count with no report filters.

The screenshot's roster denominator, geographic denominators and depot/non-depot
totals need business reference data. Leave those visuals out until that data exists;
do not substitute guessed values. Active salespeople currently means Telegram senders
with photo posts in the selected period, not confirmed employees on duty.

## Shared link with automatic updates

Requires a Power BI account/workspace, appropriate sharing licenses or capacity,
and a reachable SQL Server/Azure SQL database. The project does not provision or
purchase these services.

1. Deploy the pipeline to an always-on machine and backfill the SQL database.
2. In Desktop, Get Data → SQL Server → enter server/database → **DirectQuery**.
   Select sales_visits and sync_state from the configured schema; name the model tables
   Visits and SyncStatus. Keep the table/measure names from the local prototype.
3. Configure automatic page refresh. In shared capacity the minimum is 30 minutes;
   faster page updates depend on capacity and administrator settings. Scraper cadence
   and report refresh cadence are separate.
4. Publish to the intended company workspace. Configure SQL data-source credentials
   and a gateway if the service cannot reach the database directly.
5. Test the published report: run a sync, verify the status timestamp and counts,
   then share through normal authenticated Power BI sharing with named recipients.
   Do not use Publish to web for these sales and location records.

References:
- SQL connector / DirectQuery: https://learn.microsoft.com/en-us/power-query/connectors/sqlserver
- Page refresh limits: https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-automatic-page-refresh

Outstanding for deployment: database/server, workspace, audience, desired refresh
interval, employee roster and geographic/depot master data.
