"""Parse self-reported daily visit/order summaries, preserving uncertain values."""
import re
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from contextlib import closing
import sqlite3

LOCAL=ZoneInfo('Asia/Phnom_Penh')
DIGITS=str.maketrans('០១២៣៤៥៦៧៨៩','0123456789')

def report_date(text):
    match=re.search(r'(?im)^\s*[+*\- ]*date[ \t]*[:：]?[ \t]*([^\n]+)',text)
    if not match:return None
    value=match.group(1).strip().replace('**','')
    value=re.sub(r'\s*[-/.]\s*','-',value)
    for fmt in ('%d-%m-%Y','%d-%m-%y','%d-%b-%Y','%d-%B-%Y','%Y-%m-%d','%d %b %Y','%d %B %Y'):
        try:return datetime.strptime(value,fmt).date().isoformat()
        except ValueError:pass
    return None

def parse_summary(text, submitted):
    text=(text or '').translate(DIGITS).replace('\r','')
    clean=text.replace('**','').replace('\u200b','')
    clean=re.sub(r'[^\S\n]', ' ', clean)
    clean=re.sub(r'\+(?=\s*(?:visit\s*depot|depot\s*order|order\s*by|sales|zone|remark))', '\n+', clean, flags=re.I)
    if not re.search(r'visit\s*dep[oó]t',clean,re.I) or not re.search(r'order',clean,re.I):return None
    name=re.search(r'(?im)^\s*[+*\- ]*sales(?:[ \t]*name)?[ \t]*[:：][ \t]*([^\n]*)',clean)
    # Empty manager templates and example depot names are not actual reports.
    if name and not name.group(1).strip():return None
    if not name and re.search(r'name\s*depot\s*=\s*(AAA|BBB|CCC)\b',clean,re.I):return None
    day=report_date(clean)
    issues=[]
    if not day:issues.append('Missing or unrecognised report date')
    if day and day>submitted.date().isoformat():issues.append('Report date is after submission date')
    visit=re.search(r'visit\s*depot\s*[:：=]\s*(\d+)',clean,re.I)
    if not visit:issues.append('Visit total not recognised')
    zone=re.search(r'(?im)^\s*[+*\- ]*zone\s*[:：]\s*([^\n]*)',clean)
    sections=[]; current=None; remarks=[]; in_remark=False
    for raw in clean.splitlines():
        line=raw.strip().lstrip('+* ').strip()
        if re.match(r'(?:remarks?|remake)\s*[:：]',line,re.I):
            in_remark=True;current=None;remarks.append(re.sub(r'^(?:remarks?|remake)\s*[:：]\s*','',line,flags=re.I));continue
        if in_remark:
            if line.lower() not in ('thanks','thanks.','thank you','thank you.'):remarks.append(line)
            continue
        header=re.match(r'^(?:[IVX]+\.?\s*)?(depot\s*order|order\s*by\s*phone\s*(?:/\s*tele(?:gram)?|tele(?:gram)?)?)\s*(?:\(([^)]*)\))?\s*[:：]\s*(\d+)?(.*)$',line,re.I)
        if header:
            channel='phone' if header.group(1).lower().startswith('order') else 'depot'
            product=header.group(2) or ''
            current={'channel':channel,'product':product.upper().strip(),'declared':int(header.group(3)) if header.group(3) else None,'customers':[]}
            if current['declared'] is None:issues.append(channel+' order count not recognised')
            sections.append(current);continue
        if current and line and not re.match(r'^(date|zone|sales|visit)\b',line,re.I):
            customer=re.sub(r'^\s*(?:\d+\s*[-.)]|[-•])\s*','',line)
            customer=re.sub(r'^name\s*depot\s*[:=]\s*','',customer,flags=re.I)
            if re.match(r'^project\s*[:=]',customer,re.I):continue
            product=re.search(r'\(([^)]*(?:TPP|CRT|fitting|corrugated|TTP)[^)]*)\)',customer,re.I)
            label=product.group(1).upper().strip() if product else current['product'] or 'Unknown'
            customer_name=re.sub(r'\s*\([^)]*(?:TPP|CRT|fitting|corrugated|TTP)[^)]*\)\s*$','',customer,flags=re.I).strip()
            if customer_name.strip(' -_.') and customer_name.upper() not in ('TPP','CRT','TPP+CRT','AAA','BBB','CCC') and customer_name.lower() not in ('thanks','thanks.','thank you'):
                current['customers'].append({'name':customer_name,'product':label})
                if label=='TTP':issues.append('Product written as TTP; verify against original report')

    totals={}
    for channel in ('depot','phone'):
        parts=[s for s in sections if s['channel']==channel]
        general=[s for s in parts if not s['product']]
        chosen=general if general else parts
        totals[channel]=sum(s['declared'] for s in chosen) if chosen and all(s['declared'] is not None for s in chosen) else None
        if len(general)>1:issues.append('Repeated '+channel+' total headers')
        if not parts:issues.append('Missing '+channel+' order section')
        if sum(bool(s['declared']) for s in chosen)>1 and not general:issues.append(channel.capitalize()+' total sums product counts; customers may overlap')
        for s in parts:
            if s['declared'] is not None and s['declared']!=len(s['customers']):issues.append(channel.capitalize()+' count differs from listed customers')
    return {'report_date':day,'reported_name':name.group(1).strip() if name else '', 'zone':zone.group(1).strip() if zone else '',
            'visits':int(visit.group(1)) if visit else None,'depot_orders':totals['depot'],'phone_orders':totals['phone'],
            'late':bool(day and day<submitted.date().isoformat()),'issues':list(dict.fromkeys(issues)),
            'sections':sections,'remarks':'\n'.join(remarks).strip(),'date_confirmed':bool(day and day<=submitted.date().isoformat())}

