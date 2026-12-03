"""OSRM road distance adapter; external routing is disabled until configured."""
import json
import math
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / 'reference/road_routing.json'
CACHE = ROOT / 'data/road_routes.db'
LOCK = threading.Lock()
LAST_REQUEST = 0.0

def routing_config():
    config = json.loads(CONFIG.read_text(encoding='utf-8-sig')) if CONFIG.exists() else {}
    base = config.get('base_url', '').rstrip('/')
    parsed = urlparse(base)
    local = parsed.hostname in ('localhost', '127.0.0.1', '::1')
    allowed = bool(base and (local or config.get('allow_external') is True))
    if parsed.scheme not in ('http','https') or parsed.username or parsed.password:
        allowed = False
    return {'enabled':allowed, 'base_url':base, 'provider':'Local OSRM' if local else 'OSRM public routing'}

def validate_route(payload):
    if payload.get('code') != 'Ok' or not payload.get('routes'):
        raise ValueError('No road route found within 500 m of both GPS points')
    route=payload['routes'][0]
    coords=route.get('geometry', {}).get('coordinates', [])
    distance=route.get('distance')
    if not isinstance(distance,(int,float)) or not math.isfinite(distance) or distance < 0 or len(coords)<2:
        raise ValueError('Routing service returned an invalid route')
    if any(len(p)<2 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in p[:2]) or not -180<=p[0]<=180 or not -90<=p[1]<=90 for p in coords):
        raise ValueError('Routing service returned invalid coordinates')
    snaps=[w.get('distance',0) for w in payload.get('waypoints',[])]
    if any(not isinstance(d,(int,float)) or not math.isfinite(d) or d>500 or d<0 for d in snaps):
        raise ValueError('GPS point is too far from a routable road')
    return {'distance_km':distance/1000, 'geometry':[[p[1],p[0]] for p in coords], 'snap_distances_m':snaps}

def road_route(start_lat, start_lon, end_lat, end_lon):
    global LAST_REQUEST
    config=routing_config()
    if not config['enabled']:
        raise ValueError('Road routing is not configured')
    coordinates=f'{start_lon:.6f},{start_lat:.6f};{end_lon:.6f},{end_lat:.6f}'
    key=config['base_url']+'|'+coordinates
    with LOCK:
        with closing(sqlite3.connect(CACHE)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS routes (key TEXT PRIMARY KEY, saved REAL NOT NULL, result TEXT NOT NULL)')
            row=db.execute('SELECT saved,result FROM routes WHERE key=?',(key,)).fetchone()
            if row and time.time()-row[0]<30*86400:
                return {**json.loads(row[1]), 'cached':True}
            time.sleep(max(0,1.1-(time.monotonic()-LAST_REQUEST)))
            LAST_REQUEST=time.monotonic()
            url=config['base_url']+'/route/v1/driving/'+coordinates+'?overview=full&geometries=geojson&steps=false&radiuses=500;500'
            request=Request(url,headers={'User-Agent':'FieldSalesLocalDashboard/1.0','Accept':'application/json'})
            with urlopen(request,timeout=8) as response:
                payload=json.loads(response.read(4_000_000))
            result=validate_route(payload)
            db.execute('INSERT OR REPLACE INTO routes VALUES (?,?,?)',(key,time.time(),json.dumps(result)))
            return {**result,'cached':False}
