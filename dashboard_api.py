"""Local React dashboard API. Run: python -m uvicorn dashboard_api:app --host 127.0.0.1 --port 8502"""
import json
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo
from typing import Literal
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from dashboard_data import ROOT, read_source, filtered, location_gap_alerts, ongoing_visit_alerts, csv_download
from dashboard_sync import SyncRunner, tick_sync
from daily_depot import daily_rows, daily_summary
from salesman_reference import reference_version
from trip_batch import TripBatch
from salesman_master_api import router as master_router
trip_batch=TripBatch()

runner = SyncRunner()
settings = {'enabled': False, 'minutes': 5}
settings_lock = threading.Lock()
scheduler_error = ''
live_until = 0.0
live_interval_seconds = 900

@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    def worker():
        global scheduler_error
        while not stop.wait(5):
            with settings_lock:
                enabled, minutes = settings['enabled'], settings['minutes']
                is_live = time.monotonic() < live_until
                seconds = live_interval_seconds if is_live else minutes * 60
                enabled = enabled or is_live
            if enabled:
                try:
                    tick_sync(runner, seconds, today().isoformat() if is_live else None)
                    scheduler_error = ''
                except Exception as exc:
                    scheduler_error = f'Automatic sync could not start ({type(exc).__name__}). Use Sync now or check the session.'
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(timeout=6)

app = FastAPI(title='Field Sales', lifespan=lifespan)
app.include_router(master_router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])

@app.middleware('http')
async def local_mutations(request: Request, call_next):
    if request.method == 'POST' and request.headers.get('x-field-sales') != 'local':
        return Response('Missing local client header', status_code=403)
    return await call_next(request)

def sources():
    options = {'database': ROOT / 'data/sales_execution.db'}
    options.update({p.name: p for p in (ROOT/'output').glob('*.xlsx') if not p.name.startswith('~$')})
    return {k:v for k,v in options.items() if v.exists()}

@lru_cache(maxsize=4)
def snapshot(path, version):
    df, status = read_source(path)
    from visit_classification import apply
    return apply(df,path), status

@lru_cache(maxsize=8)
def history(path, version, threshold):
    df=snapshot(path,version)[0]
    return location_gap_alerts(df.loc[df.visit_kind.eq('visit')], threshold)

def source_data(source):
    path = sources().get(source)
    if path is None:
        raise HTTPException(404, 'Source not found')
    from visit_classification import version as classification_version
    version = (path.stat().st_mtime_ns, path.stat().st_size, *reference_version(),*classification_version())
    df,status=snapshot(str(path), version)
    return path, version, df.loc[df.visit_kind.eq('visit')].copy(),status

@app.get('/api/staff-notices')
def staff_notices(day:date|None=None,kind:Literal['all','visit','notice','review']='all'):
    path,version,_,_=source_data('database')
    df=snapshot(str(path),version)[0]
    selected=day or today()
    df=df.loc[df.visit_date.eq(pd.Timestamp(selected))]
    counts=df.visit_kind.value_counts().to_dict()
    if kind!='all':df=df.loc[df.visit_kind.eq(kind)]
    cols=['visit_id','sender_id','salesman','region','depot','visit_time_local','coordinate_status','visit_kind','classification_reason','manual_classification']
    return {'rows':records(df.sort_values('visit_time_local')[cols]),'counts':counts}

class VisitClassification(BaseModel):
    visit_id:str=Field(min_length=1,max_length=150)
    kind:Literal['visit','notice','review','auto']
    note:str=Field(default='',max_length=2000)

@app.post('/api/visit-classification')
def set_visit_classification(body:VisitClassification):
    from visit_classification import save
    path,version,_,_=source_data('database')
    df=snapshot(str(path),version)[0]
    if not df.visit_id.astype(str).eq(body.visit_id).any():raise HTTPException(404,'Record not found')
    save(str(path),body.visit_id,body.kind,body.note)
    snapshot.cache_clear();history.cache_clear()
    return {'ok':True}

def records(df):
    return json.loads(df.to_json(orient='records', date_format='iso'))

def today():
    return datetime.now(ZoneInfo('Asia/Phnom_Penh')).date()

@app.get('/api/meta')
def meta(source: str = 'database'):
    _, version, df, status = source_data(source)
    return {'sources': [{'id':k, 'label':'Telegram database' if k=='database' else k} for k in sources()],
            'regions': sorted(df.region.unique()), 'people': sorted(df.person_label.unique()),
            'today':today().isoformat(), 'start':today().replace(day=1).isoformat(),
            'version':str(version), 'sync':records(status), 'total':len(df)}

