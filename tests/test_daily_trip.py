import unittest
import pandas as pd
from dashboard_data import normalize
from daily_trip import trip_people

class TripTests(unittest.TestCase):
    def frame(self):
        return normalize(pd.DataFrame({'visit_date':['2026-12-04']*3,'visit_time_local':['2026-12-04 09:00','2026-12-04 10:00','2026-12-04 11:00'],'location_time_local':['2026-12-04 09:00','2026-12-04 10:00','2026-12-04 11:00'],'latitude':[12,12.1,12.2],'longitude':[104,104.1,104.2],'salesman':['Test']*3,'region':['1']*3,'sender_id':['1']*3,'depot':['A','B','C'],'visit_id':['a','b','c']}))

    def test_sequence_and_day_scope(self):
        p=trip_people(self.frame(),'2026-12-04')[0]
        self.assertEqual(p['start']['depot'],'A')
        self.assertEqual([r['connect'] for r in p['points']],[False,True,True])
        self.assertEqual(trip_people(self.frame(),'2026-12-03'),[])

    def test_missing_gps_breaks_route_and_keeps_first_depot(self):
        df=self.frame();df.loc[1,'coordinate_status']='Missing GPS'
        p=trip_people(df,'2026-12-04')[0]
        self.assertEqual(p['missing_points'],1)
        self.assertFalse(p['points'][2]['connect'])
        df.loc[0,'coordinate_status']='Missing GPS'
        self.assertFalse(trip_people(df,'2026-12-04')[0]['start']['mappable'])

    def test_shared_pin_and_conflicting_timestamp(self):
        df=self.frame();df.loc[1,['location_time_local','latitude','longitude']]=df.loc[0,['location_time_local','latitude','longitude']].values
        p=trip_people(df,'2026-12-04')[0]
        self.assertEqual(len(p['points']),2)
        df.loc[1,'latitude']=13
        p=trip_people(df,'2026-12-04')[0]
        self.assertEqual(p['missing_points'],2)
        self.assertFalse(p['points'][2]['connect'])
