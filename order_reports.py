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

def total_field(line):
    """Recognise explicit total labels, never customer or order-count lines."""
    line=line.strip().lstrip('+*#- ').strip()
    patterns=[
        r'Totall?\s*:?[ ]*(?:(?:daily|sale|sales|sold|sod|volume)\s*)*(CRT|TPP)\s*(?:(?:daily|sale|sales|sold|sod|volume)\s*)*[:：=]\s*(.*)',
        r'(CRT|TPP)\s+Total\s*[:：=]\s*(.*)',
    ]
    for pattern in patterns:
        match=re.fullmatch(pattern,line,re.I)
        if match:return match.group(1).upper(),match.group(2)
    match=re.fullmatch(r'Totall?\s*[:：=]\s*(.*?)\s*\((CRT|TPP)\)',line,re.I)
    if match:return match.group(2).upper(),match.group(1)
    return None

def product_totals(clean):
    """Parse explicit daily product totals only; never infer amounts from depot counts."""
    values={'crt_pcs':None,'tpp_usd':None}; issues=[]
    # Remarks are free text, not structured totals.
    body=re.split(r'(?im)^\s*[+* ]*(?:remarks?|remake)\s*[:：]',clean)[0]
    modern=bool(re.search(r'(?im)^\s*[+* ]*(?:III\.?\s*)?DAILY TOTALS\b',body))
    fields=[field for line in body.splitlines() if (field:=total_field(line))]
    for product,key,unit in [('CRT','crt_pcs',r'(?:pcs|pieces|សន្លឹក)'),('TPP','tpp_usd',r'(?:USD|\$\s*(?:USD)?)')]:
        matches=[value for label,value in fields if label==product]
        modern=modern or bool(matches)
        if len(matches)>1:
            issues.append('Repeated Total '+product+'; verify original report');continue
        if not matches:continue
        number=r'(?:\d{1,3}(?:,\d{3})+|\d+)'+(r'(?:\.\d{1,2})?' if product=='TPP' else '')
        match=re.fullmatch(r'\s*('+number+r')\s*'+unit+r'\s*',matches[0],re.I)
        # An explicit zero is unambiguous even when its unit was omitted.
        if not match and re.fullmatch(r'\s*0+(?:\.0{1,2})?\s*',matches[0]):
            values[key]=0;continue
        if not match:
            issues.append('Invalid Total '+product+'; expected nonnegative '+('whole pcs' if product=='CRT' else 'USD with up to two decimals'));continue
        from decimal import Decimal
        amount=Decimal(match.group(1).replace(',',''))
        if amount>Decimal('999999999999'):
            issues.append('Total '+product+' is too large; verify original report');continue
        values[key]=int(amount) if product=='CRT' else float(amount)
    if modern:
        for product,key in [('CRT','crt_pcs'),('TPP','tpp_usd')]:
            if values[key] is None and not any(product in issue for issue in issues):issues.append('Missing Total '+product)
    return values,issues

