import io
import unittest
from datetime import date
from openpyxl import load_workbook
from sales_targets import comparison, month_weekdays
from order_reports import orders_excel_export

def targets(month='2026-12',crt=23000,tpp=2300):
    return {(month,'1',p):{'month':month,'employee_id':'1','product':p,'unit':unit,'monthly_target':str(value)} for p,unit,value in [('CRT','pcs',crt),('TPP','USD',tpp)]}

def report(day='2026-12-03',crt=1000,tpp=50):
    return {'employee_id':'1','salesman':'Test','region':'1','report_date':day,'date_confirmed':True,'crt_pcs':crt,'tpp_usd':tpp}

class TargetTests(unittest.TestCase):
    def test_weekdays_and_daily_rate(self):
        self.assertEqual(month_weekdays(date(2026,12,3)),23)
        self.assertEqual(month_weekdays(date(2024,2,1)),21)
        c=comparison([report()],'2026-12-03','2026-12-03',targets())
        self.assertEqual(c['CRT']['daily_target'],1000)
        self.assertEqual(c['CRT']['rate'],1)
        self.assertEqual(c['TPP']['rate'],.5)

    def test_missing_days_do_not_reduce_target(self):
        c=comparison([report()],'2026-12-01','2026-12-03',targets())
        self.assertEqual(c['CRT']['period_target'],3000)
        self.assertIsNone(c['CRT']['rate'])
        self.assertEqual(c['CRT']['status'],'Incomplete reports')

    def test_missing_amount_target_zero_and_weekend(self):
        self.assertIsNone(comparison([report(crt=None)],'2026-12-03','2026-12-03',targets())['CRT']['actual'])
        self.assertEqual(comparison([report(crt=0)],'2026-12-03','2026-12-03',targets())['CRT']['rate'],0)
        self.assertIsNone(comparison([report()],'2026-12-03','2026-12-03',targets(crt=0))['CRT']['rate'])
        self.assertEqual(comparison([report()],'2026-12-03','2026-12-03',{})['CRT']['status'],'Missing target')
        self.assertIsNone(comparison([report('2026-12-05')],'2026-12-05','2026-12-05',targets())['CRT']['rate'])
        self.assertEqual(comparison([report('2026-12-05')],'2026-12-05','2026-12-05',targets())['CRT']['daily_target'],1000)
        self.assertIsNone(comparison([report('2026-12-05')],'2026-12-05','2026-12-05',{})['CRT']['daily_target'])

    def test_month_boundary_and_no_target_reuse(self):
        rows=[report('2026-11-30'),report('2026-12-01')]
        t={**targets('2026-11',crt=21000),**targets()}
        c=comparison(rows,'2026-11-30','2026-12-01',t)
        self.assertEqual(c['CRT']['period_target'],2000)
        self.assertEqual(c['CRT']['rate'],1)
        self.assertIsNone(comparison(rows,'2026-11-30','2026-12-01',targets())['CRT']['period_target'])

    def test_export_summary_columns_and_formula(self):
        wb=load_workbook(io.BytesIO(orders_excel_export([report()],'2026-12-03','2026-12-03',targets())))
        sheet=wb['Summary']
        header=next(i for i in range(1,sheet.max_row+1) if sheet.cell(i,1).value=='Salesman')
        self.assertEqual(sheet.cell(header,9).value,'Total CRT (pcs)')
        self.assertEqual(sheet.max_column,12)
        self.assertEqual(sheet.cell(header,12).value,'Daily Target TPP (USD)')
        self.assertEqual(sheet.cell(header+1,11).number_format,'#,##0.00')
        self.assertTrue(sheet.cell(header+1,12).value.startswith("='Target comparison'!G"))
        self.assertEqual(wb['Target comparison']['F2'].value,1000)
        self.assertEqual(wb['Target comparison']['G2'].value,100)
        self.assertEqual(sheet.cell(header,11).value,'Daily Target CRT (pcs)')
        self.assertTrue(sheet.cell(header+1,9).value.startswith("='Target comparison'!D"))
        self.assertTrue(sheet.cell(header+1,11).value.startswith("='Target comparison'!F"))
        self.assertEqual(wb['Target comparison']['D2'].value,1000)
        self.assertEqual(wb['Target comparison']['J2'].value,'=IFERROR(D2/H2,"n.a.")')
        self.assertEqual(wb['Orders']['N2'].value,1000)
        self.assertEqual(wb['Target inputs']['H2'].value,23)
        self.assertEqual([s.title for s in wb if s.sheet_state=='visible'],['Summary','Orders'])
        for name in ['Target comparison','Target inputs','Product totals']:
            self.assertEqual(wb[name].sheet_state,'hidden')
