import io
import unittest
from datetime import datetime
from openpyxl import load_workbook
from order_reports import parse_summary, orders_excel_export

OLD='''Date: 03-12-2026
Zone: 01
Sales Name: Test Person
Visit Depot: 12 Depots
I. Depot Order: 1 Depots
1- Name Depot = Shop One (TPP+CRT)
II. Order by Phone/Tele: 1 Depots
1- Name Depot = Shop Two (TPP)
'''

class ProductTotalTests(unittest.TestCase):
    def parse(self,tail=''):
        return parse_summary(OLD+tail,datetime(2026,12,4,1))

    def test_old_and_new_keep_customer_counts_and_late_date(self):
        old=self.parse();new=self.parse('III. DAILY TOTALS\nTotal CRT: 10,000 pcs\nTotal TPP: 500.25 USD\n+Remark: Done\nអរគុណ')
        self.assertIsNone(old['crt_pcs']);self.assertIsNone(old['tpp_usd'])
        self.assertEqual(old['sections'],new['sections'])
        self.assertEqual(new['crt_pcs'],10000);self.assertEqual(new['tpp_usd'],500.25)
        self.assertTrue(new['late']);self.assertEqual(new['report_date'],'2026-12-03')
        self.assertEqual(new['issues'],[])

    def test_khmer_digits_zero_and_currency_symbol(self):
        row=self.parse('Total CRT: ០ pcs\nTotal TPP: ៥០០$')
        self.assertEqual(row['crt_pcs'],0);self.assertEqual(row['tpp_usd'],500)

    def test_invalid_missing_and_duplicate_are_not_zero(self):
        for tail in ['III. DAILY TOTALS','Total CRT: -3 pcs','Total CRT: 1.5 pcs','Total CRT: 10,00 pcs','Total TPP: 5 KHR','Total TPP: 2.333 USD','Total TPP: NaN USD','Total TPP: 10 USD\nTotal TPP: 20 USD']:
            with self.subTest(tail=tail):
                row=self.parse(tail)
                self.assertIsNone(row['crt_pcs']);self.assertIsNone(row['tpp_usd']);self.assertTrue(row['issues'])

    def test_remark_numbers_are_not_product_totals(self):
        self.assertIsNone(self.parse('+Remark: previous day\nTotal TPP: 800 USD')['tpp_usd'])

    def test_observed_total_label_variations(self):
        for line,value in [('Total TPP Sold volume: 500$',500),('Total Sold TPP:100$',100),
                           ('Total TPP daily sale volume : 6,157$',6157),('Total TPPsold:900$',900),
                           ('Total TPP = 400$ USD',400),('Total TPP:00',0)]:
            with self.subTest(line=line):
                row=self.parse(line)
                self.assertEqual(row['tpp_usd'],value)
                self.assertEqual(row['sections'],self.parse()['sections'])
        for line,value in [('*Total:CRT=2230 សន្លឹក',2230),('#CRT Total = 2496pcs',2496),
                           ('Totall = 3400pcs (CRT)',3400),('-Total Sale volume CRT:2499pcs',2499),
                           ('Total CRT:00',0),('Total CRT Sod volume: 4000pcs',4000)]:
            with self.subTest(line=line):self.assertEqual(self.parse(line)['crt_pcs'],value)
        self.assertIsNone(self.parse('Total CRT = Pcs')['crt_pcs'])
        self.assertIsNone(self.parse('Total CRT: 5 depots')['crt_pcs'])
        self.assertIsNone(self.parse('Total TPP: 10 USD\nTotal Sold TPP:20$')['tpp_usd'])

    def test_pipeline_saves_new_totals_and_retains_old_version(self):
        import tempfile
        import json
        from pathlib import Path
        from types import SimpleNamespace
        from datetime import timezone
        from sqlalchemy import create_engine, select
        from sales_pipeline import metadata, order_reports, persist_order_reports
        from order_reports import read_orders
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'orders.db'
            engine=create_engine('sqlite:///'+path.as_posix());metadata.create_all(engine)
            now=datetime(2026,12,4,tzinfo=timezone.utc)
            messages=[SimpleNamespace(id=i,sender_id=123,date=now,edit_date=None,raw_text=text) for i,text in enumerate([OLD,OLD+'Total CRT: 10000 pcs\nTotal TPP: 500.25 USD'],1)]
            for _ in range(2):persist_order_reports(engine,messages,-1001,'Sales Execution-Region 1',datetime(2026,12,3,tzinfo=timezone.utc),datetime(2026,12,5,tzinfo=timezone.utc),{123:'Test'})
            with engine.connect() as conn:
                saved=conn.execute(select(order_reports.c.parsed_json).where(order_reports.c.message_id==2)).scalar_one()
                self.assertEqual(json.loads(saved)['crt_pcs'],10000)
            engine.dispose()
            rows=read_orders('2026-12-03','2026-12-03',path)
            self.assertEqual(len(rows),1);self.assertEqual(rows[0]['tpp_usd'],500.25)
            self.assertIsNone(rows[0]['versions'][0]['tpp_usd'])

    def test_excel_preserves_unknown_and_decimal_with_coverage(self):
        new=self.parse('Total CRT: 10000 pcs\nTotal TPP: 500.25 USD')
        old=self.parse();invalid={**new,'date_confirmed':False,'tpp_usd':999}
        wb=load_workbook(io.BytesIO(orders_excel_export([new,old,invalid])))
        self.assertEqual(wb['Orders']['J2'].value,10000)
        self.assertEqual(wb['Orders']['K2'].value,500.25)
        self.assertEqual(wb['Orders']['K3'].value,'Not reported')
        self.assertEqual(wb['Product totals']['C3'].value,2)
        self.assertEqual(wb['Product totals']['D3'].value,1)
        self.assertEqual(wb['Product totals']['G3'].value,500.25)
