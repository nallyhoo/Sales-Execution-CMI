# Sales execution → Power BI

## Set up a fresh clone

The current dashboard is React + FastAPI at http://127.0.0.1:8502/.
Install `requirements.txt`, run `npm --prefix web ci`, then `npm --prefix web run build`.
Copy `.env.example` to `.env` and fill in your Telegram API ID, API hash and phone.
Copy each `reference/*.example.csv` to its corresponding `.csv` filename and populate
your own personnel mappings. These local reference files, Telegram sessions,
notebooks, databases and exports are intentionally excluded from Git.
Run `python login.py` to authorize Telegram, then `python sales_pipeline.py init`.
Start the dashboard with `./start-modern-dashboard.ps1`.

## Local Python dashboard

The interactive app uses Streamlit, Pandas and Plotly. Start it with:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open **http://127.0.0.1:8501**. The server binds to this computer only; it is not
a public website and needs no Power BI account. `start-dashboard.ps1` is a launcher.

- Choose Telegram database or an existing Excel report from the sidebar.
- Filter by date, region, salesperson and GPS quality; search depot/contact/name.
- Overview provides KPIs, a numeric latitude/longitude map, regional totals,
  daily activity, and salesperson summaries. Visits has row selection and details.
- Data quality shows missing coordinates, out-of-area/invalid coordinates, shared
  pins, and blank depot captions. Source records remain unchanged.
- Display refresh reads saved data every 30 seconds while the browser session is open.
  It does **not** fetch Telegram automatically. Use **Sync Telegram → Start sync**
  for the last 24 hours or this month. Only one app-managed sync can run at once;
  stop separately launched scraper/watch processes before using this control.
- Filtered CSV downloads preserve the selected rows and escape formula-like text.
- Excel files lack Telegram sender IDs; those snapshots group people by display name.

The map uses latitude/longitude arrays directly, never depot names or visit IDs as
geographic locations. The default reporting extent is latitude 9–16, longitude
101–109; it is a broad operational extent, not an administrative boundary. Enable
**Include out-of-area points** to inspect other globally valid points. Missing GPS
is never plotted. Map tiles require internet; **No basemap** works without tile requests.
The original Excel snapshot's 648 GPS pairs were tested against the plotting path.

Run checks with `python -m unittest discover -s tests -v`.

The existing Excel scraper and notebook are preserved. `sales_pipeline.py` adds
persistent, duplicate-safe storage, rolling re-sync, and stable Power BI CSV exports.
No cloud database, Power BI account, published report or background service is created automatically.

## Start locally (Windows PowerShell)

Run from this folder, with Python 3.10+:

```powershell
python -m pip install -r requirements.txt
python sales_pipeline.py init
python sales_pipeline.py sync --days 1
python sales_pipeline.py watch --interval 300
```

`watch` runs until Ctrl+C; the computer must stay awake. Run only one sync/watch
process at a time. Do not open the same Telegram session in the old scraper or
notebook while it is syncing. No scheduled task is installed.

The new pipeline reuses the existing `depot_session.session` and, if environment
variables are absent, the original script's API configuration. If authorization
has expired, run `python login.py` interactively. The sync process never prompts
for a login code. Copy `.env.example` to `.env` to override configuration locally.
The scripts load credentials from your local `.env`; the legacy notebook is excluded from Git.

Group titles are matched exactly (case-insensitive) to avoid Region 1/Region 10
confusion. Set explicit Telegram chat IDs in `groups.json` if names differ or are
duplicated. Use signed peer IDs, as returned by Telethon dialog.id.

Backfill, using Cambodia dates and an **exclusive** end date:

```powershell
python sales_pipeline.py sync --start 2026-10-01 --end 2026-10-24
python sales_pipeline.py export
python -m unittest discover -s tests -v
```

Data stays in `data/sales_execution.db`; exports are replaced at fixed paths under
`output/powerbi/`. Old timestamped Excel reports are not automatically imported:
they lack the source message IDs needed to deduplicate reliably.

## What a visit means

- One Telegram photo album or standalone photo is one candidate check-in.
- The primary key combines group ID and album/message ID; reruns update that row.
- Captions supply depot/contact; no OCR or physical-visit verification is performed.
- The nearest pin from the same sender within ±10 minutes supplies GPS, including
  across midnight. `gps_status` labels the match as a heuristic; reused pins in the
  fetched window are marked `shared_pin_review`. Review matching before treating
  counts as verified visits. Album fragments at a range boundary can be incomplete.
