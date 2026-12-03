# Salesman master

Imported from `CRT&TPP Sales-Depot List (3) (2) (2) (2).xlsx`, sheet `100+`.

- `salesman_master.csv`: 76 named employees and 8 vacancy entries.
- `employees.csv`: 67 unique exact-name matches to Telegram sender IDs. Employee IDs and Telegram IDs are different identifiers.
- `salesman_master_review.csv`: 9 employees whose accounts need confirmation. Candidates are suggestions only; reversed names and ambiguous accounts were not automatically linked.

`OVERALL LOCATION` is shown as responsible territory and `REGION` as master region. These describe the current assignment, not the actual location of a depot or a historical assignment. Raw visit region, district and GPS are preserved. Vacancy rows do not create salesperson mappings. Phone numbers and onboarding dates are not imported.

The dashboard attaches these mappings when reading saved visits, so existing visits also display the master fields. Updating employees.csv invalidates the dashboard source cache. Confirm account ownership before adding any reviewed sender mapping; keep sender_id unique. The original workbook is unchanged.
