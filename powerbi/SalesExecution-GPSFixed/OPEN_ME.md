# Open your local Power BI report

1. Keep this folder intact. The `.pbip` file needs the adjacent `.Report` and
   `.SemanticModel` folders.
2. Open **SalesExecution.pbip** in the regular, current Power BI Desktop app.
   This project uses the enhanced report format (PBIR); use a version that supports it.
   No company workspace or publication is required for local authoring.
3. Click **Home → Refresh** to load the local CSV data. The report definition has
   no preprocessed data cache, so the first refresh is required.
4. Explore **Sales Overview**, **Visit Details**, and **Sync & Data Quality**.
5. To create a single Power BI file, choose **File → Save As → Power BI file (.pbix)**.

The report already contains the visuals, data queries, model columns, DAX measures,
formatting, and bindings. You do not need to assemble the visuals or paste queries.

## Data source

On the original computer, SourceFolder points to the pipeline's
`output/powerbi` folder. Run `python sales_pipeline.py sync --days 1` from the project
root, then press **Refresh** in Power BI Desktop for new data. This is a local Import
model; it does not automatically refresh an open report every five minutes.

On another computer, open **Transform data → Edit parameters**, set **SourceFolder**
to the absolute path of this folder's **Data** directory, then Apply and Refresh.
The two CSV files in Data are the snapshot from project generation. Copying only
the PBIP shortcut will not copy the report, model or data.

## What is included

- Sales Overview: date/region/salesperson/GPS/BU filters, five KPI cards, an Azure Maps
  visual, visits by region, and salesperson activity.
- Visit Details: filterable individual records with GPS match status and source ID.
- Sync & Data Quality: group sync times, coverage, missing GPS and match status.

The map uses the online Azure Maps service. It needs internet access and must be
enabled in Desktop/security or permitted by company policy. If blocked, the remaining
local charts and tables still provide the data. Company policy can also prevent
use of particular features even without publishing. This project does not bypass it.

Province/district/commune and depot classifications remain unfilled until confirmed
reference data is supplied. Each photo/album is a candidate check-in, not a verified
physical visit. Shared pins are flagged for review.

## Verification

41 project/report documents pass Microsoft's JSON schemas; all 32 visual field
references resolve to model fields, and layouts fit within their pages. The source
CSV contains 9,002 unique visit IDs from six groups for October 1–23, 2026,
through the sync cutoff of 09:15 Cambodia time on October 23.

Power BI Desktop was unavailable during generation, so rendering, DAX execution and
Power Query refresh have **not** been verified in the app. If Desktop reports an
error on opening or refreshing, preserve its exact error details for troubleshooting.

This is a real PBIP/PBIR project, not a compiled PBIX file. The latter is produced
when you save it from Desktop. No data has been uploaded to a Power BI workspace.

Technical references:
- https://learn.microsoft.com/power-bi/developer/projects/projects-overview
- https://learn.microsoft.com/power-bi/developer/projects/projects-report
- https://learn.microsoft.com/power-bi/developer/projects/projects-dataset

## GPS map correction

This copy binds latitude to Azure Maps Y and longitude to X, with Location empty.
Visit IDs are tooltips only. The map excludes missing coordinates and coordinates
outside the broad reporting extent (latitude 9–16, longitude 101–109). This is an
operational extent, not a country boundary. All source rows remain in totals.
The October data has one out-of-area coordinate, flagged in Visit Details.
Close the older report and open this copy, then Refresh. This separate copy avoids
an already-open Desktop session overwriting file changes. The changed definitions
passed schema compatibility and field-binding checks; the map still needs a visual
check in Desktop. Desktop schema 2.14 is not yet published, so compatibility was
checked against the available 2.0 visual schema without changing file versions.