@app.get('/api/status')
def sync_status():
    state, log = runner.status()
    return {'state':'failed' if scheduler_error else state, 'log':scheduler_error or log, **settings}

class SyncSettings(BaseModel):
    enabled: bool
    minutes: int = 5

@app.post('/api/auto-sync')
def auto_sync(body: SyncSettings):
    if body.minutes not in [5,15,30,60]:
        raise HTTPException(422, 'Choose 5, 15, 30 or 60 minutes')
    with settings_lock:
        settings.update(body.model_dump())
    return sync_status()

class SyncRequest(BaseModel):
    month: bool = False
    scope: Literal['latest', 'month', 'three_months', 'custom'] | None = None
    start_date: date | None = None
    end_date: date | None = None


class LiveMode(BaseModel):
    enabled: bool
    interval_seconds: int = 900


@app.post('/api/live-mode')
def live_mode(body: LiveMode):
    global live_until, live_interval_seconds
    if body.interval_seconds not in (15, 900):
        raise HTTPException(422, 'Live interval must be 15 seconds or 15 minutes')
    with settings_lock:
        was_live = time.monotonic() < live_until
        live_until = time.monotonic() + 90 if body.enabled else 0
        live_interval_seconds = body.interval_seconds
    if body.enabled and not was_live:
        with runner.lock:
            runner.next_auto_sync = time.monotonic() + body.interval_seconds
        try:
            runner.start(today().isoformat())
        except Exception:
            with settings_lock:
                live_until = 0
            raise HTTPException(503, 'Could not start today’s scrape. Check the Telegram session and try again.')
    return {'enabled': body.enabled, 'interval_seconds': body.interval_seconds}


def local_now():
    return pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None)

@app.post('/api/sync')
def start_sync(body: SyncRequest):
    global live_until
    scope = body.scope or ('month' if body.month else 'latest')
    end = today()
    start = None
    if scope == 'month':
        start = end.replace(day=1)
    elif scope == 'three_months':
        start = (pd.Timestamp(end) - pd.DateOffset(months=3)).date()
    elif scope == 'custom':
        if not body.start_date or not body.end_date:
            raise HTTPException(422, 'Select both start and end dates')
        start, end = body.start_date, body.end_date
        if start > end:
            raise HTTPException(422, 'Start date must be on or before end date')
        if end > today():
            raise HTTPException(422, 'End date cannot be in the future')
    # UI dates are inclusive. The scraper's --end is an exclusive boundary.
    if scope == 'custom' and end < today():
        started = runner.start(start.isoformat(), end_date=(end + timedelta(days=1)).isoformat())
    else:
        started = runner.start(start.isoformat() if start else None)
    if not started:
        raise HTTPException(409, 'A sync is already running')
    if scope in ('three_months', 'custom'):
        with settings_lock:
            live_until = 0
    return {**sync_status(), 'range_start': start.isoformat() if start else None,
            'range_end': end.isoformat(), 'scope': scope}

