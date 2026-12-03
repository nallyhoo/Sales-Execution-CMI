"""Persistent Telegram visit sync. Run --help; no network activity on import."""
import argparse
import csv
import json
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy import (BigInteger, Column, Date, DateTime, Float, Integer,
                        MetaData, String, Table, Unicode, create_engine, select)
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent
LOCAL = ZoneInfo('Asia/Phnom_Penh')
UTC = timezone.utc
metadata = MetaData()
visits = Table('sales_visits', metadata,
    Column('visit_id', String(100), primary_key=True),
    Column('group_id', BigInteger, nullable=False),
    Column('group_name', Unicode(255)),
    Column('region', Integer),
    Column('sender_id', BigInteger),
    Column('salesman', Unicode(255)),
    Column('message_id', BigInteger),
    Column('visit_date', Date, index=True),
    Column('visit_time_local', DateTime),
    Column('visit_time_utc', DateTime),
    Column('depot', Unicode(1000)),
    Column('contact', Unicode(100)),
    Column('latitude', Float),
    Column('longitude', Float),
    Column('location_time_local', DateTime),
    Column('location_message_id', BigInteger),
    Column('gps_match_seconds', Integer),
    Column('gps_status', String(40)),
    Column('photo_count', Integer),
    Column('blank_depot_reason', Unicode(255)),
    Column('employee_id', Unicode(100)),
    Column('bu', Unicode(255)),
    Column('province', Unicode(255)),
    Column('district', Unicode(255)),
    Column('commune', Unicode(255)),
    Column('outlet_type', Unicode(100)),
    Column('updated_at_utc', DateTime),
)
sync_state = Table('sync_state', metadata,
    Column('group_id', BigInteger, primary_key=True),
    Column('group_name', Unicode(255)),
    Column('last_success_utc', DateTime),
    Column('window_start_utc', DateTime),
    Column('window_end_utc', DateTime),
    Column('visits_in_window', Integer),
)

order_reports = Table('daily_order_reports', metadata,
    Column('report_id', String(100), primary_key=True),
    Column('group_id', BigInteger), Column('group_name', Unicode(255)),
    Column('region', Integer), Column('sender_id', BigInteger),
    Column('salesman', Unicode(255)), Column('message_id', BigInteger),
    Column('submitted_at', String(40)), Column('edited_at', String(40)),
    Column('raw_text', Unicode(None)), Column('parsed_json', Unicode(None)))

def persist_order_reports(engine, messages, group_id, name, start, end, names):
    from order_reports import parse_summary
    from scrape_depot_visits import extract_region
    saved=0
    with engine.begin() as conn:
        for msg in messages:
            if not msg.date or not start <= utc(msg.date) < end: continue
            key=f'{group_id}:{msg.id}'
            text=msg.raw_text or ''
            submitted=utc(msg.date).astimezone(LOCAL)
            parsed=parse_summary(text,submitted)
            if parsed is None:
                conn.execute(order_reports.delete().where(order_reports.c.report_id==key))
                continue
            upsert(conn,order_reports,'report_id',dict(report_id=key,group_id=group_id,group_name=name,
                region=extract_region(name),sender_id=msg.sender_id,salesman=names.get(msg.sender_id,''),
                message_id=msg.id,submitted_at=submitted.replace(tzinfo=None).isoformat(),
                edited_at=utc(msg.edit_date).astimezone(LOCAL).replace(tzinfo=None).isoformat() if msg.edit_date else None,
                raw_text=text,parsed_json=json.dumps(parsed,ensure_ascii=False)))
            saved+=1
    return saved


def utc(dt):
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def database():
    load_dotenv(ROOT / '.env')
    (ROOT / 'data').mkdir(exist_ok=True)
    odbc = os.getenv('SQLSERVER_ODBC_CONNECTION')
    url = (URL.create('mssql+pyodbc', query={'odbc_connect': odbc}) if odbc
           else os.getenv('DATABASE_URL') or f"sqlite:///{(ROOT / 'data/sales_execution.db').as_posix()}")
    # Relative SQLite paths are anchored to this project, not the shell directory.
    if isinstance(url, str) and url.startswith('sqlite:///'):
        path = url[len('sqlite:///'):]
        if path != ':memory:' and not Path(path).is_absolute():
            url = f"sqlite:///{(ROOT / path).as_posix()}"
    engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    return engine


