"""One resumable, local batch of daily road estimates; no browser dependency."""
import json
import threading
from pathlib import Path
from datetime import datetime, timezone
from daily_trip import trip_people

STORE=Path(__file__).resolve().parent/'data/trip_batch.json'

def calculate_trip(person, route, cancelled=lambda:False, progress=lambda:None, farthest=False, route_many=None):
    points=person['points'];lookup={p['id']:p for p in points};cache={}
    if route_many is not None:
        chains=[];chain=[]
        for p in points:
            if not p['connect']:
                if len(chain)>1:chains.append(chain)
                chain=[p] if p['mappable'] else []
            else:
                if not chain:chain=[lookup[p['previous_id']]]
                chain.append(p)
                if len(chain)==41:chains.append(chain);chain=[p]
        if len(chain)>1:chains.append(chain)
        for chain in chains:
            if cancelled():raise InterruptedError()
            coords=[(p['latitude'],p['longitude']) for p in chain]
            try:values=route_many(coords)
            except Exception:values=[None]*(len(chain)-1)
            if len(values)!=len(chain)-1:values=[None]*(len(chain)-1)
            for a,b,value in zip(coords,coords[1:],values):cache[(*a,*b)]=value;progress()
    def distance(a,b):
        if cancelled():raise InterruptedError()
        key=(a['latitude'],a['longitude'],b['latitude'],b['longitude'])
        if key not in cache:
            try:cache[key]=0.0 if key[:2]==key[2:] else route(*key)['distance_km']
            except Exception:cache[key]=None
            progress()
        return cache[key]
    legs=[distance(lookup[p['previous_id']],p) for p in points if p['connect']]
    complete=bool(points) and not person['missing_points'] and all(v is not None for v in legs)
    radial=[]
    if farthest and points and points[0]['mappable']:
        radial=[distance(points[0],p) for p in points[1:] if p['mappable']]
    return {k:person[k] for k in ('person_key','salesman','region','visits','missing_points')} | {
        'total_km':sum(legs) if complete else None,'known_segment_km':sum(v for v in legs if v is not None),
        'complete':complete,'failed_segments':sum(v is None for v in legs),
        'farthest_km':max(radial,default=0) if farthest and complete and all(v is not None for v in radial) else None}

def monthly_summary(rows,rate=None):
    groups={}
    for row in rows:
        key=(row['day'][:7],row['person_key'],row['region'])
        item=groups.setdefault(key,{'month':key[0],'person_key':key[1],'region':key[2],'salesman':row['salesman'],'days':0,'complete_days':0,'complete_day_km':0.0,'known_segment_km':0.0})
        item['days']+=1;item['complete_days']+=int(row['complete'])
        item['complete_day_km']+=row['total_km'] or 0;item['known_segment_km']+=row['known_segment_km']
    for item in groups.values():
        item['total_km']=item['complete_day_km'] if item['days']==item['complete_days'] else None
        item['fuel_cost_usd']=item['total_km']*rate if item['total_km'] is not None and rate is not None else None
    return sorted(groups.values(),key=lambda r:(r['month'],r['region'],r['salesman']))

class TripBatch:
    def __init__(self,path=STORE):
        self.path=Path(path);self.lock=threading.RLock();self.cancel=threading.Event();self.thread=None
        self.job=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'state':'idle','rows':[],'plans':[]}
        if self.job['state']=='running':self.job['state']='interrupted'

    def save(self):
        self.path.parent.mkdir(exist_ok=True)
        temp=self.path.with_suffix('.tmp');temp.write_text(json.dumps(self.job,ensure_ascii=False),encoding='utf-8');temp.replace(self.path)

    def status(self,rate=None):
        with self.lock:
            result={k:v for k,v in self.job.items() if k!='plans'}
            result['rows']=[dict(r) for r in self.job['rows']]
            result['total']=len(self.job['plans']);result['done']=len(result['rows'])
            result['monthly']=monthly_summary(result['rows'],rate)
            planned={}
            for plan in self.job['plans']:
                key=(plan['day'][:7],plan['person_key'],plan['region'])
                planned[key]=planned.get(key,0)+1
            for row in result['monthly']:
                row['planned_days']=planned[(row['month'],row['person_key'],row['region'])]
                if row['days']<row['planned_days']:row['total_km']=None;row['fuel_cost_usd']=None
            return result

    def start(self,df,start,end,region='',farthest=False):
        with self.lock:
            if self.thread and self.thread.is_alive():raise ValueError('A batch is already running')
            plans=[]
            selected=df.loc[df.visit_date.between(start,end)]
            if region:selected=selected.loc[selected.region.eq(region)]
            for day in sorted(selected.visit_date.dt.strftime('%Y-%m-%d').unique()):
                plans.extend({'day':day,**person} for person in trip_people(selected,day))
            self.job={'state':'running','start':start,'end':end,'region':region,'farthest':farthest,'rows':[],'plans':plans,'routes_processed':0,'current':'','created_at':datetime.now(timezone.utc).isoformat()}
            self.save();self.launch()

    def launch(self):
        self.cancel.clear();self.job['state']='running';self.job.pop('error',None)
        self.thread=threading.Thread(target=self.work,daemon=True);self.thread.start()

    def resume(self):
        with self.lock:
            if self.thread and self.thread.is_alive():raise ValueError('A batch is already running')
            if self.job['state'] not in ('cancelled','interrupted','failed'):raise ValueError('No interrupted batch to resume')
            self.launch()

    def work(self):
        from road_routing import road_route,road_distances
        try:
            while True:
                with self.lock:
                    index=len(self.job['rows'])
                    if self.cancel.is_set():raise InterruptedError()
                    if index>=len(self.job['plans']):self.job['state']='complete';self.job['current']='';self.save();return
                    plan=self.job['plans'][index];self.job['current']=plan['day']+' / '+plan['salesman']
                    farthest=self.job['farthest']
                def progress():
                    with self.lock:self.job['routes_processed']+=1
                row=calculate_trip(plan,road_route,self.cancel.is_set,progress,farthest,road_distances)
                with self.lock:self.job['rows'].append({'day':plan['day'],**row});self.save()
        except InterruptedError:
            with self.lock:self.job['state']='cancelled';self.save()
        except Exception:
            with self.lock:self.job['state']='failed';self.job['error']='Batch interrupted. Resume or start a new run.';self.save()
