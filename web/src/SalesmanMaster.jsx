import React,{useEffect,useState} from 'react';
import {Plus,Pencil,Search,Link2,X} from 'lucide-react';

const regions=[1,2,3,4,5,6].map(n=><option key={n} value={n}>Region {n}</option>);
async function request(body){
 const res=await fetch('/api/salesman-master',body?{method:'POST',headers:{'Content-Type':'application/json','X-Field-Sales':'local'},body:JSON.stringify(body)}:{});
 const data=await res.json();
 if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Check the employee details and IDs.');
 return data;
}
export default function SalesmanMaster(){
 const [data,setData]=useState(null),[query,setQuery]=useState(''),[region,setRegion]=useState(''),[status,setStatus]=useState('Active');
 const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 useEffect(()=>{request().then(setData).catch(e=>setError(e.message))},[]);
 if(!data)return <p role="status">{error||'Loading roster…'}</p>;
 const active=data.rows.filter(r=>r.status==='Employee');
 const unlinked=active.filter(r=>!r.sender_ids.length);
 const groups={Active:active,Unlinked:unlinked,Resigned:data.rows.filter(r=>r.status==='Resigned'),All:data.rows};
 const visible=groups[status].filter(r=>(!region||r.master_region===region)&&[r.salesman,r.employee_id,r.responsible_district,...r.sender_ids].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
 function edit(row){
  setMessage('');setError('');
  setDraft({create:!row,version:data.version,employee_id:row?.employee_id||'',salesman:row?.salesman||'',master_region:row?.master_region||region||'1',responsible_district:row?.responsible_district||'',coverage:row?.coverage||'',ids:row?.sender_ids.join(', ')||'',start_date:row?row.start_date||'':data.today,resigned_on:row?.resigned_on||'',original:row});
 }
 const field=k=>({value:draft[k],onChange:e=>setDraft({...draft,[k]:e.target.value})});
 async function save(e){
  e.preventDefault();
  const {ids,original,...body}=draft;
  body.sender_ids=ids.trim()?ids.trim().split(/[,\s]+/):[];
  body.resigned_on=body.resigned_on||null;body.start_date=body.start_date||null;
  const removed=original?.sender_ids.filter(id=>!body.sender_ids.includes(id))||[];
  if(removed.length&&!window.confirm('Unlink '+removed.join(', ')+'? Earlier visits and reports will lose this employee link.'))return;
  if(body.resigned_on&&body.resigned_on!==original?.resigned_on&&!window.confirm('Mark '+body.salesman+' resigned from '+body.resigned_on+'? Earlier reports and Telegram links will be kept.'))return;
  setBusy(true);setError('');
  try{
   setData(await request(body));setDraft(null);setRegion('');setQuery('');
   setStatus(body.resigned_on?'Resigned':'Active');setMessage(body.salesman+' saved.');
  }catch(err){setError(err.message)}finally{setBusy(false)}
 }
 return <section className="master-page">
  <div className="master-tools"><div className="master-tabs">{Object.entries(groups).map(([name,list])=><button key={name} aria-pressed={status===name} onClick={()=>setStatus(name)}>{name} <b>{list.length}</b></button>)}</div>
  <button className="button" onClick={()=>edit()}><Plus size={17}/>Add salesman</button></div>
  {message&&<p role="status">{message}</p>}
  <article className="card"><div className="master-tools"><div className="search"><Search size={16}/><input aria-label="Search roster" placeholder="Name, ID or district" value={query} onChange={e=>setQuery(e.target.value)}/></div>
  <select aria-label="Filter by region" value={region} onChange={e=>setRegion(e.target.value)}><option value="">All regions</option>{regions}</select><span>{visible.length} results</span></div>
  <div className="table-scroll"><table><thead><tr>{['Salesman','Region','District / assignment','Coverage','Telegram ID','Status',''].map(h=><th key={h}>{h}</th>)}</tr></thead>
  <tbody>{visible.map(r=><tr key={r.employee_id}><td><button className="person-link" onClick={()=>edit(r)}>{r.salesman}</button><small className="team-detail">{r.employee_id}</small></td>
  <td>R{r.master_region}</td><td style={{whiteSpace:'normal',minWidth:160,maxWidth:360}}>{r.responsible_district||'—'}</td><td>{r.coverage||'—'}</td>
  <td>{r.sender_ids.length?r.sender_ids.map(id=><div key={id}>{id}</div>):<button className="person-link" onClick={()=>edit(r)}><Link2 size={14}/> Link ID</button>}</td>
  <td>{r.status==='Employee'?'Active':'Resigned '+r.resigned_on}</td><td><button className="button" onClick={()=>edit(r)}><Pencil size={14}/> Edit</button></td></tr>)}</tbody></table>
  {!visible.length&&<p className="empty">No matching employees.</p>}</div></article>
  {draft&&<dialog className="master-editor" ref={el=>{if(el&&!el.open)el.showModal()}} onCancel={e=>{e.preventDefault();if(!busy)setDraft(null)}}>
   <form onSubmit={save}><div className="master-tools"><h2>{draft.create?'Add salesman':'Edit salesman'}</h2><button type="button" className="icon-button" aria-label="Close editor" disabled={busy} onClick={()=>setDraft(null)}><X size={18}/></button></div>
   <div className="master-fields">
    <label>Employee ID<input required readOnly={!draft.create} pattern="[1-9][0-9]{0,18}" inputMode="numeric" {...field('employee_id')}/></label>
    <label>Region<select {...field('master_region')}>{regions}</select></label>
    <label className="wide">Salesman name<input required maxLength={120} {...field('salesman')}/></label>
    <label className="wide">District / assignment<input maxLength={600} {...field('responsible_district')}/></label>
    <label>Coverage<input maxLength={150} {...field('coverage')}/></label>
    <label>Start date<input type="date" required={draft.create} max={data.today} {...field('start_date')}/></label>
    <label className="wide">Telegram IDs<input placeholder="Separate multiple IDs with commas" {...field('ids')}/><small>Leave empty for an unlinked employee. Use numeric Telegram user IDs.</small></label>
    {!draft.create&&<div className="wide"><label><input type="checkbox" checked={!!draft.resigned_on} onChange={e=>setDraft({...draft,resigned_on:e.target.checked?data.today:''})}/> Mark as resigned</label>
    {draft.resigned_on&&<label>First day off the roster<input type="date" min={draft.start_date||undefined} max={data.today} required {...field('resigned_on')}/></label>}</div>}
   </div>
   {error&&<p className="error" role="alert">{error}</p>}
   <div className="master-tools"><button type="button" className="text-button" disabled={busy} onClick={()=>setDraft(null)}>Cancel</button><button className="button" disabled={busy}>{busy?'Saving…':'Save changes'}</button></div>
   </form></dialog>}
 </section>
}