- The fetch includes 10 minutes of padding, but only visits in the requested range
  are stored. A subsequent run picks up pins that arrive after the first run.
- Default sync replays the last 24 hours and catches up from the previous successful
  window after downtime. Older edits require a backfill. Deleted Telegram messages
  are not removed from historical storage automatically.
- Each group's writes and success timestamp commit in one transaction. Failed
  groups keep their previous timestamp; the command exits with failure if any group
  fails. Check that all six groups exist in SyncStatus and that none are stale.
- All `*_utc` database timestamps are UTC without an offset; `*_local` timestamps
  and visit dates use Asia/Phnom_Penh. IDs and phone numbers should remain text in BI.

## Reference data

Fill `reference/employees.csv` using sender IDs from the export. This maps Telegram
profiles to employee ID, official name and business unit. Sender ID remains the
counting key, so identical names do not merge the Active Salespeople count.

`reference/visit_overrides.csv` accepts confirmed province/district/commune and
`outlet_type` (`Depot`, `Non-depot`, or `Unclassified`) by visit ID. Missing metadata
stays unknown. Re-sync the relevant dates after changing references. Bulk geographic
enrichment needs an approved depot master or administrative boundary dataset; none
is bundled. A caption alone does not establish registered-depot status.

## Build the Power BI report

Open [SalesExecution.pbip](powerbi/SalesExecution/SalesExecution.pbip) in Power BI
Desktop and press Refresh. The project contains three report pages, 32 visual
containers, a local Import model and the measures. See
[opening instructions](powerbi/SalesExecution/OPEN_ME.md). You can save it as PBIX
from Desktop. It has been schema-validated but not opened/rendered in Desktop here.
No cloud account/workspace is required to use the local report.

`python powerbi/build_project.py` regenerates the initial project from current exports
and refreshes the bundled CSV snapshot; it overwrites generated report definitions,
so do not run it over manual report edits you want to keep.
`python powerbi/validate_project.py` validates schemas and field references (requires
`jsonschema>=4.26,<5`, with internet on the first run to cache Microsoft schemas).

## Move to SQL Server / Azure SQL later

1. Provision a database and an account allowed to create/update these two tables.
2. Install Microsoft ODBC Driver 18 and `python -m pip install pyodbc`.
3. Put the connection string in `.env` as `SQLSERVER_ODBC_CONNECTION`.
4. Run `init`, then backfill your required date range. Switching databases does not
   copy the SQLite history. The pipeline creates tables in the account's default schema.
5. Connect Power BI Desktop to SQL Server in DirectQuery mode. Use a separate
   read-only report account. Configure the service connection/gateway as required.

The SQLite path is tested locally. SQL Server deployment needs an integration test
against your actual server, driver, permissions, encryption and network settings.

### Location-drop gap alerts

Open **Alerts** in the dashboard. The default warning threshold is strictly more than 60 minutes and can be changed in the sidebar. The table shows the salesperson, previous/next depot, GPS-drop timestamps in ICT, elapsed minutes, and coordinates; export it using **Download gap alerts**.

Intervals use consecutive saved GPS drops for the same salesperson on the same local day. Duplicate timestamps count once. Date/person/region/search filters select the arrival visit, while the previous drop is found from the full source to avoid false gaps caused by hidden visits. Excel uses `Location Time`; the database uses `location_time_local`. Missing timestamps never fall back to photo time. Excel identities use display names, so people with identical names cannot be distinguished in that source.

Warnings update when saved data refreshes. Sync Telegram to obtain new posts. These are completed gaps between locations matched to candidate visits, not proof of travel time or inactivity. Unmatched pins are not monitored. Ongoing waits are shown separately in Today’s follow-up; no external notifications are sent.

### Fetch new Telegram data from the dashboard

In the sidebar, choose **Telegram database**, then use **Sync Telegram > Sync now**. **Catch up / latest data** replays the last day and fetches all days since the last successful group sync, including missed days while the app was closed. **This month** re-fetches the current month.

Enable **Auto-sync Telegram** and choose 5, 15, or 30 minutes, or 1 hour (default: 5 minutes). This is periodic polling, not an instant Telegram event stream. Keep the app's browser tab connected and the computer awake. The dashboard checks scheduling every 30 seconds, avoids overlapping app-managed syncs, and waits between runs, including retries after failures. Stop any separate scraper/watch process before enabling it. Turning the toggle off lets an active sync finish.