@app.get('/api/dashboard')
def dashboard(source: str='database', start: date | None=None, end: date | None=None,
              region: str='', person: str='', search: str='', quality: str='',
              threshold: int=Query(60, ge=1, le=1440), page: int=Query(1,ge=1), view: str='overview'):
    path, version, df, status = source_data(source)
    start, end = start or today().replace(day=1), end or today()
    if start > end:
        raise HTTPException(422, 'Start date must be before end date')
    selected = filtered(df, start, end, [region] if region else [], [person] if person else [], [quality] if quality else [], search)
    review = selected.coordinate_status.ne('Ready to map') | selected.gps_status.eq('shared_pin_review') | selected.depot.eq('')
    rows = selected[review] if view == 'quality' else selected
    cols=['visit_id','visit_time_local','salesman','region','depot','latitude','longitude','coordinate_status','gps_status']
    ordered = rows.sort_values('visit_time_local', ascending=False)
    points=selected[selected.coordinate_status.eq('Ready to map')]
    result={'total':len(selected), 'people':selected.loc[selected.salesman.ne('Unknown'),'person_key'].nunique(), 'gps':len(points),
            'missing':int(selected.coordinate_status.eq('Missing GPS').sum()), 'review':int(review.sum()),
            'rows':records(ordered.iloc[(page-1)*100:page*100][cols]), 'row_count':len(rows),
            'regions':records(selected.groupby('region').size().reset_index(name='count')),
            'daily':records(selected.groupby('visit_date').size().reset_index(name='count')),
            'version':str(version)}
    if not status.empty:
        checked = pd.to_datetime(status.window_end_utc, utc=True, errors='coerce').min()
        result['synced_through'] = checked.tz_convert('Asia/Phnom_Penh').isoformat() if pd.notna(checked) else None
    if view == 'overview':
        result['points']=records(points[['latitude','longitude','salesman','depot','region','visit_time_local']])
    if view == 'alerts':
        gaps=history(str(path),version,threshold)
        ids=set(selected.visit_id)
        gaps=gaps[gaps.drop_visit_ids.map(lambda x:bool(ids.intersection(x)))]
        now=pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None)
        ongoing=ongoing_visit_alerts(df,now,threshold,8,17)
        from team_tracking import actions
        latest_pauses = {}
        for entry in actions():
            if entry['kind'] == 'Pause alerts':
                latest_pauses.setdefault(entry['employee_id'], entry)
        paused = {employee for employee, entry in latest_pauses.items()
                  if entry['until_time'] and pd.Timestamp(entry['created_at']) <= now < pd.Timestamp(entry['until_time'])}
        if 'master_employee_id' in ongoing:
            ongoing = ongoing.loc[~ongoing.master_employee_id.isin(paused)].copy()

        if region: ongoing=ongoing[ongoing.region.eq(region)]
        if person: ongoing=ongoing[ongoing.person_label.eq(person)]
        coverage=pd.NaT
        if len(status)==6:
            times=pd.to_datetime(status.window_end_utc,utc=True,errors='coerce')
            if times.notna().all(): coverage=times.min().tz_convert('Asia/Phnom_Penh').tz_localize(None)
        fresh=pd.notna(coverage) and 0 <= (now-coverage).total_seconds() <= (settings['minutes']+2)*60
        ongoing['follow_up']='Sync needed — unconfirmed'
        if fresh: ongoing.loc[ongoing.due_at.lt(coverage),'follow_up']='Call to follow up'
        result.update(gaps=records(gaps[['person_label','region','from_depot','from_time','depot','location_time_local','gap_minutes']]),
                      ongoing=records(ongoing[['person_label','region','depot','location_time_local','due_at','elapsed_minutes','follow_up']]) if source=='database' else [],
                      fresh=bool(fresh), coverage=str(coverage) if pd.notna(coverage) else None,
                      working=8<=now.hour<17)
    return result

@app.get('/api/live')
def live_visits(region: str = '', person: str = ''):
    _, version, df, status = source_data('database')
    now = local_now()
    # Live means today only. Do not misrepresent yesterday's locations as current.
    visits = df.loc[df.visit_time_local.between(now.normalize(), now)].copy()
    if region:
        visits = visits[visits.region.eq(region)]
    if person:
        visits = visits[visits.person_label.eq(person)]
    cols = ['visit_id', 'person_key', 'person_label', 'salesman', 'region', 'depot',
            'visit_time_local', 'location_time_local', 'latitude', 'longitude', 'coordinate_status']
    ordered = visits.sort_values(['visit_time_local', 'visit_id'], ascending=False)
    latest = ordered.drop_duplicates('person_key').copy()
    latest['minutes_since_visit'] = ((now - latest.visit_time_local).dt.total_seconds() / 60).round(1)
    # Latest known GPS may precede a newer photo without GPS; expose its own timestamp.
    gps = visits.loc[visits.coordinate_status.eq('Ready to map') &
                     visits.location_time_local.between(now.normalize(), now)]
    gps = gps.sort_values(['location_time_local', 'visit_id'], ascending=False).drop_duplicates('person_key')
    coverage = pd.NaT
    if len(status) == 6:
        ends = pd.to_datetime(status.window_end_utc, utc=True, errors='coerce')
        if ends.notna().all():
            coverage = ends.min().tz_convert('Asia/Phnom_Penh').tz_localize(None)
    fresh = pd.notna(coverage) and 0 <= (now - coverage).total_seconds() <= (settings['minutes'] + 2) * 60
    return {'day': today().isoformat(), 'checked_at': now.isoformat(), 'version': str(version),
            'total': len(visits), 'people': int(visits.loc[visits.salesman.ne('Unknown'), 'person_key'].nunique()),
            'feed': records(ordered.head(100)[cols]), 'latest': records(latest[cols + ['minutes_since_visit']]),
            'points': records(gps[cols]), 'visit_ids': ordered.visit_id.tolist(),
            'fresh': bool(fresh), 'coverage': coverage.isoformat() if pd.notna(coverage) else None,
            'auto_sync': settings['enabled'], 'interval': settings['minutes'],
            'live_sync': time.monotonic() < live_until}


