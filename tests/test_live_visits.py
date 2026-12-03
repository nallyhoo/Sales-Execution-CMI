import unittest
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient
from dashboard_api import app, LiveMode, live_mode
from dashboard_data import normalize, ROOT

class LiveTests(unittest.TestCase):
    def test_today_feed_latest_visit_and_last_gps(self):
        df=normalize(pd.DataFrame({'Date':['2026-11-18']*3+['2026-11-17'],
            'Visit Time':['09:00:00','09:30:00','09:45:00','11:00:00'],
            'Location Time':['09:00:00',None,'09:45:00','11:00:00'],
            'Salesman':['A','A','B','C'],'Region':[1,1,2,1],
            'Latitude':[12,None,13,12],'Longitude':[104,None,105,104]}))
        with patch('dashboard_api.source_data',return_value=(ROOT/'data/sales_execution.db',1,df,pd.DataFrame())), patch('dashboard_api.local_now',return_value=pd.Timestamp('2026-11-18 10:00:00')),patch('dashboard_api.today',return_value=pd.Timestamp('2026-11-18').date()):
            r=TestClient(app).get('/api/live'); self.assertEqual(r.status_code,200)
            data=r.json(); self.assertEqual(data['total'],3); self.assertEqual(data['people'],2)
            self.assertEqual(data['feed'][0]['salesman'],'B')
            a=next(x for x in data['latest'] if x['salesman']=='A')
            self.assertEqual(a['coordinate_status'],'Missing GPS')
            self.assertEqual(len(data['points']),2)
            self.assertFalse(data['fresh'])
            regional=TestClient(app).get('/api/live?region=1').json()
            self.assertEqual(regional['total'],2)

    def test_live_lease_renew_and_stop(self):
        with patch('dashboard_api.live_until',0),patch('dashboard_api.time.monotonic',return_value=100),patch('dashboard_api.runner.next_auto_sync',999),patch('dashboard_api.runner.start',return_value=True) as start:
            self.assertTrue(live_mode(LiveMode(enabled=True))['enabled'])
            import dashboard_api
            self.assertEqual(dashboard_api.live_until,190)
            self.assertEqual(dashboard_api.runner.next_auto_sync,1000)
            from dashboard_api import today
            start.assert_called_once_with(today().isoformat())
            live_mode(LiveMode(enabled=True))
            start.assert_called_once()
            self.assertFalse(live_mode(LiveMode(enabled=False))['enabled'])
            self.assertEqual(dashboard_api.live_until,0)
