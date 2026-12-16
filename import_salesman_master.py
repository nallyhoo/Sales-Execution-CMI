"""Import the supplied master and conservatively link unique exact Telegram names."""
import csv,json,re,sqlite3
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parent

def canonical(value):
    return re.sub(r'\s+',' ',str(value or '').strip()).casefold()

def main(path):
    workbook=openpyxl.load_workbook(path,read_only=True,data_only=True)
    sheet=workbook['100+']; values=iter(sheet.values); headers=next(values)
    if not {'SALESMAN','EMP ID','REGION','OVERALL LOCATION','COVERAGE'}.issubset(headers):
        raise ValueError('Unexpected master columns')
    reference=ROOT/'reference'
    previous={}
    reserved=set()
    if (reference/'employees.csv').exists():
        with (reference/'employees.csv').open(encoding='utf-8-sig',newline='') as f:
            for link in csv.DictReader(f):
                previous.setdefault(link['employee_id'],[]).append(link)
                reserved.add(link['sender_id'])
    with sqlite3.connect(ROOT/'data/sales_execution.db') as conn:
        telegram=conn.execute('select distinct sender_id,salesman,region from sales_visits').fetchall()
    lookup={}
    for sender,name,region in telegram:
        lookup.setdefault(canonical(name),set()).add(str(sender))
    master=[]; links=[]; review=[]
    for number,values in enumerate(values,2):
        row=dict(zip(headers,values)); name=str(row.get('SALESMAN') or '').strip()
        if not name: continue
        emp=str(row.get('EMP ID') or '').strip()
        vacancy='vacancy' in canonical(name) or not emp.isdigit()
        region=str(row.get('REGION') or '').strip().removeprefix('R')
        record={'employee_id':emp if emp.isdigit() else '', 'salesman':name,'master_region':region,
                'responsible_district':str(row.get('OVERALL LOCATION') or '').strip(),
                'coverage':str(row.get('COVERAGE') or '').strip(),'status':'Vacancy' if vacancy else 'Employee',
                'source_row':number}
        master.append(record)
        if vacancy: continue
        if emp in previous:
            for link in previous.pop(emp):
                links.append({**link,'salesman':name,'master_region':region,
                              'responsible_district':record['responsible_district']})
            continue
        candidates=lookup.get(canonical(name),set())
        if len(candidates)==1 and not candidates.intersection(reserved):
            links.append({'sender_id':next(iter(candidates)),'employee_id':emp,'salesman':name,'bu':'',
                          'master_region':region,'responsible_district':record['responsible_district']})
        else:
            suggested=sorted({f'{sender}: {tname}' for sender,tname,_ in telegram
                if sorted(canonical(tname).split())==sorted(canonical(name).split())})
            review.append({**record,'reason':'Sender already linked' if candidates.intersection(reserved) else 'Multiple Telegram accounts' if candidates else 'No unique exact-name match',
                           'candidates':' | '.join(suggested)})
    if len({r['employee_id'] for r in master if r['status']=='Employee'})!=sum(r['status']=='Employee' for r in master):
        raise ValueError('Duplicate employee IDs need review')
    workbook.close()
    if not links or not master:raise ValueError('Empty or unrecognised roster')
    active_links=len(links)
    # Keep past visits and reports linked without adding former staff to today's roster.
    for old in previous.values():links.extend(old)
    if len({r['sender_id'] for r in links})!=len(links):raise ValueError('One Telegram sender matched multiple master employees')
    pending=[]
    for filename,rows in [('salesman_master.csv',master),('employees.csv',links),('salesman_master_review.csv',review)]:
        target=ROOT/'reference'/filename
        temp=target.with_suffix('.csv.tmp')
        fields=list(rows[0]) if rows else [*master[0],'reason','candidates']
        with temp.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
        pending.append((temp,target))
    for temp,target in pending:temp.replace(target)
    print(json.dumps({'employees':sum(r['status']=='Employee' for r in master),'vacancies':sum(r['status']=='Vacancy' for r in master),'linked':active_links,'review':len(review)}))

if __name__=='__main__':
    import sys
    main(sys.argv[1])
