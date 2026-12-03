"""Daily depot reporting using existing scraped visit fields."""
def daily_rows(df):
    rows=df.copy()
    rows['depot']=rows.depot.fillna('').astype(str).str.strip()
    for field in ('master_employee_id', 'master_salesman', 'master_region', 'responsible_district', 'master_match_status'):
        if field not in rows:
            rows[field] = ''
    return rows

def daily_summary(rows):
    names=rows.depot.str.strip().str.casefold()
    return {'total':len(rows),
            'people':int(rows.loc[rows.salesman.ne('Unknown'),'person_key'].nunique()),
            'depots':int(names[names.ne('')].nunique()),
            'gps':int(rows.has_gps.sum()),
            'missing':int(rows.coordinate_status.eq('Missing GPS').sum())}