**Follow latest data through today** keeps the current month visible as new records arrive. Turn it off to select a historical date range. Excel snapshots remain static; use the Telegram database to see synced updates. The sync status and log show progress or failures.

### Today’s salesperson follow-up

The Alerts page now includes a current call list during **08:00–17:00 Cambodia time** (adjustable in the sidebar). After a salesperson posts a matched GPS drop today, more than 60 minutes without a newer saved GPS drop puts them on the list. The shared threshold control can change this duration. The list shows last depot, last GPS time, next GPS due, elapsed/overdue minutes, and any photo recorded after that GPS.

A newer synced GPS drop resets the timer. Completed gaps over the threshold remain in the historical depot-to-depot table. The call list uses the complete source sequence and only region/person filters; historical date, text, and GPS-quality filters do not change it. Salespeople with no GPS today are not included.

Use the Telegram database, auto-sync, and display refresh for current monitoring. Freshness is checked using the oldest fetched-through timestamp across all six groups. Missing or stale coverage, or coverage before the due time, marks entries **Sync needed — unconfirmed**. This is a prompt to verify activity, not proof of absence. Excel snapshots do not produce a live call list. Alerts are shown inside the dashboard; the app does not call or message salespeople.

## New React + FastAPI dashboard

The local replacement is at **http://127.0.0.1:8502/**. Start it with `powershell -ExecutionPolicy Bypass -File .\start-modern-dashboard.ps1` from this folder. It uses the same SQLite database and Telegram pipeline. Node.js is needed to build the frontend; once built, only Python runs the app. Install Python dependencies using `python -m pip install -r requirements.txt` if needed.

Stop auto-sync in Streamlit and any separate scraper before enabling it here. Auto-sync defaults off and runs in the API server every 5/15/30/60 minutes when enabled, even if the browser closes; stop the server to stop scheduling. An already-started sync is allowed to finish. Settings reset after server restart. Run one API worker only.

Includes source/date/region/person/search/GPS filters, a canvas-rendered GPS map, regional/daily activity, paginated visits, data-quality review, filtered CSV export, completed gap history and today's 08:00–17:00 ICT follow-up list. Ongoing alerts use full chronology and only region/person filters; missing or stale sync coverage is flagged. Map tiles require internet; app assets are bundled locally. The current frontend supports light street tiles, while the old Streamlit app retains its satellite option.

For development: `npm --prefix web run build` rebuilds local assets after edits. Restart the API if it was started before the first frontend build. Python API: `python -m uvicorn dashboard_api:app --host 127.0.0.1 --port 8502`. This app is intended for loopback-only use; no cloud publication or account setup is required. The Streamlit app remains available via its original launcher.

### Live toggle on the Overview map

Turn on **Live** in the **On the ground** map header. It immediately requests a scrape starting at today's midnight in Cambodia time, displays only today's visits, and schedules another today-only scrape every **15 minutes** while the page remains connected. An in-progress sync is never overlapped. Saved results are displayed as the sync completes, with light display checks every 30 seconds.

The date/source controls are locked to today and Telegram database while Live is on. Region and salesperson filters still apply. Turning Live off restores the normal date/source selections; leaving Overview turns it off. Closing the tab expires the live request within 90 seconds. The normal automatic-sync schedule resumes independently if it is enabled. A running scrape is allowed to finish. The separate Live visits page has been replaced by this map toggle.

### Backfill the last three months from the UI

In the React dashboard sidebar, select **Fetch range → Last 3 months**, then click **Sync now**. This fetches from the same day three calendar months ago through now (clamped to month end when needed), across all six groups. It updates existing visit IDs instead of duplicating them. A running sync disables the button.

Once the request starts, the dashboard switches to the Telegram database and sets the date filters to the requested range. It turns off the map's today-only Live mode and Follow current month. Watch **Telegram sync activity** for progress; the larger backfill can take longer. Normal automatic sync remains enabled if it was already on and will not overlap the backfill.

### Scrape a custom date range

