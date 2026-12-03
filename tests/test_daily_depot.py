import unittest
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient
from dashboard_data import ROOT, normalize
from daily_depot import daily_rows, daily_summary
from dashboard_api import app

class DailyDepotTests(unittest.TestCase):
    def sample(self):
        return normalize(pd.DataFrame({'Date':['2026-11-18']*3+['2026-11-17'],
          'Visit Time':['09:00','10:00','11:00','09:00'],'Region':[1,1,2,2],
          'Salesman':['A','A','B','B'],'sender_id':['1','1','2','2'],
          'Depot':['Shop A','shop a','','Shop C'], 'Latitude':[12,None,13,12], 'Longitude':[104,None,105,104]}))
    def test_metrics_do_not_invent_product_or_order_data(self):
        summary=daily_summary(daily_rows(self.sample().iloc[:3]))
        self.assertEqual(summary,{'total':3,'people':2,'depots':1,'gps':2,'missing':1})
        self.assertNotIn('orders',summary)
    def test_endpoint_day_and_metadata(self):
        with patch('dashboard_api.source_data',return_value=(ROOT/'data/sales_execution.db',1,self.sample(),pd.DataFrame())):
            response=TestClient(app).get('/api/daily-depots?day=2026-11-18')
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            self.assertEqual(data['summary']['total'],3)
            self.assertEqual(len(data['rows']),3)
            self.assertEqual(set(data['journeys']), {'1','2'})
            self.assertTrue(all(not p['connect'] for journey in data['journeys'].values() for p in journey))
            self.assertTrue(all(p['gps'].startswith('2026-11-18') for journey in data['journeys'].values() for p in journey))
            self.assertEqual(data['dates'],['2026-11-18','2026-11-17'])
            self.assertTrue(all(r['visit_time_local'].startswith('2026-11-18') for r in data['rows']))
            empty=TestClient(app).get('/api/daily-depots?day=2026-11-01').json()
            self.assertEqual(empty['summary']['total'],0)
            self.assertEqual(empty['rows'],[])
    def test_historical_day_routes_keep_original_gps_order(self):
        frame=self.sample()
        frame.loc[0,'location_time_local']=pd.Timestamp('2026-11-18 09:00')
        frame.loc[1,'location_time_local']=pd.Timestamp('2026-11-18 10:30')
        frame.loc[1,['latitude','longitude','has_gps','coordinate_status']]=[12.1,104.1,True,'Ready to map']
        with patch('dashboard_api.source_data',return_value=(ROOT/'data/sales_execution.db',1,frame,pd.DataFrame())):
            data=TestClient(app).get('/api/daily-depots?day=2026-11-18').json()
        points=data['journeys']['1']
        self.assertEqual(len(points),2)
        self.assertTrue(points[1]['connect'])
        self.assertEqual(points[1]['previous_id'],points[0]['id'])
        self.assertEqual(points[1]['gap_minutes'],90)
        self.assertTrue(points[1]['long_gap'])