@app.get('/api/daily-depots')
def daily_depots(source: str = 'database', day: date | None = None):
    _, version, df, status = source_data(source)
    dates = sorted(df.visit_date.dropna().dt.strftime('%Y-%m-%d').unique().tolist(), reverse=True)
    selected_day = day or today()
    rows = daily_rows(df.loc[df.visit_date.eq(pd.Timestamp(selected_day))])
    cols = ['visit_id', 'person_key', 'person_label', 'salesman', 'region', 'depot',
            'visit_time_local', 'location_time_local', 'latitude', 'longitude', 'coordinate_status', 'has_gps',
            'master_employee_id', 'master_salesman', 'master_region', 'responsible_district', 'master_match_status']
    from team_tracking import visit_journey
    day_end = min(pd.Timestamp(selected_day) + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1), pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None))
    journeys = {str(key): visit_journey(group, day_end) for key, group in rows.groupby('person_key') if key != 'name:Unknown'}
    return {'journeys': journeys, 'source': source, 'day': selected_day.isoformat(), 'dates': dates, 'rows': records(rows[cols]),
            'summary': daily_summary(rows), 'version': str(version)}

@app.get('/api/daily-trip')
def daily_trip(day:date|None=None):
    from daily_trip import trip_people
    _,version,df,_=source_data('database')
    selected=day or today()
    return {'day':selected.isoformat(),'people':trip_people(df,selected),'version':str(version)}

class TripBatchRequest(BaseModel):
    start:date
    end:date
    region:str=''
    farthest:bool=False

@app.post('/api/trip-batch')
def start_trip_batch(body:TripBatchRequest):
    if body.start>body.end or body.end>today() or (body.end-body.start).days>365:raise HTTPException(422,'Select a past or current range of up to one year')
    if body.region not in ('','1','2','3','4','5','6'):raise HTTPException(422,'Unknown region')
    from road_routing import routing_config
    if not routing_config()['enabled']:raise HTTPException(422,'Road routing is not configured')
    _,_,df,_=source_data('database')
    try:trip_batch.start(df,body.start.isoformat(),body.end.isoformat(),body.region,body.farthest)
    except ValueError as exc:raise HTTPException(409,str(exc))
    return trip_batch.status()

@app.get('/api/trip-batch')
def get_trip_batch(rate:float|None=Query(default=None,ge=0,le=1000)):
    return trip_batch.status(rate)

@app.post('/api/trip-batch/cancel')
def cancel_trip_batch():
    trip_batch.cancel.set()
    return {'ok':True}

@app.post('/api/trip-batch/resume')
def resume_trip_batch():
    try:trip_batch.resume()
    except ValueError as exc:raise HTTPException(409,str(exc))
    return trip_batch.status()

@app.get('/api/trip-batch/export')
def export_trip_batch(level:Literal['daily','monthly']='daily',rate:float|None=Query(default=None,ge=0,le=1000)):
    result=trip_batch.status(rate)
    rows=result['monthly'] if level=='monthly' else result['rows']
    data=pd.DataFrame(rows)
    if not data.empty:
        data['batch_state']=result['state'];data['requested_start']=result.get('start');data['requested_end']=result.get('end')
        if level=='daily':data['fuel_cost_usd']=data.total_km*rate if rate is not None else None
        data['fuel_rate_usd_per_km']=rate
        if level=='daily':
            data=data.sort_values(['day','region','salesman'])
            data['day']=pd.to_datetime(data['day']).dt.strftime('%d/%m/%Y')
            first=['day','region','salesman','total_km','visits','complete','known_segment_km']
            data=data[first+[c for c in data.columns if c not in first]].rename(columns={
                'day':'Date','region':'Region','salesman':'Salesman','total_km':'Day Trip (km)',
                'visits':'Visits','complete':'Complete estimate','known_segment_km':'Known segment km'})
    return Response(csv_download(data),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="trip_{level}_{result.get("start", "")}_{result.get("end", "")}.csv"'})


class FollowUpAction(BaseModel):
    employee_id: str
    kind: Literal['Called', 'No answer', 'Note', 'Pause alerts']
    note: str = Field(min_length=1, max_length=2000)
    pause_minutes: int = Field(default=60, ge=0, le=540)

@app.get('/api/team')
def team():
    from team_tracking import team_status, read_csv, actions
    _, _, df, sync = source_data('database')
    now = pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None)
    interval = 15 if time.monotonic() < live_until else settings['minutes']
    return team_status(df, sync, read_csv('salesman_master.csv'), read_csv('employees.csv'), actions(), now, interval)

