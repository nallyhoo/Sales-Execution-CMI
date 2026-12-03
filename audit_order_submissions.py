"""Read-only Telegram audit of submitted daily summary formats."""
import json, re, sys, os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from telethon.sync import TelegramClient
from telethon import utils
from dotenv import load_dotenv
import scrape_depot_visits as old
from order_reports import parse_summary
ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
local=ZoneInfo('Asia/Phnom_Penh')
start=datetime(2026,11,18,tzinfo=local).astimezone(timezone.utc)
end=datetime.now(timezone.utc)
session=Path(os.getenv('TELEGRAM_SESSION') or 'depot_session')
if not session.is_absolute():session=ROOT/session
client=TelegramClient(str(session),int(os.getenv('TELEGRAM_API_ID') or old.API_ID),os.getenv('TELEGRAM_API_HASH') or old.API_HASH)
output=[];coverage=[]
try:
 client.connect()
 if not client.is_user_authorized():raise RuntimeError('Existing session is not authorized')
 dialogs=client.get_dialogs()
 for group in json.loads((ROOT/'groups.json').read_text()):
  matches=[d for d in dialogs if d.id==group['id']] if group.get('id') else [d for d in dialogs if d.title.strip().casefold()==group['name'].casefold()]
  if len(matches)!=1:raise RuntimeError('Group lookup was not unique')
  entity=matches[0].entity;count=0;candidates=0
  for msg in client.iter_messages(entity,offset_date=end):
   if not msg.date or msg.date<start:break
   count+=1
   text=msg.raw_text or ''
   # Preserve all text messages for an independent local completeness audit.
   if not text:continue
   parsed=parse_summary(text,msg.date.astimezone(local))
   output.append({'group_id':utils.get_peer_id(entity),'group_name':group['name'],'sender_id':msg.sender_id,'message_id':msg.id,'submitted_at':msg.date.astimezone(local).replace(tzinfo=None).isoformat(),'raw_text':text,'parsed':parsed,'reply_to':msg.reply_to_msg_id,'has_media':bool(msg.media),'edit_date':msg.edit_date.isoformat() if msg.edit_date else None})
   if parsed:candidates+=1
  coverage.append({'group':group['name'],'messages':count,'parsed_summaries':candidates,'through':end.isoformat()})
  (ROOT/'output/order_submission_audit.json').write_text(json.dumps({'coverage':coverage,'messages':output},ensure_ascii=False),encoding='utf-8')
  print(group['name'],count,candidates,flush=True)
finally:client.disconnect()
