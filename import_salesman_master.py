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
        candidates=lookup.get(canonical(name),set())
        if len(candidates)==1:
            links.append({'sender_id':next(iter(candidates)),'employee_id':emp,'salesman':name,'bu':'',
                          'master_region':region,'responsible_district':record['responsible_district']})
        else:
            suggested=sorted({f'{sender}: {tname}' for sender,tname,_ in telegram
                if sorted(canonical(tname).split())==sorted(canonical(name).split())})
            review.append({**record,'reason':'Multiple Telegram accounts' if candidates else 'No unique exact-name match',
                           'candidates':' | '.join(suggested)})
    if len({r['employee_id'] for r in master if r['status']=='Employee'})!=sum(r['status']=='Employee' for r in master):
        raise ValueError('Duplicate employee IDs need review')
    if len({r['sender_id'] for r in links})!=len(links):raise ValueError('One Telegram sender matched multiple master employees')
    for filename,rows in [('salesman_master.csv',master),('employees.csv',links),('salesman_master_review.csv',review)]:
        target=ROOT/'reference'/filename
        if filename=='employees.csv' and target.exists():
            with target.open(encoding='utf-8-sig',newline='') as f: existing=list(csv.DictReader(f))
            if existing: raise ValueError('employees.csv already contains mappings; reconcile before importing again')
        with target.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(json.dumps({'employees':sum(r['status']=='Employee' for r in master),'vacancies':sum(r['status']=='Vacancy' for r in master),'linked':len(links),'review':len(review)}))
    workbook.close()

if __name__=='__main__':
    import sys
    main(sys.argv[1])
