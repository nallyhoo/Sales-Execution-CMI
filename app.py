"""Local sales execution dashboard: streamlit run app.py"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_data import ROOT, COLORS, csv_download, filtered, map_figure, read_source, location_gap_alerts, ongoing_visit_alerts
from dashboard_sync import SyncRunner, tick_sync

st.set_page_config(page_title='Sales execution · Cambodia', page_icon=':material/location_on:', layout='wide')


@st.cache_data(ttl=3600, max_entries=4, show_spinner=False)
def load(path, modified):
    return read_source(path)


@st.cache_data(ttl=3600, max_entries=8, show_spinner=False)
def gap_history(path, modified, minutes):
    data, _ = load(path, modified)
    return location_gap_alerts(data, minutes)


@st.cache_data(ttl=3600, max_entries=8, show_spinner=False)
def cached_map(data, style, outliers):
    return map_figure(data, style, outliers)


@st.cache_data(ttl=3600, max_entries=8, show_spinner=False)
def cached_csv(data):
    return csv_download(data)


@st.cache_resource
def sync_runner():
    return SyncRunner()


with st.sidebar:
    st.title(':material/explore: Field sales')
    st.caption('CAMBODIA · SALES EXECUTION')
    options = {}
    db = ROOT / 'data/sales_execution.db'
    if db.exists():
        options['Telegram database'] = db
    for path in sorted((ROOT / 'output').glob('*.xlsx'), reverse=True):
        if not path.name.startswith('~$'):
            options[path.name] = path
    if not options:
        st.error('No data found. Run python sales_pipeline.py sync first.')
        st.stop()
    source = st.selectbox('Data source', list(options), key='source', help='Database keeps your month-to-date history. Excel reports are individual snapshots.')
    source_path = options[source]
    view = st.segmented_control('Workspace', ['Overview', 'Visits', 'Alerts', 'Data quality'], default='Overview', key='workspace')
    threshold = st.number_input('Location gap warning (minutes)', min_value=1, max_value=1440, value=60, step=5)
    work_hours = st.selectbox('Follow-up hours (Cambodia)', ['08:00–17:00', '07:00–18:00', 'All day'])
    work_start, work_end = {'08:00–17:00': (8, 17), '07:00–18:00': (7, 18), 'All day': (0, 24)}[work_hours]
    st.divider()
    auto = st.toggle('Refresh display every 30 seconds', value=True)
    if st.button('Reload data', icon=':material/refresh:', width='stretch'):
        load.clear()
        gap_history.clear()
        cached_map.clear()
        cached_csv.clear()
    st.caption('Display refresh reads saved data. Use Sync Telegram to fetch new posts.')
    with st.expander('Sync Telegram', icon=':material/sync:', expanded=True):
        st.caption('Keep this app open during a sync. Stop any separate scraper/watch process first.')
        live = st.toggle('Auto-sync Telegram', value=False, disabled=source_path.suffix != '.db', key='live_sync')
        interval = st.selectbox('Sync interval', [5, 15, 30, 60], index=0,
                                format_func=lambda minutes: '1 hour' if minutes == 60 else f'{minutes} minutes')
        st.caption('Auto-sync polls while this browser tab is connected. It catches up missed days. Turning it off lets the current sync finish.')
        sync_scope = st.selectbox('Fetch range', ['Catch up / latest data', 'This month'])
        if st.button('Sync now', type='primary', width='stretch'):
            start = datetime.now(ZoneInfo('Asia/Phnom_Penh')).date().replace(day=1).isoformat() if sync_scope == 'This month' else None
            if sync_runner().start(start):
                st.toast('Telegram sync started. Watch progress below.')
            else:
                st.toast('A sync is already running.')
    st.divider()
    st.caption('Photo posts are candidate check-ins, not verified physical visits. GPS is matched by sender and time.')

st.title('Sales execution')
st.caption('Explore field activity, visit locations and data quality across your six regions.')


@st.fragment(run_every=30 if auto or live else None)
def dashboard():
    if live and source_path.suffix == '.db':
        tick_sync(sync_runner(), interval * 60)
    state, logs = sync_runner().status()
    if state == 'running':
        st.info('Telegram sync is running. Completed groups appear as the database updates.', icon=':material/sync:')
    elif state == 'success':
        st.success('Last app-started sync completed successfully.', icon=':material/check_circle:')
    elif state == 'failed':
        st.error('Sync incomplete. Some groups may be stale; inspect the log below.')
    if logs:
        with st.expander('Sync activity', expanded=state == 'failed'):
            st.code(logs, language=None)
    try:
        df, status = load(str(source_path), source_path.stat().st_mtime_ns)
    except Exception as error:
        st.error(f'Could not read this data source: {error}')
        return
    valid_dates = df.visit_date.dropna()
    if valid_dates.empty:
        st.info('No dated visits in this data source yet.')
        return
    if not status.empty:
        synced = pd.to_datetime(status.last_success_utc, utc=True).dt.tz_convert('Asia/Phnom_Penh')
        st.caption(f'{len(status)}/6 groups synced · Oldest successful sync: {synced.min():%d %b %Y, %H:%M} ICT · {len(df):,} records in source')
    else:
        st.caption(f'Excel snapshot · {len(df):,} records · Salespeople are identified by display name in this file')
    # Keys per source avoid carrying incompatible date ranges between Excel snapshots.
    token = source_path.name
    follow_latest = st.toggle('Follow latest data through today', value=True, key='follow_'+token)
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.3, 1, 1.6, 1.3])
        lo, hi = valid_dates.min().date(), valid_dates.max().date()
        hi = max(hi, datetime.now(ZoneInfo('Asia/Phnom_Penh')).date())
        with c1:
            dates = st.date_input('Visit dates', value=(max(lo, hi.replace(day=1)), hi), min_value=lo, max_value=hi,
                                  key=('latest_dates_'+token+hi.isoformat() if follow_latest else 'dates_'+token), disabled=follow_latest)
        with c2:
            regions = st.multiselect('Regions', sorted(df.region.unique()), placeholder='All regions', key='regions_'+token)
        with c3:
            people_df = df[df.region.isin(regions)] if regions else df
            people = st.multiselect('Salespeople', sorted(people_df.person_label.unique()), placeholder='All salespeople', key='people_'+token)
        with c4:
            quality = st.multiselect('GPS quality', sorted(df.coordinate_status.unique()), placeholder='All GPS statuses', key='quality_'+token)
    if len(dates) != 2:
        st.info('Select an end date to complete the range.')
        return
    search = st.text_input('Search visits', placeholder='Search depot, salesperson or contact…', key='search_'+token)
    selected = filtered(df, *dates, regions, people, quality, search)
    alerts = gap_history(str(source_path), source_path.stat().st_mtime_ns, threshold)
    visible_ids = set(selected.visit_id)
    alerts = alerts.loc[alerts.drop_visit_ids.map(lambda ids: bool(visible_ids.intersection(ids)))]
    now_local = pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None)
    ongoing = ongoing_visit_alerts(df, now_local, threshold, work_start, work_end)
    # Only person/region filters apply to today's call list. Historical search
    # and date filters must not hide a newer drop and manufacture an alert.
    if regions:
        ongoing = ongoing[ongoing.region.isin(regions)]
    if people:
        ongoing = ongoing[ongoing.person_label.isin(people)]
    coverage = pd.NaT
    if len(status) == 6 and 'window_end_utc' in status:
        ends = pd.to_datetime(status.window_end_utc, utc=True, errors='coerce')
        if ends.notna().all():
            coverage = ends.min().tz_convert('Asia/Phnom_Penh').tz_localize(None)
    fresh = pd.notna(coverage) and 0 <= (now_local - coverage).total_seconds() <= (interval + 2) * 60
    ongoing['Follow-up status'] = 'Sync needed — unconfirmed'
    if fresh:
        ongoing.loc[ongoing.due_at.lt(coverage), 'Follow-up status'] = 'Call to follow up'
    if source_path.suffix == '.db' and not ongoing.empty:
        st.warning(f'{len(ongoing)} salespeople have no newer saved GPS drop for over {threshold} minutes. See Today’s follow-up in Alerts.')
    total = len(selected)
    mapped = selected.coordinate_status.eq('Ready to map')
    missing = selected.coordinate_status.eq('Missing GPS')
    review = selected.coordinate_status.isin(['Invalid coordinates', 'Outside reporting area']) | selected.gps_status.eq('shared_pin_review')
    with st.container(horizontal=True):
        st.metric('Candidate check-ins', f'{total:,}', border=True)
        st.metric('Active salespeople', f'{selected.loc[selected.salesman.ne("Unknown"), "person_key"].nunique():,}', border=True)
        st.metric('Ready to map', f'{mapped.sum():,}', border=True)
        st.metric('Missing GPS', f'{missing.sum():,}', border=True)
        st.metric('Needs review', f'{review.sum():,}', border=True)
    if selected.empty and view != 'Alerts':
        st.info('No visits match these filters. Clear the search or broaden the date range.')
        return

    if not alerts.empty:
        st.warning(f'{len(alerts):,} location-drop gaps over {threshold} minutes across '
                   f'{alerts.person_key.nunique():,} salespeople. Open Alerts to review depots and times.',
                   icon=':material/warning:')

    if view == 'Alerts':
        st.subheader('Today’s follow-up', anchor=False)
        st.caption(f'Working hours: {work_hours} ICT. Timer starts at the latest GPS drop today and resets when a newer drop is synced. '
                   'This call list uses salesperson and region filters only. A missing GPS drop does not prove a missed visit.')
        if source_path.suffix != '.db':
            st.info('Choose Telegram database for ongoing follow-up alerts. Excel is a historical snapshot.')
        else:
            if not fresh:
                st.warning('Sync Telegram before calling: source coverage is stale or incomplete. Overdue entries are unconfirmed.')
            if pd.notna(coverage):
                st.caption(f'All six groups checked through {coverage:%d %b %Y %H:%M} ICT.')
            if not work_start <= now_local.hour < work_end:
                st.info('Outside follow-up hours. Historical depot-to-depot gaps remain below.')
            elif ongoing.empty:
                st.info('No overdue latest GPS drops found for today in the saved data. Salespeople with no GPS today are not included.')
            else:
                call_list = ongoing[['person_label', 'region', 'depot', 'location_time_local', 'due_at',
                                     'elapsed_minutes', 'overdue_minutes', 'Follow-up status', 'later_photo_without_new_gps']].rename(columns={
                    'person_label': 'Salesperson', 'region': 'Region', 'depot': 'Last depot',
                    'location_time_local': 'Last GPS (ICT)', 'due_at': 'Next GPS due (ICT)',
                    'elapsed_minutes': 'Minutes since GPS', 'overdue_minutes': 'Minutes overdue',
                    'later_photo_without_new_gps': 'Photo recorded after last GPS'})
                st.dataframe(call_list, hide_index=True)
                st.download_button('Download follow-up list', cached_csv(call_list), 'salesperson_follow_up.csv', 'text/csv')
        st.divider()
        st.subheader('Time between depot location drops', anchor=False)
        st.caption('Same salesperson, same ICT day, strictly greater than the threshold. Uses saved location-drop times, '
                   'not photo times. Shared timestamps count once. Filters apply to the arrival visit; '
                   'the previous drop comes from the full source history.')
        st.info('These are gaps between recorded GPS drops, not verified travel or time spent at a depot. '
                'Only locations matched to saved visits are available; unmatched Telegram pins are not monitored. Completed gaps stay here after the next GPS drop arrives.')
        unavailable = selected.location_time_local.isna() | ~selected.has_gps
        if unavailable.any():
            st.caption(f'{unavailable.sum():,} selected visits lack a usable location time or GPS pair and cannot be compared.')
        if alerts.empty:
            st.success(f'No completed location-drop gaps over {threshold} minutes in this selection.')
        else:
            display = alerts[['person_label', 'region', 'from_depot', 'from_time', 'depot',
                              'location_time_local', 'gap_minutes', 'from_latitude', 'from_longitude',
                              'latitude', 'longitude']].rename(columns={
                'person_label': 'Salesperson', 'region': 'Arrival region', 'from_depot': 'From depot',
                'from_time': 'Previous drop (ICT)', 'depot': 'To depot',
                'location_time_local': 'Next drop (ICT)', 'gap_minutes': 'Gap (minutes)'})
            for column in ['From depot', 'To depot']:
                display[column] = display[column].replace('', 'Unknown depot')
            st.dataframe(display, hide_index=True, height=460,
                         column_config={'Gap (minutes)': st.column_config.NumberColumn(format='%.1f')})
            st.download_button('Download gap alerts', cached_csv(display),
                               file_name='location_gap_alerts.csv', mime='text/csv')
    elif view == 'Overview':
        left, right = st.columns([1.7, 1])
        with left, st.container(border=True):
            st.subheader('Visit locations', anchor=False)
            a, b = st.columns([1, 1])
            style = a.selectbox('Map style', ['Light', 'Satellite', 'No basemap'], key='map_style')
            outliers = b.toggle('Include out-of-area points', value=False)
            styles = {'Light': 'carto-positron', 'Satellite': 'satellite', 'No basemap': 'white-bg'}
            st.plotly_chart(cached_map(selected, styles[style], outliers), key='visit_map', config={'scrollZoom': True})
            st.caption(f'{mapped.sum():,} coordinates within the reporting area. Points use latitude/longitude directly; no address lookup. Basemap tiles need internet.')
        with right, st.container(border=True):
            st.subheader('Check-ins by region', anchor=False)
            counts = selected.groupby('region').size().reset_index(name='Check-ins').sort_values('Check-ins')
            counts['Region'] = 'Region ' + counts.region
            chart = px.bar(counts, x='Check-ins', y='Region', orientation='h', text='Check-ins', color_discrete_sequence=COLORS, height=280)
            chart.update_layout(margin={'l': 0, 'r': 20, 't': 5, 'b': 0}, yaxis_title=None, xaxis_title=None)
            st.plotly_chart(chart, key='region_chart')
            st.subheader('Daily activity', anchor=False)
            daily = selected.groupby('visit_date').size().reindex(pd.date_range(*dates), fill_value=0).rename_axis('Date').reset_index(name='Check-ins')
            trend = px.area(daily, x='Date', y='Check-ins', color_discrete_sequence=COLORS, height=180)
            trend.update_layout(margin={'l': 0, 'r': 0, 't': 5, 'b': 0}, xaxis_title=None, yaxis_title=None)
            st.plotly_chart(trend, key='daily_chart')
        with st.container(border=True):
            st.subheader('Salesperson activity', anchor=False)
            summary = selected.groupby(['region', 'person_label']).agg(Check_ins=('visit_id', 'size'), With_GPS=('has_gps', 'sum')).reset_index()
            summary['GPS coverage'] = summary.With_GPS / summary.Check_ins
            summary = summary.rename(columns={'region': 'Region', 'person_label': 'Salesperson', 'Check_ins': 'Check-ins', 'With_GPS': 'With GPS'})
            st.dataframe(summary.sort_values('Check-ins', ascending=False), hide_index=True,
                column_config={'GPS coverage': st.column_config.ProgressColumn(format='percent', min_value=0, max_value=1)}, height=330)
    else:
        rows = selected if view == 'Visits' else selected[review | selected.depot.eq('') | missing]
        st.subheader('Visit explorer' if view == 'Visits' else 'Records needing attention', anchor=False)
        if view == 'Data quality':
            st.caption('Includes missing GPS, invalid/out-of-area coordinates, shared pins and empty depot names. Nothing is deleted from the source.')
            if not status.empty:
                with st.expander('Group sync timestamps (UTC)'):
                    st.dataframe(status, hide_index=True)
        columns = ['visit_time_local', 'region', 'salesman', 'depot', 'contact', 'latitude', 'longitude', 'coordinate_status', 'gps_status', 'visit_id']
        display = rows[columns].sort_values('visit_time_local', ascending=False).reset_index(drop=True)
        event = st.dataframe(display, hide_index=True, height=460, on_select='rerun', selection_mode='single-row', key='visit_table_'+view,
            column_config={'latitude': st.column_config.NumberColumn('Latitude', format='%.6f'),
                           'longitude': st.column_config.NumberColumn('Longitude', format='%.6f'),
                           'visit_time_local': st.column_config.DatetimeColumn('Visit time (ICT)', format='DD MMM YYYY HH:mm')})
        if event.selection.rows:
            index = event.selection.rows[0]
            if index < len(display):
                row = display.iloc[index]
                st.write(f'**{row.salesman}** · {row.depot or "No depot caption"}')
                st.write(f'Latitude: {row.latitude} · Longitude: {row.longitude} · {row.coordinate_status}')
    st.download_button('Download filtered visits', data=cached_csv(selected.drop(columns=['person_key', 'person_label'])),
        file_name=f'sales_visits_{dates[0]}_{dates[1]}.csv', mime='text/csv', icon=':material/download:')


dashboard()