def load_mapping(path, key):
    if not path.exists():
        return {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    result = {}
    for row in rows:
        value = row.get(key, '').strip()
        if not value:
            continue
        if value in result:
            raise ValueError(f'Duplicate {key} in {path.name}: {value}')
        result[value] = {k: v.strip() for k, v in row.items() if k and v}
    return result


def build_visits(messages, group_id, group_name, start, end, names, window=600):
    """One album/photo per visit; GPS is an explicitly labelled time heuristic."""
    from telethon.tl.types import MessageMediaPhoto
    from scrape_depot_visits import parse_caption, extract_geo, extract_region
    batches, pins = defaultdict(list), defaultdict(list)
    for msg in messages:
        if not msg.date:
            continue
        if isinstance(msg.media, MessageMediaPhoto):
            key = f'a:{msg.grouped_id}' if msg.grouped_id else f'm:{msg.id}'
            batches[key].append(msg)
        geo = extract_geo(msg)
        if geo and msg.sender_id is not None:
            pins[msg.sender_id].append((utc(msg.date), msg.id, *geo))
    result = []
    for key, batch in batches.items():
        batch.sort(key=lambda m: m.id)
        first = batch[0]
        stamp = utc(first.date)
        if not start <= stamp < end:
            continue
        caption = next((m.text for m in batch if m.text), '')
        depot, contact = parse_caption(caption)
        candidates = sorted((abs((p[0] - stamp).total_seconds()), p[1], p)
                            for p in pins[first.sender_id]
                            if abs((p[0] - stamp).total_seconds()) <= window)
        best = candidates[0][2] if candidates else None
        region = extract_region(group_name)
        result.append(dict(
            visit_id=f'{group_id}:{key}', group_id=group_id, group_name=group_name,
            region=region if isinstance(region, int) else None,
            sender_id=first.sender_id, salesman=names.get(first.sender_id, 'Unknown'),
            message_id=first.id, visit_date=stamp.astimezone(LOCAL).date(),
            visit_time_local=stamp.astimezone(LOCAL).replace(tzinfo=None),
            visit_time_utc=stamp.replace(tzinfo=None), depot=depot, contact=contact,
            latitude=best[2] if best else None, longitude=best[3] if best else None,
            location_time_local=best[0].astimezone(LOCAL).replace(tzinfo=None) if best else None,
            location_message_id=best[1] if best else None,
            gps_match_seconds=int(candidates[0][0]) if best else None,
            gps_status='nearest_time_match' if best else 'missing',
            photo_count=len(batch), blank_depot_reason='' if depot else
            ('No caption on photo' if not caption.strip() else 'No depot name found in caption'),
            employee_id=None, bu=None, province=None, district=None, commune=None,
            outlet_type='Unclassified', updated_at_utc=datetime.now(UTC).replace(tzinfo=None),
        ))
    # Shared pins are flagged, not silently interpreted as confirmed separate visits.
    usage = defaultdict(list)
    for row in result:
        if row['location_message_id'] is not None:
            usage[row['location_message_id']].append(row)
    for rows in usage.values():
        if len(rows) > 1:
            for row in rows:
                row['gps_status'] = 'shared_pin_review'
    return result


def enrich(rows):
    employees = load_mapping(ROOT / 'reference/employees.csv', 'sender_id')
    # Exact visit-level overrides avoid guessing geographical areas or outlet type.
    overrides = load_mapping(ROOT / 'reference/visit_overrides.csv', 'visit_id')
    for row in rows:
        emp = employees.get(str(row['sender_id']), {})
        row['employee_id'] = emp.get('employee_id')
        row['bu'] = emp.get('bu')
        if emp.get('salesman'):
            row['salesman'] = emp['salesman']
        for field in ('province', 'district', 'commune', 'outlet_type'):
            value = overrides.get(row['visit_id'], {}).get(field)
            if value:
                row[field] = value


def upsert(conn, table, key, row):
    where = table.c[key] == row[key]
    if conn.execute(select(table.c[key]).where(where)).first():
        conn.execute(table.update().where(where).values(**row))
    else:
        conn.execute(table.insert().values(**row))


def persist_group(engine, rows, group_id, name, start, end):
    # Only call after a complete group fetch. A failed fetch never advances state.
    with engine.begin() as conn:
        for row in rows:
            upsert(conn, visits, 'visit_id', row)
        upsert(conn, sync_state, 'group_id', dict(
            group_id=group_id, group_name=name,
            last_success_utc=datetime.now(UTC).replace(tzinfo=None),
            window_start_utc=start.replace(tzinfo=None),
            window_end_utc=end.replace(tzinfo=None), visits_in_window=len(rows)))


def export_csv(engine):
    out = ROOT / 'output/powerbi'
    out.mkdir(parents=True, exist_ok=True)
    for table in (visits, sync_state):
        target = out / f'{table.name}.csv'
        temporary = target.with_suffix('.tmp')
        with engine.connect() as conn, temporary.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(table.c.keys())
            for row in conn.execute(select(table)):
                writer.writerow(row)
        temporary.replace(target)
    return out


def sync_once(engine, days, start_date=None, end_date=None):
    from telethon.sync import TelegramClient
    from telethon import utils
    import scrape_depot_visits as old
    now = datetime.now(UTC)
    end = datetime.fromisoformat(end_date).replace(tzinfo=LOCAL).astimezone(UTC) if end_date else now
    explicit_start = datetime.fromisoformat(start_date).replace(tzinfo=LOCAL).astimezone(UTC) if start_date else None
    if explicit_start and explicit_start >= end:
        raise ValueError('--start must be earlier than --end (exclusive).')
    api_id = int(os.getenv('TELEGRAM_API_ID') or old.API_ID)
    api_hash = os.getenv('TELEGRAM_API_HASH') or old.API_HASH
    session = Path(os.getenv('TELEGRAM_SESSION') or 'depot_session')
    if not session.is_absolute():
        session = ROOT / session
    client = TelegramClient(str(session), api_id, api_hash)
    failures = []
    try:
        client.connect()
        if not client.is_user_authorized():
            raise RuntimeError('Telegram session is not authorized. Run login.py interactively first.')
        # Exact names or explicit IDs only: Region 1 must never match Region 10.
        config = json.loads((ROOT / 'groups.json').read_text(encoding='utf-8'))
        dialogs = client.get_dialogs()
        for group in config:
            name = group['name']
            try:
                matches = [d for d in dialogs if
                           (d.id == group['id'] if group.get('id') is not None
                            else d.title.strip().casefold() == name.strip().casefold())]
                if len(matches) != 1:
                    raise ValueError(f'Expected one exact group match, found {len(matches)}; configure groups.json IDs.')
                entity = matches[0].entity
                group_id = utils.get_peer_id(entity)
                with engine.connect() as conn:
                    previous = conn.execute(select(sync_state).where(sync_state.c.group_id == group_id)).mappings().first()
                start = explicit_start or now - timedelta(days=days)
                if not explicit_start and not end_date and previous:
                    # Replay the last day for late pins/edits; catch up fully after downtime.
                    start = min(start, utc(previous['window_end_utc']) - timedelta(days=1))
                messages = []
                for msg in client.iter_messages(entity, offset_date=end + timedelta(minutes=10)):
                    if msg.date and utc(msg.date) < start - timedelta(minutes=10):
                        break
                    messages.append(msg)
                names = {}
                for msg in messages:
                    if msg.sender_id not in names:
                        names[msg.sender_id] = old.get_sender_name(msg.get_sender())
                rows = build_visits(messages, group_id, name, start, end, names)
                enrich(rows)
                summaries = persist_order_reports(engine, messages, group_id, name, start, end, names)
                persist_group(engine, rows, group_id, name, start, end)
                logging.info('%s: %s daily order report(s) saved', name, summaries)
                logging.info('%s: %s visit(s) saved', name, len(rows))
            except Exception as exc:
                # Avoid logging connection strings or message contents.
                logging.error('%s failed (%s)', name, type(exc).__name__)
                failures.append(name)
    finally:
        client.disconnect()
    export_csv(engine)
    if failures:
        raise RuntimeError('Groups failed or were not found: ' + ', '.join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['init', 'sync', 'watch', 'export'])
    parser.add_argument('--days', type=int, default=1, help='Rolling replay days (default 1)')
    parser.add_argument('--start', help='Local ISO date/time for backfill')
    parser.add_argument('--end', help='Exclusive local ISO date/time for backfill')
    parser.add_argument('--interval', type=int, default=300, help='Watch interval seconds (minimum 60)')
    args = parser.parse_args()
    if args.days < 1 or args.interval < 60:
        parser.error('--days must be >= 1 and --interval >= 60')
    if args.command == 'watch' and (args.start or args.end):
        parser.error('Use sync for a fixed backfill date range.')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    engine = database()
    if args.command in ('init', 'export'):
        print(f'Database ready. Power BI CSV files: {export_csv(engine)}')
        return
    while True:
        try:
            sync_once(engine, args.days, args.start, args.end)
        except Exception as exc:
            logging.error('Sync incomplete (%s). Check session, group configuration and database.', type(exc).__name__)
            if args.command != 'watch':
                raise SystemExit(1) from None
        if args.command != 'watch':
            break
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
