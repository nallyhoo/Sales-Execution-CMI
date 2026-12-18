"""Local employee roster editor. Telegram links survive resignation."""
import csv
import hashlib
import re
import shutil
import threading
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
ROOT = Path(__file__).resolve().parent
FILES = ('salesman_master.csv','employees.csv','salesman_master_review.csv')
lock = threading.RLock()


class Edit(BaseModel):
    version: str
    create: bool = False
    employee_id: str = Field(pattern=r'^[1-9][0-9]{0,18}$')
    salesman: str = Field(min_length=1,max_length=120)
    master_region: str = Field(pattern='^[1-6]$')
    responsible_district: str = Field(default='',max_length=600)
    coverage: str = Field(default='',max_length=150)
    sender_ids: list[str] = Field(max_length=20)
    start_date: date | None = None
    resigned_on: date | None = None


def load():
    digest=hashlib.sha256()
    tables=[]
    for filename in FILES:
        path=ROOT/'reference'/filename
        digest.update(path.read_bytes())
        with path.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream)
            tables.append((reader.fieldnames,list(reader)))
    return digest.hexdigest(),tables


@router.get('/api/salesman-master')
def directory():
    with lock:
        version,tables=load()
        roster,links,_=[rows for _,rows in tables]
        people=[]
        for r in roster:
            if r['status'] not in ('Employee','Resigned'):continue
            ids=[x['sender_id'] for x in links if x['employee_id']==r['employee_id']]
            people.append({**r,'sender_ids':ids})
        return {'version':version,'rows':people,'today':datetime.now(ZoneInfo('Asia/Phnom_Penh')).date().isoformat()}


@router.post('/api/salesman-master')
def save_employee(body:Edit):
    with lock:
        version,tables=load()
        if version!=body.version:raise HTTPException(409,'Roster changed. Reload before saving.')
        roster,links,review=[rows for _,rows in tables]
        emp=body.employee_id
        existing=next((r for r in roster if r['employee_id']==emp),None)
        if body.create and (existing or any(x['employee_id']==emp for x in links)):
            raise HTTPException(409,'Employee ID already exists in the roster or historical links.')
        if not body.create and (not existing or existing['status'] not in ('Employee','Resigned')):
            raise HTTPException(404,'Employee not found.')
        ids=body.sender_ids
        if len(set(ids))!=len(ids) or any(not re.fullmatch('[1-9][0-9]{0,18}',s) for s in ids):
            raise HTTPException(422,'Enter unique positive Telegram IDs.')
        for x in links:
            if x['sender_id'] in ids and x['employee_id']!=emp:
                raise HTTPException(409,f"Telegram ID {x['sender_id']} is already linked to {x['salesman']}.")
        today=datetime.now(ZoneInfo('Asia/Phnom_Penh')).date()
        if any(d and d>today for d in (body.start_date,body.resigned_on)):
            raise HTTPException(422,'Dates cannot be in the future.')
        if body.resigned_on and body.start_date and body.resigned_on<body.start_date:
            raise HTTPException(422,'Resignation cannot precede the start date.')
        fields={key:getattr(body,key).strip() for key in ('salesman','master_region','responsible_district','coverage')}
        if not fields['salesman'] or any(re.search(r'^[=+@-]|[\x00-\x1f]',v) for v in fields.values()):
            raise HTTPException(422,'Check the name, region, district and coverage fields.')
        if existing is None:
            existing={'employee_id':emp,'source_row':''}
            roster.append(existing)
        existing.update(fields,status='Resigned' if body.resigned_on else 'Employee',
                        start_date=str(body.start_date or ''),resigned_on=str(body.resigned_on or ''))
        previous={x['sender_id']:x for x in links if x['employee_id']==emp}
        if body.resigned_on and set(previous)-set(ids):
            raise HTTPException(422,'Keep existing Telegram links when marking a resignation.')
        links[:]=[x for x in links if x['employee_id']!=emp]
        for sender in ids:
            links.append({**previous.get(sender,{}),'employee_id':emp,'sender_id':sender,
                          **{k:fields[k] for k in ('salesman','master_region','responsible_district')}})
        review[:]=[x for x in review if x['employee_id']!=emp]
        if not ids and not body.resigned_on:
            review.append({**existing,'reason':'No Telegram link','candidates':''})
        backup=ROOT/'data'/'master_backups'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        backup.mkdir(parents=True)
        staged=[]
        replaced=[]
        try:
            for filename,(columns,rows) in zip(FILES,tables):
                path=ROOT/'reference'/filename
                shutil.copy2(path,backup/filename)
                if filename==FILES[0]:
                    columns=list(dict.fromkeys([*columns,'start_date','resigned_on']))
                tmp=backup/(filename+'.new')
                with tmp.open('w',encoding='utf-8-sig',newline='') as stream:
                    writer=csv.DictWriter(stream,fieldnames=columns,extrasaction='ignore')
                    writer.writeheader()
                    writer.writerows(rows)
                staged.append((tmp,path))
            for tmp,path in staged:
                tmp.replace(path)
                replaced.append(path)
        except OSError as exc:
            for path in replaced:shutil.copy2(backup/path.name,path)
            raise HTTPException(409,'Could not save the roster. Close any open reference files and retry.') from exc
        return directory()
