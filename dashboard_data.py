"""Read-only dashboard data preparation and coordinate plotting."""
from pathlib import Path
import sqlite3
import pandas as pd
import plotly.express as px
from salesman_reference import enrich_master

ROOT = Path(__file__).resolve().parent
COLORS = ['#1677E8', '#16A89A', '#7B61CF', '#F2A33B', '#E06666', '#375B7D']


def normalize(raw):
    df = raw.copy()
    df.columns = [str(c).strip().lower().replace(' ', '_') for c in df.columns]
    df = df.rename(columns={'date': 'visit_date', 'visit_time': 'time_text'})
    required = {'visit_date', 'latitude', 'longitude', 'salesman', 'region'}
    if missing := required.difference(df.columns):
        raise ValueError('Missing columns: ' + ', '.join(sorted(missing)))
    for c in ('latitude', 'longitude'):
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df['visit_date'] = pd.to_datetime(df['visit_date'], errors='coerce').dt.normalize()
    if 'visit_time_local' not in df:
        times = df.get('time_text', pd.Series('00:00', index=df.index)).fillna('00:00').astype(str)
        df['visit_time_local'] = pd.to_datetime(df['visit_date'].dt.strftime('%Y-%m-%d') + ' ' + times, errors='coerce')
    else:
        df['visit_time_local'] = pd.to_datetime(df['visit_time_local'], errors='coerce')
    if 'location_time_local' in df:
        df['location_time_local'] = pd.to_datetime(df['location_time_local'], errors='coerce', format='mixed')
    else:
        times = df.get('location_time', pd.Series('', index=df.index)).fillna('').astype(str).str.strip()
        df['location_time_local'] = pd.to_datetime(
            (df['visit_date'].dt.strftime('%Y-%m-%d') + ' ' + times).where(times.ne('')),
            errors='coerce', format='mixed')
    for c in ('salesman', 'depot', 'contact', 'sender_id', 'gps_status', 'bu'):
        if c not in df:
            df[c] = ''
        df[c] = df[c].fillna('').astype(str).str.strip()
    df['salesman'] = df['salesman'].replace('', 'Unknown')
    df['region'] = df['region'].astype('string').str.replace(r'\.0$', '', regex=True).fillna('Unknown')
    if 'visit_id' not in df:
        df['visit_id'] = ['excel-row-' + str(i+2) for i in range(len(df))]
    if df['visit_id'].duplicated().any():
        raise ValueError('Duplicate visit IDs in source. Resolve before counting visits.')
    df['person_key'] = df['sender_id'].where(df['sender_id'].ne(''), 'name:' + df['salesman'])
    df['person_label'] = df['salesman'] + df['sender_id'].map(lambda x: f' · {x}' if x else '')
    present = df.latitude.notna() & df.longitude.notna()
    valid = present & df.latitude.between(-90, 90) & df.longitude.between(-180, 180)
    local = valid & df.latitude.between(9, 16) & df.longitude.between(101, 109)
    df['coordinate_status'] = 'Missing GPS'
    df.loc[present & ~valid, 'coordinate_status'] = 'Invalid coordinates'
    df.loc[valid & ~local, 'coordinate_status'] = 'Outside reporting area'
    df.loc[local, 'coordinate_status'] = 'Ready to map'
    df['has_gps'] = valid
    return df


def read_source(path):
    path = Path(path)
    status = pd.DataFrame()
    if path.suffix == '.db':
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5) as conn:
            df = pd.read_sql_query('SELECT * FROM sales_visits', conn)
            status = pd.read_sql_query('SELECT * FROM sync_state', conn)
    elif path.suffix == '.xlsx':
        df = pd.read_excel(path, sheet_name='Visits', dtype={'Contact': str, 'sender_id': str})
    else:
        df = pd.read_csv(path, dtype={'contact': str, 'sender_id': str})
    return enrich_master(normalize(df)), status


def filtered(df, start, end, regions=(), people=(), statuses=(), search=''):
    mask = df.visit_date.between(pd.Timestamp(start), pd.Timestamp(end))
    for col, values in [('region', regions), ('person_label', people), ('coordinate_status', statuses)]:
        if values:
            mask &= df[col].isin(values)
    if search.strip():
        mask &= (df['salesman'] + ' ' + df['depot'] + ' ' + df['contact']).str.contains(search.strip(), case=False, regex=False)
    return df.loc[mask].copy()