def read_orders(start, end, path=None):
    path=path or Path(__file__).resolve().parent/'data/sales_execution.db'
    with closing(sqlite3.connect(path)) as db:
        db.row_factory=sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_order_reports'").fetchone():return []
        raw=[dict(r) for r in db.execute('SELECT * FROM daily_order_reports')]
    rows=[]
    for row in raw:
        row.pop('parsed_json')
        parsed=parse_summary(row['raw_text'],datetime.fromisoformat(row['submitted_at']))
        if parsed is None:continue
        row.update(parsed)
        row['sender_id']=str(row['sender_id'])
        rows.append(row)
    # One latest submission per Telegram sender and stated day; retain other versions.
    buckets={}
    for row in rows:
        key=(row['sender_id'],row['report_date'] or row['report_id'])
        buckets.setdefault(key,[]).append(row)
    result=[]
    for versions in buckets.values():
        versions.sort(key=lambda r:(r['submitted_at'],r['message_id']),reverse=True)
        row=versions[0]
        day=row['report_date'] if row['date_confirmed'] else row['submitted_at'][:10]
        if start<=day<=end:
            row['versions']=versions[1:]
            result.append(row)
    return sorted(result,key=lambda r:r['submitted_at'],reverse=True)

def report_supervisor(sender_id, name, supervisors=None):
    """Explicit user-confirmed exemptions; match linked accounts by ID, not fuzzy names."""
    if supervisors is None:
        import csv
        with (Path(__file__).resolve().parent/'reference/report_exempt_supervisors.csv').open(encoding='utf-8-sig', newline='') as source:
            supervisors=list(csv.DictReader(source))
    normalized=lambda value:' '.join(str(value).upper().split())
    return any(str(sender_id)==str(r['sender_id']) if r['sender_id'] else normalized(name)==normalized(r['salesman']) for r in supervisors)

def submission_coverage(visits, reports, day):
    """Compare identifiable visit senders with dated summaries; this is not an attendance roster."""
    import pandas as pd
    activity=visits.loc[visits.visit_date.eq(pd.Timestamp(day)) & visits.sender_id.ne('')]
    activity=activity.sort_values('visit_time_local').drop_duplicates('sender_id',keep='last')
    submitted={str(r['sender_id']) for r in reports if r['date_confirmed'] and r['report_date']==day}
    active=set(activity.sender_id.astype(str))
    exempt={str(r.sender_id) for r in activity.itertuples() if report_supervisor(r.sender_id,r.salesman)}
    required=active-exempt
    missing=[{'sender_id':str(r.sender_id),'salesman':r.salesman,'region':str(r.region)} for r in activity.itertuples() if str(r.sender_id) in required-submitted]
    return {'day':day,'visit_senders':len(active),'required_senders':len(required),'exempt_supervisors':len(exempt),
            'supervisor_reports':len(exempt & submitted),'matched_reports':len(required & submitted),
            'other_report_senders':len(submitted-active),'missing':sorted(missing,key=lambda r:(r['region'],r['salesman']))}



