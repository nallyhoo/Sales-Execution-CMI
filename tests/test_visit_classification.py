import unittest
import tempfile
from pathlib import Path
import pandas as pd
from visit_classification import classify, apply, save

class ClassificationTests(unittest.TestCase):
    def test_notice_and_uncertain_captions(self):
        self.assertEqual(classify('ខ្ញុំសុំចុះទីផ្សារយឺតបន្តិច ដោយសារជាប់ជួសជុលម៉ូតូ')[0],'notice')
        self.assertEqual(classify('I am late today because my motorcycle broke down')[0],'notice')
        self.assertEqual(classify('Requesting leave today')[0],'notice')
        self.assertEqual(classify('Meeting with the depot owner')[0],'review')
        self.assertEqual(classify('')[0],'review')
        self.assertEqual(classify('D. Cheang Seth')[0],'visit')

    def test_missing_gps_is_not_reason_to_exclude_and_overrides_survive(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'decisions.db'
            df=pd.DataFrame([{'visit_id':'a','depot':'D. Shop','has_gps':False},{'visit_id':'b','depot':'I am late today','has_gps':True}])
            self.assertEqual(apply(df,'db',path).visit_kind.tolist(),['visit','notice'])
            save('db','b','visit','Confirmed with salesperson',path)
            self.assertEqual(apply(df,'db',path).visit_kind.tolist(),['visit','visit'])
            self.assertEqual(apply(df,'another-source',path).visit_kind.tolist(),['visit','notice'])
            save('db','b','auto',path=path)
            self.assertEqual(apply(df,'db',path).visit_kind.tolist(),['visit','notice'])

    def test_api_counts_and_timers_exclude_non_visits(self):
        from unittest.mock import patch
        from dashboard_api import source_data,history
        from dashboard_data import normalize
        raw=pd.DataFrame({'visit_date':['2026-12-04']*2,'visit_time_local':['2026-12-04 09:00','2026-12-04 11:00'],'location_time_local':['2026-12-04 09:00','2026-12-04 11:00'],'latitude':[12]*2,'longitude':[104]*2,'salesman':['Test']*2,'region':['1']*2,'sender_id':['1']*2,'depot':['D. Shop','I am late'],'visit_id':['a','b']})
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'source.db';path.touch()
            classified=apply(normalize(raw),str(path),Path(folder)/'unused.db')
            with patch('dashboard_api.sources',return_value={'database':path}),patch('dashboard_api.snapshot',return_value=(classified,pd.DataFrame())):
                _,_,visits,_=source_data('database')
                self.assertEqual(visits.visit_id.tolist(),['a'])
                history.cache_clear()
                self.assertTrue(history(str(path),(1,),60).empty)
                from dashboard_data import ongoing_visit_alerts
                alerts=ongoing_visit_alerts(visits,pd.Timestamp('2026-12-04 11:30'))
                self.assertEqual(alerts.iloc[0].elapsed_minutes,150)
