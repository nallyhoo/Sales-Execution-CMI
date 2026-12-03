"""Attach explicit Telegram-to-employee mappings without changing visit geography."""
import csv
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent / 'reference' / 'employees.csv'

def reference_version():
    return (REFERENCE.stat().st_mtime_ns, REFERENCE.stat().st_size) if REFERENCE.exists() else (0, 0)

def enrich_master(df, path=REFERENCE):
    rows = df.copy()
    mappings = {}
    if Path(path).exists():
        with open(path, encoding='utf-8-sig', newline='') as stream:
            for item in csv.DictReader(stream):
                key = item.get('sender_id', '').strip()
                if not key:
                    continue
                if key in mappings:
                    raise ValueError('Duplicate Telegram sender ID in employee reference')
                mappings[key] = item
    keys = rows.sender_id.fillna('').astype(str).str.replace(r'\.0$', '', regex=True)
    for field, source in [('master_employee_id', 'employee_id'), ('master_salesman', 'salesman'),
                          ('master_region', 'master_region'), ('responsible_district', 'responsible_district')]:
        rows[field] = keys.map(lambda key: mappings.get(key, {}).get(source, '') or '')
    rows['master_match_status'] = rows.master_employee_id.map(lambda value: 'Linked' if value else 'Not linked')
    return rows