Choose **Fetch range → Custom date range** in the sidebar, select **Start date** and **End date**, then click **Sync now**. Both dates are inclusive in Cambodia time. Single-day ranges are supported; future dates and reversed ranges are rejected. If the end date is today, scraping runs through the current time. The dashboard switches to your chosen range after the request starts, and progress is shown under Telegram sync activity.

## Daily depot visits

### Daily Trip

The **All-salesperson trip report** panel runs a selected month or date range across all regions (or one region) in a background server thread. It snapshots classified saved visits at the start and processes one salesperson-day at a time without joining travel across dates. Default fuel mode computes consecutive road legs only; optional farthest-depot comparisons add routing work. Existing OSRM caching and throttling apply.

Batch fuel mode groups up to 40 consecutive legs into one distance-only routing request. Missing GPS breaks the itinerary; it never joins across that gap. Itinerary results are cached for 30 days, and existing individual route caches are reused when every leg is available. Failed requests retain previously cached legs and leave other distances unknown, without issuing a slow individual retry for every leg. These are estimated routes through the recorded depots, not measured vehicle mileage. Optional start-to-farthest comparisons still require additional requests.

Progress and completed days persist in `data/trip_batch.json`. Stop and resume are supported; restarting the API marks unfinished work interrupted so it can be resumed. Closing the browser does not stop a run, but the computer/server must stay on. Only the latest batch is kept; download its CSVs before starting another. Sync Telegram before a run, or start a new run to include newly synced visits or classification corrections.

Monthly and daily CSV downloads include run dates and state. Monthly distances remain unknown while that salesperson has pending days or incomplete GPS/routes. Known segment and complete-day subtotals remain separate. Days with no saved visits are not included or presumed zero. An optional user-entered USD/km allowance multiplies complete estimated trip kilometres; it is not measured fuel consumption, actual mileage, or reimbursement approval. Home travel is excluded. No company allowance is assumed.

Select **Daily Trip**, choose a Cambodia date and salesperson, then **Calculate trip**. The map shows chronological depot road segments. Total trip sums consecutive estimated driving routes; start-to-farthest is the maximum direct road distance from the first depot to each visited depot. These are separate measures, not actual travelled mileage. Home legs are not included. The farthest result requires all applicable road comparisons to complete.

Only classified depot visits are included. Missing, conflicting, out-of-area or cross-day GPS leaves the full distance incomplete; segments never bridge a missing location. Shared GPS drops count once in the sequence. Available segment kilometres remain visible when routing fails. **Export trip CSV** includes summary measures and segment distances/status. **Refresh visits** reloads the latest saved visits; Telegram sync supplies new posts. Routing uses the existing approved coordinate-only OSRM service and cache.

### Staff notices and visit review

The React dashboard classifies saved photo check-ins as Depot visit, Notice / explanation, or Needs review. Explicit English or Khmer lateness/leave captions are notices; blank depot captions and ambiguous explanations require review. Missing GPS alone does not exclude a named candidate visit. Only Depot visit records feed the React dashboard's visit counts, maps, routes, exports, report-submission visit denominator, and follow-up timers. These classifications do not verify physical attendance.

Open **Staff notices**, select the date and search by salesperson, Telegram ID, region or caption. Use **Mark as visit**, **Mark as notice**, **Needs review**, or **Reset automatic**. Optional review notes and a decision history are saved locally in `data/visit_classifications.db`, keyed by source and stable visit ID; Telegram re-sync does not overwrite them. The raw source rows remain unchanged. Notices do not grant leave or pause alerts; use the existing team action for an approved pause.

This view reviews saved photo/album captions, not every text-only Telegram message. Existing caption extraction may retain only the depot-like portion; inspect Telegram when the saved text is insufficient. The legacy Streamlit dashboard and pipeline Power BI exports remain raw candidate-visit views.

Select **Daily depot visits** in the React sidebar. Choose a source, month/date, region, salesperson and GPS status, or search depot captions. The blue summary cards show total candidate visits, distinct active salespeople, distinct nonblank depot caption names (case-insensitive), visits with valid GPS, and missing GPS. Depot names are not verified unique customer IDs.

The table groups visits by stable salesperson ID when available, with collapse controls. Click a salesperson name to filter cards and map; click a depot row to focus its GPS point. The map uses numeric latitude/longitude within the reporting area and colors by salesperson. Valid out-of-area GPS contributes to the GPS card but is not drawn. The export contains only the selected day and active filters. District, product and order fields are omitted because they are not in the saved data.
