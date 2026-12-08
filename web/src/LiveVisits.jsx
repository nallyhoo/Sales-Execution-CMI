import DismissibleNote from './DismissibleNote';
import React,{useState,useEffect,useRef} from 'react';
import {Radio,Pause,Play,RefreshCw,MapPin,Users} from 'lucide-react';

const formatTime=s=>s?String(s).replace('T',' ').slice(0,19):'—';
export default function LiveVisits({region,person,MapView,Table}){
  const [data,setData]=useState(null),[error,setError]=useState(''),[paused,setPaused]=useState(false),[revision,setRevision]=useState(0),[newCount,setNewCount]=useState(0),[highlight,setHighlight]=useState(new Set()),[live,setLive]=useState(false);
  useEffect(()=>{if(!live)return;let active=true;async function heartbeat(){try{const r=await fetch('/api/live-mode',{method:'POST',headers:{'Content-Type':'application/json','X-Field-Sales':'local'},body:JSON.stringify({enabled:true})});if(!r.ok)throw Error('Could not enable live syncing');}catch(e){if(active)setError(e.message)}}heartbeat();const timer=setInterval(heartbeat,30000);return()=>{active=false;clearInterval(timer)}},[live]);
  async function toggleLive(){if(live){try{await fetch('/api/live-mode',{method:'POST',headers:{'Content-Type':'application/json','X-Field-Sales':'local'},body:JSON.stringify({enabled:false})})}catch(e){setError(e.message)}}setLive(v=>!v)}
  const baseline=useRef(null), previousDay=useRef('');
  useEffect(()=>{baseline.current=null;previousDay.current='';setNewCount(0);setHighlight(new Set());setData(null)},[region,person]);
  useEffect(()=>{
    if(paused)return;
    let active=true,controller;
    async function refresh(){
      controller=new AbortController();
      try{const response=await fetch('/api/live?'+new URLSearchParams({region,person}),{signal:controller.signal});
        if(!response.ok)throw Error('Live visits could not load. Check the local server.');
        const next=await response.json();if(!active)return;
        if(previousDay.current!==next.day){baseline.current=null;setNewCount(0);setHighlight(new Set())}
        const ids=new Set(next.visit_ids);
        if(baseline.current){const added=next.visit_ids.filter(id=>!baseline.current.has(id));if(added.length){setNewCount(n=>n+added.length);setHighlight(new Set(added))}}
        baseline.current=ids;previousDay.current=next.day;
        setData(old=>({...next,points:old?.version===next.version?old.points:next.points}));setError('');
      }catch(e){if(active&&e.name!=='AbortError')setError(e.message)}
    }
    refresh();const timer=setInterval(()=>{controller?.abort();refresh()},10000);
    return()=>{active=false;clearInterval(timer);controller?.abort()};
  },[region,person,paused,revision]);
  return <section className="live-workspace"><div className="live-toolbar"><div><h2><Radio size={20}/> Live visits</h2><p>Today’s Telegram check-ins · Cambodia time · Region and salesperson filters apply</p></div><div className="header-actions"><button className="button" onClick={toggleLive}><Radio size={15}/>{live?'Stop live updates':'Start live updates'}</button><button className="button" onClick={()=>setPaused(p=>!p)}>{paused?<Play size={15}/>:<Pause size={15}/>} {paused?'Resume feed':'Pause feed'}</button><button className="icon-button" aria-label="Refresh live visits" onClick={()=>{setPaused(false);setRevision(n=>n+1)}}><RefreshCw size={17}/></button></div></div>
    {error&&<div role="alert" className="error">{error}</div>}
    <DismissibleNote as="div" className="notice">The feed checks saved data every 10 seconds. Telegram is fetched {live||data?.live_sync?'every minute while live updates are active':data?.auto_sync?`every ${data.interval} minutes`:'when you start live updates, click Sync now, or enable Automatic sync'}. These are recorded location drops, not continuous GPS tracking. {paused&&'Feed paused; Telegram syncing continues independently.'}</DismissibleNote>
    {data&&!data.fresh&&<div className="error">Data is stale or incomplete. Sync Telegram before using this view to follow up with salespeople. {data.coverage&&`All regions checked through ${formatTime(data.coverage)} ICT.`}</div>}
    {newCount>0&&<button className="new-visits" onClick={()=>{setNewCount(0);setHighlight(new Set())}}>{newCount} newly synced visit{newCount===1?'':'s'} since you opened this feed · Dismiss</button>}
    {!data?<div className="empty">Loading today’s visits…</div>:<><div className="live-stats"><span><MapPin size={17}/><strong>{data.total}</strong> visits today</span><span><Users size={17}/><strong>{data.people}</strong> salespeople</span><span>{paused?'Paused':'Last checked'} {formatTime(data.checked_at)}</span></div><div className="overview-grid"><article className="card"><div className="card-head"><div><h2>Latest recorded locations</h2><p>One GPS point per salesperson today. Older GPS can precede a newer visit without a location.</p></div><span className="tag">{data.points.length} GPS POINTS</span></div><MapView points={data.points}/></article><article className="card"><div className="card-head"><div><h2>Check-in feed</h2><p>Latest 100, newest first · {data.day}</p></div></div><div className="visit-feed">{data.feed.length?data.feed.map(v=><div className={'feed-event '+(highlight.has(v.visit_id)?'new':'')} key={v.visit_id}><span className="feed-dot"/><div><div className="feed-top"><strong>{v.salesman}</strong><time>{formatTime(v.visit_time_local).slice(11)}</time></div><p>{v.depot||'No depot caption'}</p><small>Region {v.region} · {v.coordinate_status}</small>{v.location_time_local&&<small>GPS dropped {formatTime(v.location_time_local)}</small>}</div></div>):<div className="empty">No visits synced for today yet. Use Sync now to check Telegram.</div>}</div></article></div><article className="card"><div className="card-head"><div><h2>Latest visit per salesperson</h2><p>Includes visits without GPS. Elapsed time is since the photo check-in; follow-up alerts use GPS-drop time.</p></div></div><Table rows={data.latest} columns={[["person_label","Salesperson"],["region","Region"],["depot","Latest depot"],["visit_time_local","Latest visit · ICT"],["minutes_since_visit","Minutes ago"],["coordinate_status","GPS status"]]}/></article></>}
  </section>
}
