"""Roster-based daily status and local follow-up audit log."""
from contextlib import closing
import csv
import sqlite3
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parent
STORE = ROOT / 'data/follow_up.db'

def read_csv(name):
    with (ROOT / 'reference' / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def actions(path=STORE):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY, employee_id TEXT NOT NULL, created_at TEXT NOT NULL, kind TEXT NOT NULL, note TEXT NOT NULL, until_time TEXT)')
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute('SELECT * FROM actions ORDER BY id DESC')]

def save_action(employee_id, kind, note, now, until_time=None, path=STORE):
    actions(path)
    with closing(sqlite3.connect(path)) as db, db:
        cursor = db.execute('INSERT INTO actions(employee_id,created_at,kind,note,until_time) VALUES (?,?,?,?,?)',
                           (employee_id, now.isoformat(), kind, note, until_time))
        return cursor.lastrowid

def visit_journey(visits, now):
    """Distinct GPS drops per sender today; never imply a continuous travel path."""
    drops = visits.loc[visits.has_gps & visits.location_time_local.between(now.normalize(), now)].copy()
    drops = drops.sort_values(['location_time_local', 'visit_id'])
    keys = ['sender_id', 'location_time_local']
    points = []
    previous = {}
    for (sender, timestamp), group in drops.groupby(keys, sort=False):
        row = group.iloc[0]
        conflict = len(group[['latitude', 'longitude']].drop_duplicates()) > 1
        prior = previous.get(sender)
        minutes = (timestamp - prior['timestamp']).total_seconds() / 60 if prior else None
        mappable = bool(not conflict and row.coordinate_status == 'Ready to map')
        point = {'id':str(row.visit_id), 'sequence':len(points)+1, 'sender_id':str(sender),
                 'visit_ids':[str(v) for v in group.visit_id], 'depot':row.depot, 'gps':timestamp.isoformat(), 'latitude':float(row.latitude),
                 'longitude':float(row.longitude), 'mappable':mappable, 'check_ins':len(group),
                 'status':'Conflicting coordinates for one GPS time' if conflict else row.coordinate_status,
                 'gap_minutes':round(minutes, 1) if minutes is not None else None,
                 'long_gap':bool(minutes is not None and minutes > 60),
                 'previous_id':prior['id'] if prior else None,
                 'connect':bool(prior and prior['mappable'] and mappable)}
        points.append(point)
        previous[sender] = {**point, 'timestamp':timestamp}
    return points

def team_status(df, sync, roster, links, log, now, interval=15):
    now = pd.Timestamp(now)
    if now.tzinfo: now = now.tz_convert('Asia/Phnom_Penh').tz_localize(None)
    working = 8 <= now.hour < 17
    coverage = pd.NaT
    if len(sync) == 6 and 'window_end_utc' in sync:
        times = pd.to_datetime(sync.window_end_utc, utc=True, errors='coerce')
        if times.notna().all(): coverage = times.min().tz_convert('Asia/Phnom_Penh').tz_localize(None)
    fresh = bool(pd.notna(coverage) and 0 <= (now-coverage).total_seconds() <= (interval+2)*60)
    today = df[df.visit_time_local.between(now.normalize(), now)].copy()
    rows = []
    for person in roster:
        if person['status'] != 'Employee': continue
        employee = person['employee_id']
        senders = [str(x['sender_id']) for x in links if x['employee_id'] == employee]
        visits = today[today.sender_id.isin(senders)].sort_values('visit_time_local')
        gps = visits[visits.has_gps & visits.location_time_local.between(now.normalize(), now)].sort_values('location_time_local')
        latest = gps.iloc[-1] if len(gps) else None
        elapsed = int((now-latest.location_time_local).total_seconds()//60) if latest is not None else None
        history = [x for x in log if x['employee_id'] == employee]
        exception = next((x for x in history if x['kind'] == 'Pause alerts'), None)
        paused = bool(exception and exception['until_time'] and pd.Timestamp(exception['created_at']) <= now < pd.Timestamp(exception['until_time']))
        state = ('Unlinked account' if not senders else 'Outside working hours' if not working else
                 'Approved exception' if paused else 'No check-in recorded' if visits.empty else
                 'Check-in without GPS' if latest is None else 'Follow-up due' if now-latest.location_time_local > pd.Timedelta(minutes=60) else 'Recently checked in')
        candidate = state in ('Follow-up due','No check-in recorded','Check-in without GPS')
        confirmed = fresh and (latest is None or coverage > latest.location_time_local + pd.Timedelta(minutes=60))
        rows.append({**person,'visits':len(visits),'state':state,'queue':candidate,
                     'confirmed':bool(confirmed) if candidate else False,
                     'last_depot':str(latest.depot) if latest is not None else (str(visits.iloc[-1].depot) if len(visits) else ''),
                     'last_gps':latest.location_time_local.isoformat() if latest is not None else None,
                     'elapsed_minutes':elapsed,'history':history[:20],
                     'pause_until':exception['until_time'] if paused else None,
                     'journey':visit_journey(visits, now),
                     'timeline':[{'depot':r.depot,'time':r.visit_time_local.isoformat(),'gps':r.location_time_local.isoformat() if pd.notna(r.location_time_local) else None} for r in visits.itertuples()]})
    rows.sort(key=lambda r:(not r['queue'], -(r['elapsed_minutes'] or 0), r['salesman']))
    return {'rows':rows,'now':now.isoformat(),'working':working,'fresh':fresh,
            'coverage':coverage.isoformat() if pd.notna(coverage) else None}