def location_gap_alerts(df, threshold_minutes=60, visible_ids=None):
    """Compare saved GPS drops before filtering; never bridge days or people."""
    drops = df.loc[df.location_time_local.notna() & df.has_gps &
                   ~(df.sender_id.eq('') & df.salesman.eq('Unknown'))].copy()
    drops = drops.sort_values(['location_time_local', 'visit_id'])
    # Several candidate photo visits can share one GPS drop. Keep their IDs
    # together so filtering any of those visits still finds the same interval.
    keys = ['person_key', 'location_time_local']
    members = drops.groupby(keys).visit_id.agg(list)
    drops = drops.drop_duplicates(keys).set_index(keys)
    drops['drop_visit_ids'] = members
    drops = drops.reset_index()
    drops['location_day'] = drops.location_time_local.dt.normalize()
    groups = drops.groupby(['person_key', 'location_day'], sort=False)
    for source, target in [('location_time_local', 'from_time'), ('depot', 'from_depot'),
                           ('visit_id', 'from_visit_id'), ('latitude', 'from_latitude'),
                           ('longitude', 'from_longitude')]:
        drops[target] = groups[source].shift()
    drops['gap_minutes'] = (drops.location_time_local - drops.from_time).dt.total_seconds() / 60
    alerts = drops.loc[drops.gap_minutes.gt(threshold_minutes)].copy()
    if visible_ids is not None:
        visible_ids = set(visible_ids)
        alerts = alerts.loc[alerts.drop_visit_ids.map(lambda ids: bool(visible_ids.intersection(ids)))]
    return alerts.sort_values('gap_minutes', ascending=False).reset_index(drop=True)


def ongoing_visit_alerts(df, now, threshold_minutes=60, work_start=8, work_end=17):
    """Today's latest GPS per person, computed before any dashboard filters."""
    now = pd.Timestamp(now)
    if now.tzinfo is not None:
        now = now.tz_convert('Asia/Phnom_Penh').tz_localize(None)
    drops = df.loc[df.has_gps & df.location_time_local.notna() &
                   df.location_time_local.between(now.normalize(), now) &
                   ~(df.sender_id.eq('') & df.salesman.eq('Unknown'))].copy()
    latest = drops.sort_values(['location_time_local', 'visit_id']).drop_duplicates('person_key', keep='last')
    latest['due_at'] = latest.location_time_local + pd.to_timedelta(threshold_minutes, unit='m')
    latest['elapsed_minutes'] = (now - latest.location_time_local).dt.total_seconds() / 60
    latest['overdue_minutes'] = (now - latest.due_at).dt.total_seconds() / 60
    # A later photo without GPS is useful follow-up context, not a new GPS drop.
    photo_times = df.groupby('person_key').visit_time_local.max()
    latest['later_photo_without_new_gps'] = latest.person_key.map(photo_times).gt(latest.location_time_local)
    if not work_start <= now.hour < work_end:
        return latest.iloc[:0]
    return latest.loc[latest.elapsed_minutes.gt(threshold_minutes)].sort_values('elapsed_minutes', ascending=False)


def map_figure(df, style='carto-positron', include_outliers=False):
    points = df[df.has_gps if include_outliers else df.coordinate_status.eq('Ready to map')].copy()
    points['time_label'] = points.visit_time_local.dt.strftime('%d %b %H:%M').fillna('Unknown')
    fig = px.scatter_map(points, lat='latitude', lon='longitude', color='region',
        color_discrete_sequence=COLORS, hover_name='salesman',
        hover_data={'depot': True, 'time_label': True, 'latitude': ':.6f', 'longitude': ':.6f', 'region': True},
        custom_data=['visit_id'], zoom=5.5, center={'lat': 12.55, 'lon': 104.8},
        map_style=style, height=510, labels={'region': 'Region', 'time_label': 'Visit time', 'depot': 'Depot'})
    fig.update_traces(marker={'size': 9, 'opacity': .78})
    fig.update_layout(margin={'l': 0, 'r': 0, 't': 0, 'b': 0},
        legend={'orientation': 'h', 'y': 1.02, 'x': 0, 'title_text': 'Region'},
        uirevision='sales-gps-map-' + style)
    return fig


def csv_download(df):
    # CSV opened in Excel should not interpret captions as formulas.
    output = df.copy()
    for c in output.select_dtypes(include=['object', 'string']).columns:
        output[c] = output[c].map(lambda v: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@', '\t', '\r')) else v)
    return output.to_csv(index=False).encode('utf-8-sig')