def _safe_excel_text(value):
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text


def orders_excel_export(rows, start=None, end=None):
    """Build a formatted .xlsx report workbook with Summary and Orders detail sheets."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    header_fill = PatternFill('solid', fgColor='1F5F5B')
    sub_fill = PatternFill('solid', fgColor='EBF3F2')
    stripe_fill = PatternFill('solid', fgColor='F7FAFA')
    header_font = Font(bold=True, color='FFFFFF')
    bold_font = Font(bold=True, color='162B2A')
    title_font = Font(bold=True, size=14, color='1F5F5B')
    thin = Side(style='thin', color='D0DCDC')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_header(ws, row_idx, max_col):
        for col_idx in range(1, max_col + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = border
            cell.alignment = Alignment(horizontal='center' if col_idx >= 5 else 'left', vertical='center')

    def style_row(ws, row_idx, max_col, numeric_cols=(), fill=None, is_bold=False):
        for col_idx in range(1, max_col + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = border
            if fill is not None:
                cell.fill = fill
            if is_bold:
                cell.font = bold_font
            if col_idx in numeric_cols:
                cell.alignment = Alignment(horizontal='right', vertical='top')
                if isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0'
            else:
                cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)

    def fit_columns(ws, max_width=45):
        for col in ws.columns:
            col_letter = get_column_letter(col[0].column)
            max_len = 10
            for cell in col:
                if cell.value is not None and not str(cell.value).startswith('='):
                    first_line = str(cell.value).splitlines()[0] if str(cell.value) else ''
                    max_len = max(max_len, len(first_line))
            ws.column_dimensions[col_letter].width = min(max_len + 3, max_width)

    # Sheet 1: Summary report
    summary = wb.active
    summary.title = 'Summary'
    summary.views.sheetView[0].showGridLines = True
    summary.append(['DAILY ORDER REPORT'])
    summary['A1'].font = title_font
    period_label = f'Period: {start} to {end}' if start and end else 'Period: Selected records'
    summary.append([period_label])
    summary['A2'].font = Font(italic=True, color='4F6463')
    summary.append([])

    confirmed = [r for r in rows if r.get('date_confirmed', True)]
    total_visits = sum(r.get('visits') or 0 for r in confirmed)
    total_depot = sum(r.get('depot_orders') or 0 for r in confirmed)
    total_phone = sum(r.get('phone_orders') or 0 for r in confirmed)

    summary.append(['OVERALL SUMMARY'])
    summary.cell(row=summary.max_row, column=1).font = bold_font
    summary.append(['Confirmed reports', 'Visit depot', 'Depot order', 'Phone / Telegram', 'Total orders'])
    style_header(summary, summary.max_row, 5)
    summary.append([len(confirmed), total_visits, total_depot, total_phone, total_depot + total_phone])
    style_row(summary, summary.max_row, 5, numeric_cols=(1, 2, 3, 4, 5), fill=sub_fill, is_bold=True)
    summary.append([])

    # By Region
    summary.append(['SUMMARY BY ZONE / REGION'])
    summary.cell(row=summary.max_row, column=1).font = bold_font
    reg_head_row = summary.max_row + 1
    summary.append(['Zone / Region', 'Reports', 'Visit depot', 'Depot order', 'Phone / Telegram', 'Total orders'])
    style_header(summary, reg_head_row, 6)
    by_region = {}
    for r in confirmed:
        reg = str(r.get('region') or r.get('zone') or 'Unknown')
        agg = by_region.setdefault(reg, [0, 0, 0, 0])
        agg[0] += 1
        agg[1] += r.get('visits') or 0
        agg[2] += r.get('depot_orders') or 0
        agg[3] += r.get('phone_orders') or 0
    reg_start = summary.max_row + 1
    for idx, reg in enumerate(sorted(by_region)):
        cnt, vis, dep, pho = by_region[reg]
        summary.append([_safe_excel_text(reg), cnt, vis, dep, pho, dep + pho])
        style_row(summary, summary.max_row, 6, numeric_cols=(2, 3, 4, 5, 6), fill=stripe_fill if idx % 2 else None)
    reg_end = summary.max_row
    if reg_end >= reg_start:
        summary.append([
            'Total',
            f'=SUM(B{reg_start}:B{reg_end})',
            f'=SUM(C{reg_start}:C{reg_end})',
            f'=SUM(D{reg_start}:D{reg_end})',
            f'=SUM(E{reg_start}:E{reg_end})',
            f'=SUM(F{reg_start}:F{reg_end})',
        ])
        style_row(summary, summary.max_row, 6, numeric_cols=(2, 3, 4, 5, 6), fill=sub_fill, is_bold=True)
    summary.append([])

    # By Salesman
    summary.append(['SUMMARY BY SALESMAN'])
    summary.cell(row=summary.max_row, column=1).font = bold_font
    sm_head_row = summary.max_row + 1
    summary.append(['Salesman', 'ID', 'Zone / Region', 'Reports', 'Visit depot', 'Depot order', 'Phone / Telegram', 'Total orders'])
    style_header(summary, sm_head_row, 8)
    by_salesman = {}
    for r in confirmed:
        salesman = r.get('master_salesman') or r.get('salesman') or r.get('reported_name') or 'Unknown'
        emp_id = r.get('employee_id') or ''
        reg = str(r.get('region') or r.get('zone') or '')
        key = (reg, salesman, emp_id)
        agg = by_salesman.setdefault(key, [0, 0, 0, 0])
        agg[0] += 1
        agg[1] += r.get('visits') or 0
        agg[2] += r.get('depot_orders') or 0
        agg[3] += r.get('phone_orders') or 0
    sm_start = summary.max_row + 1
    for idx, (reg, salesman, emp_id) in enumerate(sorted(by_salesman)):
        cnt, vis, dep, pho = by_salesman[(reg, salesman, emp_id)]
        summary.append([
            _safe_excel_text(salesman),
            _safe_excel_text(emp_id),
            _safe_excel_text(reg),
            cnt, vis, dep, pho, dep + pho,
        ])
        style_row(summary, summary.max_row, 8, numeric_cols=(4, 5, 6, 7, 8), fill=stripe_fill if idx % 2 else None)
    sm_end = summary.max_row
    if sm_end >= sm_start:
        summary.append([
            'Total', '', '',
            f'=SUM(D{sm_start}:D{sm_end})',
            f'=SUM(E{sm_start}:E{sm_end})',
            f'=SUM(F{sm_start}:F{sm_end})',
            f'=SUM(G{sm_start}:G{sm_end})',
            f'=SUM(H{sm_start}:H{sm_end})',
        ])
        style_row(summary, summary.max_row, 8, numeric_cols=(4, 5, 6, 7, 8), fill=sub_fill, is_bold=True)
    fit_columns(summary, max_width=36)

    # Sheet 2: Full detail rows
    ws = wb.create_sheet('Orders')
    headers = [
        'Report date',
        'Zone / Region',
        'Salesman',
        'ID',
        'Visit depot',
        'Depot order',
        'Phone / Telegram',
        'Remark',
        'Submitted (ICT)',
    ]
    ws.append(headers)
    style_header(ws, 1, len(headers))
    ws.freeze_panes = 'A2'

    for idx, r in enumerate(rows):
        submitted = (r.get('submitted_at') or '').replace('T', ' ')[:16]
        salesman = r.get('master_salesman') or r.get('salesman') or r.get('reported_name') or 'Unknown'
        region = r.get('region') or r.get('zone') or ''
        ws.append([
            _safe_excel_text(r.get('report_date') or 'Unknown'),
            _safe_excel_text(region),
            _safe_excel_text(salesman),
            _safe_excel_text(r.get('employee_id') or ''),
            r.get('visits'),
            r.get('depot_orders'),
            r.get('phone_orders'),
            _safe_excel_text(r.get('remarks') or ''),
            _safe_excel_text(submitted),
        ])
        style_row(ws, ws.max_row, len(headers), numeric_cols=(5, 6, 7), fill=stripe_fill if idx % 2 else None)

    if rows:
        last_data = ws.max_row
        ws.auto_filter.ref = f'A1:I{last_data}'
        ws.append([
            'Total', '', '', '',
            f'=SUM(E2:E{last_data})',
            f'=SUM(F2:F{last_data})',
            f'=SUM(G2:G{last_data})',
            '', '',
        ])
        style_row(ws, ws.max_row, len(headers), numeric_cols=(5, 6, 7), fill=sub_fill, is_bold=True)

    fit_columns(ws, max_width=45)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
