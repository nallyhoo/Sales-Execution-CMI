"""Conservative caption classification with persistent human decisions."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone

STORE=Path(__file__).resolve().parent/'data/visit_classifications.db'

def version():
    return (STORE.stat().st_mtime_ns,STORE.stat().st_size) if STORE.exists() else (0,0)

def classify(text):
    text=str(text or '').replace('**','').replace('\u200b','').strip()
    if not text or text.lower()=='unknown depot':return 'review','No depot caption; confirm whether this was a visit'
    english=re.search(r"\b(?:i(?:\s+am|'m|\s+will\s+be)?|we(?:\s+are|'re)?)\s+(?:running\s+)?late\b|\b(?:request(?:ing)?|ask(?:ing)?)\s+(?:for\s+)?(?:leave|permission)\b|\b(?:cannot|can't|unable to)\s+(?:visit|work|come)\b",text,re.I)
    khmer=('សុំ' in text or 'សូម' in text) and any(w in text for w in ('យឺត','ឈប់សម្រាក','ច្បាប់'))
    if english or khmer:return 'notice','Caption reports lateness, leave or inability to attend'
    if re.search(r'\b(?:sick|vehicle breakdown|meeting|late today)\b',text,re.I) or any(w in text for w in ('ជួសជុលម៉ូតូ','ឈឺ','ប្រជុំ')):
        return 'review','Possible staff explanation; check the caption'
    return 'visit','Candidate depot visit; not proof of physical attendance'

def decisions(path=STORE):
    if not Path(path).exists():return {}
    with closing(sqlite3.connect(path)) as conn:
        return {(source,vid):(kind,note) for source,vid,kind,note in conn.execute('SELECT source,visit_id,kind,note FROM decisions')}

def save(source,visit_id,kind,note='',path=STORE):
    if kind not in ('visit','notice','review','auto'):raise ValueError('Invalid classification')
    Path(path).parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS decisions (source TEXT,visit_id TEXT,kind TEXT,note TEXT,updated_at TEXT,PRIMARY KEY(source,visit_id))')
        conn.execute('CREATE TABLE IF NOT EXISTS history (source TEXT,visit_id TEXT,kind TEXT,note TEXT,updated_at TEXT)')
        stamp=datetime.now(timezone.utc).isoformat()
        conn.execute('INSERT INTO history VALUES (?,?,?,?,?)',(source,visit_id,kind,note,stamp))
        if kind=='auto':conn.execute('DELETE FROM decisions WHERE source=? AND visit_id=?',(source,visit_id))
        else:conn.execute('INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?)',(source,visit_id,kind,note,stamp))
        conn.commit()

def apply(df,source,path=STORE):
    result=df.copy();overrides=decisions(path)
    kinds=[];reasons=[];manual=[]
    for row in result.itertuples():
        override=overrides.get((str(source),str(row.visit_id)))
        kind,reason=override if override else classify(row.depot)
        kinds.append(kind);reasons.append(reason or 'Manually classified');manual.append(bool(override))
    result['visit_kind']=kinds;result['classification_reason']=reasons;result['manual_classification']=manual
    return result
