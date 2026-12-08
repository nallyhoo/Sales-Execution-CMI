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

def road_distances(points):
    """Distance-only itinerary request (up to 40 legs), preserving waypoint order."""
    global LAST_REQUEST
    if len(points)<2:return []
    if len(points)>41:raise ValueError('At most 40 legs per request')
    config=routing_config()
    if not config['enabled']:raise ValueError('Road routing is not configured')
    coordinates=';'.join(f'{lon:.6f},{lat:.6f}' for lat,lon in points)
    key=config['base_url']+'|distance-itinerary-v1|'+coordinates
    with LOCK:
        CACHE.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(CACHE)) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS distances (key TEXT PRIMARY KEY,saved REAL NOT NULL,result TEXT NOT NULL)')
            saved=db.execute('SELECT saved,result FROM distances WHERE key=?',(key,)).fetchone()
            if saved and time.time()-saved[0]<30*86400:return json.loads(saved[1])
            # Reuse the previously calculated individual routes where all are available.
            db.execute('CREATE TABLE IF NOT EXISTS routes (key TEXT PRIMARY KEY,saved REAL NOT NULL,result TEXT NOT NULL)')
            known=[]
            for a,b in zip(points,points[1:]):
                if a==b:known.append(0.0);continue
                pair=f'{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}'
                row=db.execute('SELECT saved,result FROM routes WHERE key=?',(config['base_url']+'|'+pair,)).fetchone()
                known.append(json.loads(row[1])['distance_km'] if row and time.time()-row[0]<30*86400 else None)
            if all(v is not None for v in known):return known
            time.sleep(max(0,1.1-(time.monotonic()-LAST_REQUEST)))
            LAST_REQUEST=time.monotonic()
            url=config['base_url']+'/route/v1/driving/'+coordinates+'?overview=false&steps=false&continue_straight=false&radiuses='+';'.join(['500']*len(points))
            try:
                request=Request(url,headers={'User-Agent':'FieldSalesLocalDashboard/1.0','Accept':'application/json'})
                with urlopen(request,timeout=8) as response:payload=json.loads(response.read(1_000_000))
                legs=payload.get('routes',[{}])[0].get('legs',[])
                snaps=payload.get('waypoints',[])
                if payload.get('code')!='Ok' or len(legs)!=len(points)-1 or len(snaps)!=len(points):raise ValueError('Incomplete itinerary')
                if any(not isinstance(w.get('distance'),(int,float)) or not math.isfinite(w['distance']) or not 0<=w['distance']<=500 for w in snaps):raise ValueError('GPS point too far from road')
                values=[leg.get('distance') for leg in legs]
                if any(not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in values):raise ValueError('Invalid distance')
                result=[v/1000 for v in values]
                db.execute('INSERT OR REPLACE INTO distances VALUES (?,?,?)',(key,time.time(),json.dumps(result)))
                return result
            except Exception:
                # A failed itinerary never becomes zero; retain any prior valid legs.
                return known
