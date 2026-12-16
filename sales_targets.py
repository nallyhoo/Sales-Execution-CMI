"""Monthly employee targets and weekday-only pacing. No fuzzy name matching."""
import calendar
import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

TARGET_FILE=Path(__file__).resolve().parent/'reference/monthly_targets.csv'
FIELDS=['month','employee_id','salesman','region','product','unit','monthly_target','source','source_row']

def import_targets(path, product, year):
    from openpyxl import load_workbook
    if product not in ('CRT','TPP'):raise ValueError('Product must be CRT or TPP')
    with Path(path).open('rb') as source:
        wb=load_workbook(source,read_only=True,data_only=True)
        sheet=wb['Export']
        rows=list(sheet.values)
        wb.close()
    month_label=str(rows[0][5]).strip()
    months={name.lower():i for i,name in enumerate(calendar.month_name) if name}
    if month_label.lower() not in months:raise ValueError('Unrecognised target month')
    if rows[1][3:6]!=('Sales Employee ID','Actual','Target'):raise ValueError('Unexpected target columns')
    month=date(year,months[month_label.lower()],1).strftime('%Y-%m')
    result=[];seen=set()
    for number,row in enumerate(rows[2:],3):
        if row[3] is None:
            if str(row[2]).strip().lower()=='total' or not any(row):continue
            raise ValueError(f'Missing employee ID at row {number}')
        employee=str(row[3]).strip()
        if employee.endswith('.0'):employee=employee[:-2]
        if not employee.isdigit() or employee in seen:raise ValueError(f'Invalid or repeated employee ID at row {number}')
        seen.add(employee)
        value=Decimal(str(row[5]))
        if not value.is_finite() or value<0:raise ValueError(f'Invalid target at row {number}')
        result.append(dict(zip(FIELDS,[month,employee,str(row[2]).strip(),str(row[0]).removeprefix('R'),product,'pcs' if product=='CRT' else 'USD',str(value),Path(path).name,number])))
    return result

def load_targets(path=TARGET_FILE):
    if not Path(path).exists():return {}
    with Path(path).open(encoding='utf-8-sig',newline='') as source:rows=list(csv.DictReader(source))
    targets={}
    for row in rows:
        key=(row['month'],row['employee_id'],row['product'])
        value=Decimal(row['monthly_target'])
        if key in targets or not value.is_finite() or value<0:raise ValueError('Invalid or duplicate monthly target')
        targets[key]=row
    return targets

def weekdays(start,end):
    return [start+timedelta(days=i) for i in range((end-start).days+1) if (start+timedelta(days=i)).weekday()<5]

def month_weekdays(day):
    return len(weekdays(day.replace(day=1),day.replace(day=calendar.monthrange(day.year,day.month)[1])))

def comparison(rows,start,end,targets):
    """Scope is employees represented by reports, with a full selected-period denominator."""
    dates=weekdays(date.fromisoformat(start),date.fromisoformat(end))
    # Weekend reports still display the month's standard daily target.
    pacing_dates=dates or [date.fromisoformat(start)]
    employees={str(r.get('employee_id') or '') for r in rows}
    months=sorted({d.strftime('%Y-%m') for d in pacing_dates})
    results={}
    for product,key in [('CRT','crt_pcs'),('TPP','tpp_usd')]:
        known=[Decimal(str(r[key])) for r in rows if r.get(key) is not None]
        actual=sum(known) if known else None
        target=Decimal(0);daily_pacing=Decimal(0);missing=False
        for employee in employees:
            for month in months:
                record=targets.get((month,employee,product))
                if record is None:missing=True;continue
                month_days=[d for d in dates if d.strftime('%Y-%m')==month]
                month_pacing=[d for d in pacing_dates if d.strftime('%Y-%m')==month]
                daily=Decimal(record['monthly_target'])/month_weekdays(month_pacing[0])
                target+=daily*len(month_days)
                daily_pacing+=daily*len(month_pacing)
        if missing or not rows:target=None
        expected={(e,d.isoformat()) for e in employees for d in dates}
        reported={(str(r.get('employee_id') or ''),r.get('report_date')) for r in rows if r.get(key) is not None}
        complete=bool(rows) and len(known)==len(rows) and expected.issubset(reported)
        rate=actual/target if complete and target is not None and target>0 else None
        status='Missing target' if missing else 'No weekday target' if not dates else 'Incomplete reports' if not complete else 'Zero target' if target==0 else 'Complete'
        results[product]={'actual':float(actual) if actual is not None else None,'period_target':float(target) if target is not None else None,
                          'daily_target':float(daily_pacing/len(pacing_dates)) if target is not None else None,
                          'rate':float(rate) if rate is not None else None,'status':status}
    return results


def all_targets_summary(start,end,targets,region=None):
    """Sum daily and period targets across all employees in targets (optionally filtered by region)."""
    dates=weekdays(date.fromisoformat(start),date.fromisoformat(end))
    pacing_dates=dates or [date.fromisoformat(start)]
    months=sorted({d.strftime('%Y-%m') for d in pacing_dates})
    results={}
    for product in ('CRT','TPP'):
        period_total=Decimal(0);daily_pacing=Decimal(0);found=False
        for (month,_emp_id,prod),record in targets.items():
            if prod!=product or month not in months:continue
            if region is not None and str(record.get('region') or '')!=str(region):continue
            found=True
            month_days=[d for d in dates if d.strftime('%Y-%m')==month]
            month_pacing=[d for d in pacing_dates if d.strftime('%Y-%m')==month]
            daily=Decimal(record['monthly_target'])/month_weekdays(month_pacing[0])
            period_total+=daily*len(month_days)
            daily_pacing+=daily*len(month_pacing)
        results[product]={'period_target':float(period_total) if found else None,
                          'daily_target':float(daily_pacing/len(pacing_dates)) if found else None}
    return results

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Import monthly sales targets, keyed by employee ID.')
    parser.add_argument('--year',type=int,required=True)
    parser.add_argument('--crt',required=True);parser.add_argument('--tpp',required=True)
    args=parser.parse_args()
    records=import_targets(args.crt,'CRT',args.year)+import_targets(args.tpp,'TPP',args.year)
    existing=load_targets()
    replaced={(r['month'],r['product']) for r in records}
    existing={key:value for key,value in existing.items() if (key[0],key[2]) not in replaced}
    for row in records:existing[(row['month'],row['employee_id'],row['product'])]=row
    temporary=TARGET_FILE.with_suffix('.tmp')
    with temporary.open('w',encoding='utf-8',newline='') as target:
        writer=csv.DictWriter(target,fieldnames=FIELDS);writer.writeheader();writer.writerows(existing.values())
    temporary.replace(TARGET_FILE)
    print(f'Imported {len(records)} employee/product targets; subtotal rows excluded.')