def report_date(text):
    text=(text or '').translate(DIGITS)
    match=re.search(r'(?im)^\s*[+*\- ]*date[ \t]*[:：]?[ \t]*([^\n]+)',text)
    if not match:return None
    value=re.sub(r'\s+',' ',match.group(1)).strip().replace('**','')
    khmer=re.fullmatch(r'ថ្ងៃទី\s*(\d{1,2})\s*ខែ\s*(\d{1,2})\s*ឆ្នាំ\s*(\d{2,4})',value)
    if khmer:
        d,m,y=khmer.groups()
        value=f'{int(d):02d}-{int(m):02d}-{y}'
    value=re.sub(r'\s*[-/.]\s*','-',value)
    for fmt in ('%d-%m-%Y','%d-%m-%y','%d-%b-%Y','%d-%b-%y','%d-%B-%Y','%d-%B-%y','%Y-%m-%d','%d %b %Y','%d %b %y','%d %B %Y','%d %B %y'):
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
    products,issues=product_totals(clean)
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
        if total_field(line) or re.match(r'^(?:III\.?\s*)?DAILY TOTALS\b',line,re.I):
            current=None;continue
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
    return {**products,'report_date':day,'reported_name':name.group(1).strip() if name else '', 'zone':zone.group(1).strip() if zone else '',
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
    activity=visits.loc[visits.visit_date.eq(pd.Timestamp(day)) & visits.sender_id.notna() & visits.sender_id.ne('')]
    counts=activity.groupby('sender_id').size()
    activity=activity.sort_values('visit_time_local').drop_duplicates('sender_id',keep='last')
    submitted={str(r['sender_id']) for r in reports if r['date_confirmed'] and r['report_date']==day}
    active=set(activity.sender_id.astype(str))
    exempt={str(r.sender_id) for r in activity.itertuples() if report_supervisor(r.sender_id,r.salesman)}
    required=active-exempt
    missing=[{'sender_id':str(r.sender_id),'salesman':r.salesman,'region':str(r.region),
              'employee_id':getattr(r,'master_employee_id','') or '',
              'master_salesman':getattr(r,'master_salesman','') or '',
              'visits':int(counts[r.sender_id])}
             for r in activity.itertuples() if str(r.sender_id) in required-submitted]
    return {'day':day,'visit_senders':len(active),'required_senders':len(required),'exempt_supervisors':len(exempt),
            'supervisor_reports':len(exempt & submitted),'matched_reports':len(required & submitted),
            'other_report_senders':len(submitted-active),'missing':sorted(missing,key=lambda r:(r['region'],r['salesman']))}



def _safe_excel_text(value):
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text


def missing_reports(visits,reports,start,end,region='',search=''):
    """Check all submissions before applying the export's display filters."""
    import pandas as pd
    selected=visits.loc[visits.visit_date.between(pd.Timestamp(start),pd.Timestamp(end))]
    query=search.strip().casefold()
    result=[]
    for stamp,group in selected.groupby('visit_date'):
        day=stamp.date().isoformat()
        for person in submission_coverage(group,reports,day)['missing']:
            if region and person['region']!=region:continue
            names=' '.join(str(person[k]) for k in ('master_salesman','salesman','employee_id'))
            if query and query not in names.casefold():continue
            result.append({'day':day,**person})
    return result


STATUS_LABELS={
    'submitted':'Submitted report', 'visited':'Visited but no report',
    'inactive':'No visit and no report', 'report_only':'Report without recorded visits',
    'exempt':'Supervisor — exempt', 'unlinked':'Unlinked account — verify'}

def roster_coverage(visits,reports,start,end,roster,links,supervisors):
    """One employee per calendar day. Keep unmapped senders outside roster counts."""
    from collections import defaultdict, Counter
    import pandas as pd
    staff={r['employee_id']:r for r in roster if r['status'] in ('Employee','Resigned') and r['employee_id']}
    accounts=defaultdict(list)
    for link in links:
        if link['employee_id'] in staff and link['sender_id']:
            accounts[link['employee_id']].append(str(link['sender_id']))
    linked={s for group in accounts.values() for s in group}
    counts=Counter()
    activity={}
    selected=visits.loc[visits.visit_date.between(pd.Timestamp(start),pd.Timestamp(end))]
    for v in selected.itertuples():
        if pd.isna(v.sender_id) or not v.sender_id:continue
        key=(v.visit_date.date().isoformat(),str(v.sender_id))
        counts[key]+=1
        activity[key]=(v.salesman,str(v.region))
    submitted=set()
    for r in reports:
        if not r['date_confirmed']:continue
        key=(r['report_date'],str(r['sender_id']))
        submitted.add(key)
        activity[key]=(r['salesman'],str(r['region']))
    rows=[]
    days=[stamp.date().isoformat() for stamp in pd.date_range(start,end)]
    for employee,person in staff.items():
        ids=accounts[employee]
        name=person['salesman']
        exempt=person.get('responsible_district','').lower().startswith('supervisor') or any(
            report_supervisor(s,name,supervisors) for s in ids or [''])
        for day in days:
            if person.get('start_date') and day<person['start_date']:continue
            if person.get('resigned_on') and day>=person['resigned_on']:continue
            n=sum(counts[day,s] for s in ids)
            sent=any((day,s) in submitted for s in ids)
            if exempt:status='exempt'
            elif not ids:status='unlinked'
            elif sent:status='submitted' if n else 'report_only'
            else:status='visited' if n else 'inactive'
            rows.append(dict(day=day,employee_id=employee,salesman=name,region=person['master_region'],
                             sender_id=', '.join(ids),visits=n if ids else None,reported=sent if ids else None,status=status))
    unmatched=[]
    for (day,sender),(name,region) in activity.items():
        if sender in linked:continue
        status='exempt' if report_supervisor(sender,name,supervisors) else 'unlinked'
        unmatched.append(dict(day=day,employee_id='',salesman=name,region=region,sender_id=sender,
                              visits=counts[day,sender],reported=(day,sender) in submitted,status=status))
    sort_key=lambda r:(r['day'],r['region'],r['salesman'])
    return dict(rows=sorted(rows,key=sort_key),unmatched=sorted(unmatched,key=sort_key),labels=STATUS_LABELS)


def orders_excel_export(rows, start=None, end=None, targets=None, missing=None, coverage=None):
    """Build a formatted .xlsx report workbook with Summary and Orders detail sheets."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    from sales_targets import load_targets, comparison, month_weekdays, all_targets_summary
    targets=load_targets() if targets is None else targets
    dated=[r['report_date'] for r in rows if r.get('report_date') and r.get('date_confirmed',True)]
    period_start=start or (min(dated) if dated else None)
    period_end=end or (max(dated) if dated else None)
    summary_groups=[]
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
    overall_header=summary.max_row-1
    summary_groups.append((summary.max_row,6,confirmed))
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
        summary_groups.append((summary.max_row,7,[r for r in confirmed if str(r.get('region') or r.get('zone') or 'Unknown')==reg]))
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
        summary_groups.append((summary.max_row,7,confirmed))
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
        summary_groups.append((summary.max_row,9,[r for r in confirmed if (str(r.get('region') or r.get('zone') or ''),r.get('master_salesman') or r.get('salesman') or r.get('reported_name') or 'Unknown',r.get('employee_id') or '')==(reg,salesman,emp_id)]))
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
        summary_groups.append((summary.max_row,9,confirmed))

    # Product units stay separate. Daily target is averaged across selected weekdays.
    extra_headers=['Total CRT (pcs)','Total TPP (USD)','CRT Daily Target (pcs)','TPP Daily Target (USD)',
                   'CRT Period Target (pcs)','TPP Period Target (USD)','CRT VS Daily Target (%)' if period_start==period_end else 'CRT VS Period Target (%)',
                   'TPP VS Daily Target (%)' if period_start==period_end else 'TPP VS Period Target (%)','CRT comparison status','TPP comparison status']
    for rownum,first in [(overall_header,6),(reg_head_row,7),(sm_head_row,9)]:
        for offset,label in enumerate(['Total CRT (pcs)','Total TPP (USD)','Daily Target CRT (pcs)','Daily Target TPP (USD)']):summary.cell(rownum,first+offset,label)
        style_header(summary,rownum,first+3)
        summary.row_dimensions[rownum].height=44
        for cell in summary[rownum]:cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    def append_comparison(sheet,rownum,first,items,begin,finish,scope='Salesman',region_filter=None,use_dash=False):
        result=comparison(items,begin,finish,targets) if begin and finish else {p:dict(actual=None,daily_target=None,period_target=None,rate=None,status='Unknown period') for p in ('CRT','TPP')}
        if begin and finish and scope in ('Overall','Region'):
            pool=all_targets_summary(begin,finish,targets,region=region_filter if scope=='Region' else None)
            for prod in ('CRT','TPP'):
                result[prod]['daily_target']=pool[prod]['daily_target']
                result[prod]['period_target']=pool[prod]['period_target']
                if pool[prod]['daily_target'] is not None and result[prod]['status']=='Missing target':
                    result[prod]['status']='Pool target'
        c,t=result['CRT'],result['TPP']
        values=[c['actual'],t['actual'],c['daily_target'],t['daily_target'],c['period_target'],t['period_target'],None,None,c['status'],t['status']]
        for offset,value in enumerate(values):
            if use_dash and offset<6:
                missing_label='-'
            else:
                missing_label='Not reported' if offset<2 else 'Missing target' if offset<6 else 'n.a.'
            cell=sheet.cell(rownum,first+offset,missing_label if value is None else value)
            cell.number_format='#,##0.00' if offset in (1,2,3,4,5) else '#,##0'
            cell.alignment=Alignment(horizontal='right',vertical='center')
            cell.border=border
        for offset,item in [(6,c),(7,t)]:
            cell=sheet.cell(rownum,first+offset)
            actual_col=get_column_letter(first+(offset-6))
            target_col=get_column_letter(first+4+(offset-6))
            cell.value=f'=IFERROR({actual_col}{rownum}/{target_col}{rownum},"n.a.")' if item['rate'] is not None else 'n.a.'
            cell.number_format='0.0%'
    details=wb.create_sheet('Target comparison')
    details.append(['Scope','Salesman / Region','Employee ID',*extra_headers])
    style_header(details,1,13)
    details.row_dimensions[1].height=44
    for cell in details[1]:cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for rownum,first,items in summary_groups:
        scope='Overall' if first==6 else 'Region' if first==7 else 'Salesman'
        label='All' if first==6 else summary.cell(rownum,1).value
        is_region_row=scope=='Region' and label!='Total'
        eff_scope='Overall' if (scope=='Region' and label=='Total') or (scope=='Salesman' and label=='Total') else scope
        details.append([scope,label,summary.cell(rownum,2).value if first==9 else ''])
        detail_row=details.max_row
        append_comparison(details,detail_row,4,items,period_start,period_end,scope=eff_scope,region_filter=label if is_region_row else None,use_dash=True)
        for offset,source_col in enumerate(['D','E','F','G']):
            cell=summary.cell(rownum,first+offset,f"='Target comparison'!{source_col}{detail_row}")
            cell.number_format='#,##0' if offset==0 else '#,##0.00'
            cell.alignment=Alignment(horizontal='right',vertical='center')
            cell.border=border
    details.freeze_panes='D2'
    details.append([])
    details.append(['Monthly target / Monday-Friday days; public holidays included. See Target inputs for source amounts.'])
    details.append(['For date ranges: VS Daily Target = average orders per selected weekday / average daily target, equivalent to actual / period target.'])
    details.append(['Targets include every selected weekday for represented employees, even days without reports. Incomplete comparisons show n.a.'])
    details.append(['Actual totals may be partial. Missing amounts and targets are not zero. Weekend-only comparisons show n.a.'])
    fit_columns(details,max_width=36)
    for col in range(4,14):details.column_dimensions[get_column_letter(col)].width=24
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

    # Append product amounts without changing the established order-count columns.
    ws.cell(1,10,'Reported CRT (pcs)');ws.cell(1,11,'Reported TPP (USD)')
    style_header(ws,1,11)
    for idx,r in enumerate(rows,2):
        ws.cell(idx,10,r.get('crt_pcs') if r.get('crt_pcs') is not None else 'Not reported')
        ws.cell(idx,11,r.get('tpp_usd') if r.get('tpp_usd') is not None else 'Not reported')
        ws.cell(idx,11).number_format='#,##0.00'
    if rows:ws.auto_filter.ref=f'A1:K{len(rows)+1}'
    ws.column_dimensions['J'].width=24;ws.column_dimensions['K'].width=24
    for offset,label in enumerate(extra_headers[2:],12):ws.cell(1,offset,label.replace('Period Target (', 'Selected Day Target (').replace('VS Period Target', 'VS Daily Target'))
    style_header(ws,1,19)
    ws.row_dimensions[1].height=44
    for cell in ws[1]:cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for idx,r in enumerate(rows,2):
        if r.get('date_confirmed',True) and r.get('report_date'):
            append_comparison(ws,idx,10,[r],r['report_date'],r['report_date'])
    if rows:ws.auto_filter.ref=f'A1:S{len(rows)+1}'
    for col in range(12,20):ws.column_dimensions[get_column_letter(col)].width=23

    # Traceable target inputs, excluding source subtotal rows.
    inputs=wb.create_sheet('Target inputs')
    inputs.append(['Month','Employee ID','Salesman','Region','Product','Unit','Monthly target','Weekdays','Daily target','Source','Source row'])
    style_header(inputs,1,11)
    from datetime import date
    for key,target in sorted(targets.items()):
        if target['employee_id'] not in {str(r.get('employee_id') or '') for r in confirmed}:continue
        if period_start and period_end and not period_start[:7]<=target['month']<=period_end[:7]:continue
        inputs.append([target['month'],target['employee_id'],_safe_excel_text(target.get('salesman','')),target.get('region',''),target['product'],target['unit'],float(target['monthly_target']),month_weekdays(date.fromisoformat(target['month']+'-01')),None,_safe_excel_text(target.get('source','')),target.get('source_row','')])
        n=inputs.max_row;inputs.cell(n,9,f'=G{n}/H{n}').number_format='#,##0.00'
        inputs.cell(n,7).number_format='#,##0.00'
    inputs.freeze_panes='C2';fit_columns(inputs)

    product_sheet=wb.create_sheet('Product totals')
    product_sheet.append(['Reported totals across both channels; partial when reports are missing amounts. Unconfirmed dates excluded.'])
    product_sheet.append(['Scope','Date / Region / Salesperson','Reports','CRT reports with amount','Reported CRT (pcs)','TPP reports with amount','Reported TPP (USD)'])
    style_header(product_sheet,2,7)
    groups={('Overall','All'):confirmed}
    for r in confirmed:
        for scope,label in [('Date',r.get('report_date') or 'Unknown'),('Region',str(r.get('region') or 'Unknown')),('Salesperson',(r.get('master_salesman') or r.get('salesman') or 'Unknown')+' · '+str(r.get('sender_id') or r.get('employee_id') or ''))]:
            groups.setdefault((scope,label),[]).append(r)
    from decimal import Decimal
    for (scope,label),items in groups.items():
        crt=[r['crt_pcs'] for r in items if r.get('crt_pcs') is not None]
        tpp=[Decimal(str(r['tpp_usd'])) for r in items if r.get('tpp_usd') is not None]
        product_sheet.append([scope,_safe_excel_text(label),len(items),len(crt),sum(crt) if crt else 'Unknown',len(tpp),float(sum(tpp)) if tpp else 'Unknown'])
        style_row(product_sheet,product_sheet.max_row,7,numeric_cols=(3,4,5,6,7))
        product_sheet.cell(product_sheet.max_row,7).number_format='#,##0.00'
    product_sheet.freeze_panes='C3'
    fit_columns(product_sheet)

    for sheet in (details,inputs,product_sheet):sheet.sheet_state='hidden'
    summary.append([])
    summary.append(['Totals use reported amounts only; missing amounts are not zero. Daily target = monthly target / Monday-Friday days in that month.'])
    summary.cell(summary.max_row,1).alignment=Alignment(wrap_text=True,vertical='center')
    summary.merge_cells(start_row=summary.max_row,start_column=1,end_row=summary.max_row,end_column=12)
    summary.row_dimensions[summary.max_row].height=32

    if coverage is not None:
        from collections import Counter
        counts=Counter(r['status'] for r in coverage['rows'])
        summary.append([])
        summary.append(['Roster status','Employee-days'])
        style_header(summary,summary.max_row,2)
        for code,label in STATUS_LABELS.items():
            summary.append([label,counts[code]])
        summary.append(['Roster by calendar day using available employment dates. Unmatched Telegram accounts are listed separately.'])
        missing=[r for r in coverage['rows'] if r['status'] in ('visited','inactive')]
        for title,records in [('Roster status',coverage['rows']),('Unmatched accounts',coverage['unmatched'])]:
            tab=wb.create_sheet(title)
            tab.append(['Date','Region','Salesman','Employee ID','Recorded visits','Report received','Status','Telegram ID'])
            style_header(tab,1,8)
            tab.freeze_panes='D2'
            for idx,r in enumerate(records,2):
                tab.append([date.fromisoformat(r['day']),_safe_excel_text(r['region']),_safe_excel_text(r['salesman']),
                            _safe_excel_text(r['employee_id']),r['visits'],{True:'Yes',False:'No',None:'Verify'}[r['reported']],
                            STATUS_LABELS[r['status']],_safe_excel_text(r['sender_id'])])
                style_row(tab,idx,8,numeric_cols=(5,),fill=stripe_fill if idx%2 else None)
                tab.cell(idx,1).number_format='dd/mm/yyyy'
            if records:tab.auto_filter.ref=f'A1:H{len(records)+1}'
            for col,width in zip('ABCDEFGH',(16,12,36,18,20,21,38,30)):tab.column_dimensions[col].width=width
    if missing is not None:
        follow=wb.create_sheet('Missing reports')
        follow.append(['Date','Region','Salesman','Employee ID','Recorded visits','Telegram ID','Report status'])
        style_header(follow,1,7)
        follow.freeze_panes='D2'
        for index,person in enumerate(missing,2):
            follow.append([date.fromisoformat(person['day']),_safe_excel_text(person['region']),
                           _safe_excel_text(person.get('master_salesman') or person['salesman']),
                           _safe_excel_text(person['employee_id'] or 'Unlinked'),person['visits'],
                           _safe_excel_text(person['sender_id']),STATUS_LABELS.get(person.get('status'),'No matched report')])
            style_row(follow,index,7,numeric_cols=(5,),fill=stripe_fill if index%2 else None)
            follow.cell(index,1).number_format='dd/mm/yyyy'
        if missing:follow.auto_filter.ref=f'A1:G{len(missing)+1}'
        else:follow.append(['No missing reports found for these filters.'])
        for column,width in zip('ABCDEFG',(17,12,36,19,21,21,26)):
            follow.column_dimensions[column].width=width
        summary.append([f'Missing reports: {len(missing)} salesperson-days. See the Missing reports sheet for follow-up.'])
        summary.cell(summary.max_row,1).font=bold_font
        follow.append([])
        follow.append(['Linked salespeople without a dated report, including days without visits. Exempt supervisors are excluded.'])
        follow.append(['Check late submissions and invalid dates before following up. The Needs review filter applies only to submitted reports.'])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
