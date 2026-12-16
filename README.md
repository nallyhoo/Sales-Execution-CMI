# Sales Execution → Dashboard & Power BI

Local field-sales intelligence platform that syncs visit check-ins, GPS drops, and daily order summaries from six regional Telegram groups (`R1`–`R6`) into a local SQLite database (`data/sales_execution.db`), with a **React + FastAPI** dashboard, Excel/CSV exports, Power BI project, and a legacy **Streamlit** dashboard.

---

## 1. Quick Start (Modern React + FastAPI Dashboard)

### Fresh clone setup
1. Install Python dependencies (Python 3.10+):
   ```powershell
   python -m pip install -r requirements.txt
   ```
2. Build the React frontend:
   ```powershell
   npm --prefix web ci
   npm --prefix web run build
   ```
3. Configure local secrets and reference files (all excluded from Git):
   - Copy `.env.example` to `.env` and fill in your Telegram API ID, API hash, and phone.
   - Copy each `reference/*.example.csv` to its `.csv` filename (`employees.csv`, `salesman_master.csv`, `monthly_targets.csv`, `report_exempt_supervisors.csv`, `visit_overrides.csv`, `salesman_master_review.csv`) and populate your mappings.
4. Authorize Telegram and initialize the database:
   ```powershell
   python login.py
   python sales_pipeline.py init
   ```

### Run the full app (Frontend + Backend)
FastAPI serves both the built React app (`web/dist`) and `/api/*` from one server:

```powershell
.\start-modern-dashboard.ps1
```
Or directly:
```powershell
python -m uvicorn dashboard_api:app --host 127.0.0.1 --port 8502
```
Open **[http://127.0.0.1:8502/](http://127.0.0.1:8502/)**.

After editing files under `web/src/`, rebuild and run:
```powershell
npm --prefix web run build; python -m uvicorn dashboard_api:app --host 127.0.0.1 --port 8502
```

Run the test suite:
```powershell
python -m unittest discover -s tests -v
```

> **Note:** Intended for loopback (`127.0.0.1`) local use only. Run a single API worker only, and stop any separate Streamlit auto-sync or CLI `watch` process before enabling auto-sync in the UI.

---

## 2. Dashboard Modules (`http://127.0.0.1:8502/`)

- **Today’s team status:** Live team check-in coverage, working-hours (`08:00–17:00` ICT) status, and persistent follow-up/pause actions.
- **Overview:** KPI cards, canvas-rendered Leaflet GPS map (with **Live** 15-minute today-only scrape toggle), regional totals, and daily activity. Map tiles require internet.
- **Daily depot visits:** Per-day salesperson-grouped depot visits with collapsible rows, map focus, and filtered CSV export.
- **Order:** Parses self-reported daily visit/order summaries from Telegram (`Visit Depot`, `Depot Order`, `Order by Phone/Tele`, `Total CRT (pcs)`, `Total TPP (USD)`, and `Remark`).
  - Supports standard, short-year (`09-Dec-26`), and Khmer (`ថ្ងៃទី 09 ខែ 12 ឆ្នាំ2026`) report dates.
  - Compares submissions against recorded visits (excluding exempt supervisors in `reference/report_exempt_supervisors.csv`) to highlight missing reports.
  - **Export Excel** downloads a formatted `.xlsx` workbook with:
    - **`Summary` sheet:** Overall totals, Zone/Region totals, and Salesman breakdown. Overall and Region targets sum all salesperson targets in `reference/monthly_targets.csv` (across all regions / within each region); missing salesman targets or unreported product amounts display `-`.
    - **`Orders` sheet:** Full detail rows (`Report date`, `Zone / Region`, `Salesman`, `ID`, `Visit depot`, `Depot order`, `Phone / Telegram`, `Remark`, `Submitted (ICT)`), plus reported product totals and hidden audit sheets (`Target comparison`, `Target inputs`, `Product totals`).
- **Staff notices:** Review and override automatic visit classifications (`Depot visit`, `Notice / explanation`, `Needs review`) saved locally in `data/visit_classifications.db`.
- **Daily Trip:** Single-day salesperson route map and **All-salesperson trip report** batch runner (supports OSRM road-distance caching, missing-GPS breaks, stop/resume via `data/trip_batch.json`, and monthly/daily CSV exports).
- **Visit explorer:** Paginated visit table, GPS quality filter, search, and formula-safe CSV export.
- **Follow-up alerts:** Historical depot-to-depot gaps over the configured threshold (default `60` minutes) and today's `08:00–17:00` ICT call list.
- **Data quality:** Missing GPS, out-of-area/invalid coordinates (default extent `lat 9–16`, `lon 101–109`), shared pins, and blank captions.

### Sidebar Telegram Sync
- **Sync now:** Choose **Catch up / latest data**, **This month**, **Last 3 months**, or **Custom date range** (inclusive in Cambodia time `Asia/Phnom_Penh`).
- **Automatic sync:** Polls every 5, 15, 30, or 60 minutes in the API server without overlapping active syncs.

---

## 3. CLI Pipeline & Backfill (Windows PowerShell)

```powershell
python sales_pipeline.py init
python sales_pipeline.py sync --days 1
python sales_pipeline.py watch --interval 300
```

Backfill using Cambodia dates and an **exclusive** end date:
```powershell
python sales_pipeline.py sync --start 2026-10-01 --end 2026-10-24
python sales_pipeline.py export
```

Import monthly CRT/TPP targets into `reference/monthly_targets.csv`:
```powershell
python sales_targets.py --year 2026 --crt <crt_targets.xlsx> --tpp <tpp_targets.xlsx>
```

- `watch` runs until `Ctrl+C`; keep the computer awake and run only one sync/watch process at a time.
- Group titles are matched exactly (case-insensitive) to avoid Region 1 / Region 10 confusion. Set explicit signed Telethon peer IDs in `groups.json` if needed.
- Data stays in `data/sales_execution.db`; Power BI CSV exports are written to `output/powerbi/`.

---

## 4. What a Visit Means

- One Telegram photo album or standalone photo is one candidate check-in.
- Primary key combines group ID and album/message ID; reruns update that row without duplicating.
- Captions supply depot/contact; no OCR or physical-visit verification is performed.
- Nearest GPS pin from the same sender within ±10 minutes supplies coordinates (including across midnight). Reused pins in the fetched window are marked `shared_pin_review`.
- Each group's writes and success timestamp commit in one transaction. Deleted Telegram messages are not removed from historical storage automatically.
- All `*_utc` database timestamps are UTC; `*_local` timestamps and visit dates use `Asia/Phnom_Penh`. Keep IDs and phone numbers as text in BI.

---

## 5. Reference Data

- `reference/employees.csv` — maps Telegram `sender_id` to `employee_id`, official name, and business unit (`sender_id` remains the counting key).
- `reference/salesman_master.csv` — official employee roster used by team tracking and target matching.
- `reference/monthly_targets.csv` — monthly `CRT` (`pcs`) and `TPP` (`USD`) targets keyed by `(month, employee_id, product)`. Daily target = `monthly_target / Monday–Friday weekdays in that month`.
- `reference/report_exempt_supervisors.csv` — supervisors exempt from missing order-report follow-ups (optional reports are still included in totals).
- `reference/visit_overrides.csv` — confirmed province/district/commune and `outlet_type` (`Depot`, `Non-depot`, or `Unclassified`) by visit ID.
- See [reference/ORDER_REPORTS.md](reference/ORDER_REPORTS.md) for order-report parsing and review rules.

---

## 6. Legacy Streamlit Dashboard

The original Streamlit dashboard remains available at **[http://127.0.0.1:8501/](http://127.0.0.1:8501/)**:

```powershell
.\start-dashboard.ps1
# or
python -m streamlit run app.py
```

---

## 7. Power BI & SQL Server

### Power BI Desktop
Open [SalesExecution.pbip](powerbi/SalesExecution/SalesExecution.pbip) in Power BI Desktop and press **Refresh** (see [OPEN_ME.md](powerbi/SalesExecution/OPEN_ME.md)).
- `python powerbi/build_project.py` regenerates the initial project from current exports (overwrites manual report edits).
- `python powerbi/validate_project.py` validates schemas and field references (`jsonschema>=4.26,<5`).

### Move to SQL Server / Azure SQL
1. Provision a database and an account allowed to create/update the pipeline tables.
2. Install Microsoft ODBC Driver 18 and `python -m pip install pyodbc`.
3. Set `SQLSERVER_ODBC_CONNECTION` in `.env`.
4. Run `python sales_pipeline.py init`, then backfill your required date range.
5. Connect Power BI Desktop in DirectQuery mode using a separate read-only account.