@app.post('/api/team/actions')
def team_action(body: FollowUpAction):
    from team_tracking import read_csv, save_action
    if body.employee_id not in {r['employee_id'] for r in read_csv('salesman_master.csv') if r['status']=='Employee'}:
        raise HTTPException(404, 'Employee not found')
    if not body.note.strip():
        raise HTTPException(422, 'Enter a follow-up note or exception reason')
    now = pd.Timestamp.now(tz='Asia/Phnom_Penh').tz_localize(None)
    until = min(now + pd.Timedelta(minutes=body.pause_minutes), now.normalize()+pd.Timedelta(hours=17)) if body.kind=='Pause alerts' else None
    return {'id':save_action(body.employee_id, body.kind, body.note.strip(), now, until.isoformat() if until is not None else None)}


class RoadRouteRequest(BaseModel):
    start_lat: float = Field(ge=9, le=16, allow_inf_nan=False)
    start_lon: float = Field(ge=101, le=109, allow_inf_nan=False)
    end_lat: float = Field(ge=9, le=16, allow_inf_nan=False)
    end_lon: float = Field(ge=101, le=109, allow_inf_nan=False)

@app.get('/api/road-routing')
def road_routing_status():
    from road_routing import routing_config
    config = routing_config()
    return {'enabled':config['enabled'], 'provider':config['provider']}

@app.post('/api/road-route')
def route_road(body: RoadRouteRequest):
    from road_routing import road_route
    try:
        return road_route(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception:
        raise HTTPException(503, 'Road routing unavailable. Try again later.')


def _load_orders(start: date | None = None, end: date | None = None):
    from order_reports import read_orders, report_supervisor
    from team_tracking import read_csv
    start = start or today()-timedelta(days=7)
    end = end or today()
    if start > end:
        raise HTTPException(422, 'Start date must not be after end date')
    rows = read_orders(start.isoformat(), end.isoformat())
    employees = {r['sender_id']:r for r in read_csv('employees.csv')}
    for row in rows:
        emp=employees.get(row['sender_id'],{})
        row['employee_id']=emp.get('employee_id','')
        row['master_salesman']=emp.get('salesman','')
        row['is_supervisor']=report_supervisor(row['sender_id'],row['master_salesman'] or row['salesman'])
    return start, end, rows


def order_coverage(start,end,rows):
    from order_reports import roster_coverage
    from team_tracking import read_csv
    _,_,visits,_=source_data('database')
    result=roster_coverage(visits,rows,start,end,read_csv('salesman_master.csv'),
                           read_csv('employees.csv'),read_csv('report_exempt_supervisors.csv'))
    exempt={s for p in result['rows'] if p['status']=='exempt' for s in p['sender_id'].split(', ')}
    for row in rows:
        if row['sender_id'] in exempt:row['is_supervisor']=True
    return result


@app.get('/api/orders')
def daily_orders(start: date | None = None, end: date | None = None):
    start, end, rows = _load_orders(start, end)
    coverage = order_coverage(start,end,rows)
    return {'rows':rows,'coverage':coverage,'today':today().isoformat(), 'start':start.isoformat(),'end':end.isoformat()}


@app.get('/api/orders/export')
def export_orders(start: date | None = None, end: date | None = None, region: str = '', search: str = '', review: bool = False):
    from order_reports import orders_excel_export
    start, end, rows = _load_orders(start, end)
    q = search.strip().lower()
    filtered_rows = [
        r for r in rows
        if (not region or str(r.get('region', '')) == region)
        and (not review or r.get('issues'))
        and (not q or q in f"{r.get('master_salesman','')} {r.get('salesman','')} {r.get('reported_name','')} {r.get('employee_id','')}".lower())
    ]
    coverage=order_coverage(start,end,rows)
    for key in ('rows','unmatched'):
        coverage[key]=[r for r in coverage[key] if (not region or r['region']==region)
                       and q in (r['salesman']+' '+r['employee_id']).lower()]
    payload = orders_excel_export(filtered_rows, start=start.isoformat(), end=end.isoformat(),coverage=coverage)
    filename = f'order_reports_{start.isoformat()}_to_{end.isoformat()}.xlsx'
    return Response(
        payload,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


@app.get('/api/export')
def export(source:str='database', start:date|None=None,end:date|None=None,region:str='',person:str='',search:str='',quality:str=''):
    _,_,df,_=source_data(source)
    rows=filtered(df,start or today().replace(day=1),end or today(),[region] if region else [],[person] if person else [],[quality] if quality else [],search)
    return Response(csv_download(rows.drop(columns=['person_key','person_label'])),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="sales_visits.csv"'})

if (ROOT/'web/dist').exists():
    app.mount('/',StaticFiles(directory=ROOT/'web/dist',html=True),name='frontend')
