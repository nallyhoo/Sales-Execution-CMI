import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from sqlalchemy import create_engine, select
from order_reports import parse_summary, read_orders
from sales_pipeline import metadata, order_reports, persist_order_reports

EXAMPLE='''Date: 18.11.2026
+Zone:01
+Sales Name: Chheng Sokrong
+Visit depot:13 depots
+Depot order:0 depot
+Order by phone/tele:02 depots
- Ay Kry (TPP)
- ML (TPP)
*Remark: Convinced depot to buy pipe
Thanks.'''
SPLIT='''Date: 18- November -2026
+Sales: Chhem Ousa
+Visit depot:12depots
+Depot Order (CRT):00
+Depot Order (TPP):00
+Order by phone/tele(CRT):01
- Khai Sophy (Under Nov Kosal)
+Order by PhoneTele(TPP):03
- Maneth
- Sith Thang Vai
- Mean Thavy
Remake: Convinced depot
thanks'''
class OrderTests(unittest.TestCase):
    def test_roster_status_includes_days_without_visits(self):
        import pandas as pd
        import io
        from openpyxl import load_workbook
        from order_reports import roster_coverage,orders_excel_export
        staff=[dict(employee_id=str(i),salesman=str(i),master_region='2',status='Employee',
                    responsible_district='Supervisor' if i==5 else '') for i in range(1,7)]
        links=[dict(employee_id=str(i),sender_id=str(i)) for i in range(1,6)]
        day='2026-12-14'
        visits=pd.DataFrame(dict(visit_date=pd.to_datetime([day]*3),sender_id=['1','2','2'],
                                 salesman=['1','2','2'],region=['2']*3))
        reports=[dict(sender_id=s,salesman=s,region='2',report_date=day,date_confirmed=True,
                      submitted_at='2026-12-15') for s in ['1','4','9']]
        c=roster_coverage(visits,reports,day,'2026-12-15',staff,links,[])
        self.assertEqual([r['status'] for r in c['rows'][:6]],['submitted','visited','inactive','report_only','exempt','unlinked'])
        self.assertEqual(len(c['rows']),12)
        self.assertEqual(len(c['unmatched']),1)
        wb=load_workbook(io.BytesIO(orders_excel_export([],coverage=c)))
        self.assertEqual(wb['Roster status'].max_row,13)
        self.assertEqual(wb['Missing reports'].auto_filter.ref,'A1:G7')
        self.assertEqual(wb['Missing reports']['E2'].value,2)
        self.assertEqual(wb['Missing reports']['E3'].value,0)

    def test_missing_sheet_counts_once_per_sender_day_and_accepts_late_reports(self):
        import io
        import pandas as pd
        from openpyxl import load_workbook
        from order_reports import missing_reports,orders_excel_export
        visits=pd.DataFrame(dict(visit_date=pd.to_datetime(['2026-12-09']*4+['2026-12-10']),
            visit_time_local=pd.date_range('2026-12-09',periods=5,freq='h'),
            sender_id=['1','1','787164012','2','1'],salesman=['Test','Test','Supervisor','Other','Test'],
            region=['1','1','1','2','1'],master_employee_id=['123','123','','','123']))
        reports=[dict(sender_id='1',report_date='2026-12-10',date_confirmed=True,submitted_at='2026-12-11'),
                 dict(sender_id='1',report_date=None,date_confirmed=False)]
        missing=missing_reports(visits,reports,'2026-12-09','2026-12-10','1','123')
        self.assertEqual([(r['day'],r['visits']) for r in missing],[('2026-12-09',2)])
        self.assertEqual(len(missing_reports(visits,reports,'2026-12-09','2026-12-10')),2)
        sheet=load_workbook(io.BytesIO(orders_excel_export([],missing=missing)))['Missing reports']
        self.assertEqual(sheet['D2'].value,'123')
        self.assertEqual(sheet['E2'].value,2)
        self.assertEqual(sheet.auto_filter.ref,'A1:G2')

    def test_example_and_late_date(self):
        row=parse_summary(EXAMPLE,datetime(2026,11,19,0,30))
        self.assertEqual(row['report_date'],'2026-11-18');self.assertTrue(row['late'])
        self.assertEqual((row['visits'],row['depot_orders'],row['phone_orders']),(13,0,2))
        self.assertEqual(row['sections'][1]['customers'][0]['name'],'Ay Kry')
        self.assertEqual(row['issues'],[])
    def test_product_sections(self):
        row=parse_summary(SPLIT,datetime(2026,11,18,20))
        self.assertEqual((row['visits'],row['depot_orders'],row['phone_orders']),(12,0,4))
        self.assertEqual(len(row['sections'][3]['customers']),3)
    def test_template_and_other_messages_excluded(self):
        self.assertIsNone(parse_summary(EXAMPLE.replace('Chheng Sokrong',''),datetime(2026,11,19)))
        self.assertIsNone(parse_summary('Depot: ABC\nOrder: 4',datetime(2026,11,19)))
        self.assertIsNotNone(parse_summary(EXAMPLE+'\n1- Name Depot = AAA (TPP)',datetime(2026,11,19)))
    def test_unknown_date_and_count_not_zero(self):
        row=parse_summary(EXAMPLE.replace('18.11.2026','yesterday').replace('13 depots','many'),datetime(2026,11,19))
        self.assertIsNone(row['report_date']);self.assertIsNone(row['visits']);self.assertFalse(row['date_confirmed'])
    def test_persist_idempotence_revisions_and_cross_date(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'reports.db';engine=create_engine('sqlite:///'+path.as_posix());metadata.create_all(engine)
            now=datetime(2026,11,19,0,30,tzinfo=timezone.utc)
            messages=[SimpleNamespace(id=1,sender_id=123,date=now,edit_date=None,raw_text=EXAMPLE),SimpleNamespace(id=2,sender_id=123,date=now,edit_date=None,raw_text=EXAMPLE.replace('13 depots','14 depots'))]
            for _ in range(2):persist_order_reports(engine,messages,-1001,'Sales Execution-Region 1',datetime(2026,11,18,tzinfo=timezone.utc),datetime(2026,11,20,tzinfo=timezone.utc),{123:'Sender'})
            engine.dispose()
            rows=read_orders('2026-11-18','2026-11-18',path)
            self.assertEqual(len(rows),1);self.assertEqual(rows[0]['visits'],14);self.assertEqual(len(rows[0]['versions']),1)
            self.assertEqual(read_orders('2026-11-19','2026-11-19',path),[])

    def test_no_colon_date_inline_fields_and_empty_product_placeholders(self):
        raw="Date18/11/26\n+Sales Name: A +Visit depot: 4 +Depot Order (CRT):00\n+Depot Order(TPP):1\n- Shop (TPP)\n- (CRT)\n+Order by PhoneTele(TPP):00\n-\n- Name Depot = (TPP)\nRemark: Done"
        row=parse_summary(raw,datetime(2026,11,19))
        self.assertEqual(row['report_date'],'2026-11-18')
        self.assertEqual(row['reported_name'],'A')
        self.assertEqual(row['depot_orders'],1)
        self.assertEqual(len(row['sections'][1]['customers']),1)
        self.assertEqual(row['issues'],[])

    def test_filled_report_with_unused_template_examples_is_kept(self):
        raw="Date:18-Nov-2026\nSales Name: Real Salesperson\nVisit Depot: 12 Depots\nI. Depot Order: 1 Depots\n1- Name Depot = Real Shop (TPP)\n2- Name Depot = BBB (CRT)\n3- Name Depot = CCC (TPP+CRT)\nII. Order by Phone/Tele: 0 Depots\n1- Name Depot = AAA (TPP)\n2- Name Depot = BBB (CRT)\n3- Name Depot = CCC (TPP+CRT)"
        row=parse_summary(raw,datetime(2026,11,19))
        self.assertEqual(row['visits'],12)
        self.assertEqual(row['depot_orders'],1)
        self.assertEqual(row['phone_orders'],0)
        self.assertEqual(row['sections'][0]['customers'],[{'name':'Real Shop','product':'TPP'}])
        self.assertEqual(row['sections'][1]['customers'],[])
        self.assertEqual(row['issues'],[])
        self.assertIsNone(parse_summary(raw.replace('Sales Name: Real Salesperson','Sales Name: '),datetime(2026,11,19)))
    def test_submission_coverage_matches_sender_ids_and_report_date(self):
        import pandas as pd
        from order_reports import submission_coverage
        visits=pd.DataFrame({'visit_date':pd.to_datetime(['2026-11-18']*3+['2026-11-17']), 'visit_time_local':pd.to_datetime(['2026-11-18 09:00','2026-11-18 10:00','2026-11-18 11:00','2026-11-17 09:00']), 'sender_id':['1','1','2','3'],'salesman':['A','A','B','C'],'region':['1']*4})
        reports=[{'sender_id':'1','date_confirmed':True,'report_date':'2026-11-18'}, {'sender_id':'2','date_confirmed':True,'report_date':'2026-11-17'}]
        result=submission_coverage(visits,reports,'2026-11-18')
        self.assertEqual(result['visit_senders'],2)
        self.assertEqual(result['matched_reports'],1)
        self.assertEqual([r['sender_id'] for r in result['missing']],['2'])

    def test_supervisors_are_optional_but_reports_are_preserved(self):
        import pandas as pd
        from order_reports import submission_coverage, report_supervisor
        visits=pd.DataFrame({'visit_date':pd.to_datetime(['2026-11-18']*3),'visit_time_local':pd.to_datetime(['2026-11-18 09:00']*3),'sender_id':['787164012','6374555441','other'],'salesman':['Changed name','MAKARA CHHUM','Salesperson'],'region':['1','2','2']})
        reports=[{'sender_id':'6374555441','date_confirmed':True,'report_date':'2026-11-18'}]
        result=submission_coverage(visits,reports,'2026-11-18')
        self.assertEqual(result['required_senders'],1)
        self.assertEqual(result['exempt_supervisors'],2)
        self.assertEqual(result['supervisor_reports'],1)
        self.assertEqual([r['sender_id'] for r in result['missing']],['other'])
        self.assertEqual(len(reports),1)
        self.assertTrue(report_supervisor('unlinked',' mong  mao '))
        self.assertFalse(report_supervisor('other','MAKARA CHHUM'))
        self.assertFalse(report_supervisor('other','MONG MAO JR'))


    def test_orders_excel_export_columns_and_formula_safety(self):
        import io
        from openpyxl import load_workbook
        from order_reports import orders_excel_export

        payload = orders_excel_export([
            {
                'report_date': '2026-11-18',
                'region': '1',
                'zone': '01',
                'master_salesman': 'Chheng Sokrong',
                'salesman': 'Sokrong',
                'employee_id': 'EMP001',
                'visits': 13,
                'depot_orders': 0,
                'phone_orders': 2,
                'remarks': 'Convinced depot to buy pipe',
                'submitted_at': '2026-11-19T00:30:00+07:00',
            },
            {
                'report_date': None,
                'region': '',
                'zone': '02',
                'master_salesman': '',
                'salesman': '=CMD()',
                'employee_id': '',
                'visits': None,
                'depot_orders': None,
                'phone_orders': None,
                'remarks': '',
                'submitted_at': '2026-11-19T08:15:00+07:00',
            },
        ])
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn('Summary', wb.sheetnames)
        self.assertIn('Orders', wb.sheetnames)
        summary_rows = list(wb['Summary'].iter_rows(values_only=True))
        self.assertEqual(summary_rows[0][0], 'DAILY ORDER REPORT')
        ws = wb['Orders']
        rows = list(ws.iter_rows(values_only=True))
        self.assertEqual(
            rows[0][:9],
            ('Report date', 'Zone / Region', 'Salesman', 'ID', 'Visit depot', 'Depot order', 'Phone / Telegram', 'Remark', 'Submitted (ICT)'),
        )
        self.assertEqual(rows[1][:9], ('2026-11-18', '1', 'Chheng Sokrong', 'EMP001', 13, 0, 2, 'Convinced depot to buy pipe', '2026-11-19 00:30'))
        self.assertEqual(rows[2][:9], ('Unknown', '02', "'=CMD()", None, None, None, None, None, '2026-11-19 08:15'))
        self.assertEqual(rows[3][0], 'Total')

    def test_short_month_year_and_khmer_date_formats(self):
        from order_reports import report_date
        self.assertEqual(report_date('Date: 09-Dec-26\nZone:2'), '2026-12-09')
        self.assertEqual(report_date('Date: ថ្ងៃទី 09 ខែ 12 ឆ្នាំ2026'), '2026-12-09')
        self.assertIsNone(report_date('Date :\xa0\xa0 00-Dec-2026'))
