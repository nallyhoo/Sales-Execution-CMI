import tempfile
import unittest
from pathlib import Path
import pandas as pd
from dashboard_data import normalize
from team_tracking import team_status, save_action, actions

class TeamTests(unittest.TestCase):
    def fixture(self):
        df=normalize(pd.DataFrame({'visit_date':['2026-11-19']*2,'visit_time_local':['2026-11-19 09:00','2026-11-19 09:50'], 'location_time_local':['2026-11-19 09:00',None], 'salesman':['A','A'],'sender_id':['1','1'],'region':['1','1'],'latitude':[12,None],'longitude':[104,None],'depot':['Depot A','Photo only']}))
        roster=[{'employee_id':str(i),'salesman':str(i),'status':'Employee'} for i in range(1,4)]
        links=[{'employee_id':'1','sender_id':'1'},{'employee_id':'2','sender_id':'2'}]
        sync=pd.DataFrame({'window_end_utc':['2026-11-19T03:05:00Z']*6})
        return df,sync,roster,links
    def status(self,now='2026-11-19 10:06',log=None):
        return team_status(*self.fixture(), log or [], pd.Timestamp(now),15)
    def test_roster_and_missing_activity_and_overdue(self):
        data=self.status();rows={r['employee_id']:r for r in data['rows']}
        self.assertEqual(rows['1']['state'],'Follow-up due')
        self.assertEqual(rows['1']['elapsed_minutes'],66)
        self.assertTrue(rows['1']['confirmed'])
        self.assertEqual(rows['2']['state'],'No check-in recorded')
        self.assertEqual(rows['3']['state'],'Unlinked account')
        self.assertFalse(rows['3']['queue'])
    def test_boundary_and_working_hours(self):
        self.assertEqual(self.status('2026-11-19 10:00')['rows'][1]['state'],'Recently checked in')
        self.assertFalse(any(r['queue'] for r in self.status('2026-11-19 17:00')['rows']))
    def test_stale_and_incomplete_coverage(self):
        self.assertFalse(self.status('2026-11-19 11:00')['fresh'])
        df,sync,roster,links=self.fixture()
        data=team_status(df,sync.iloc[:5],roster,links,[],pd.Timestamp('2026-11-19 10:06'))
        self.assertFalse(data['fresh'])
        self.assertFalse(any(r['confirmed'] for r in data['rows']))
    def test_exception_expiry_and_persistent_call_history(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'actions.db'
            save_action('1','Called','Will check in soon',pd.Timestamp('2026-11-19 10:01'),path=path)
            self.assertEqual(next(r for r in self.status(log=actions(path))['rows'] if r['employee_id']=='1')['state'],'Follow-up due')
            save_action('1','Pause alerts','Lunch break',pd.Timestamp('2026-11-19 10:02'),'2026-11-19T10:30:00',path)
            self.assertEqual(next(r for r in self.status(log=actions(path))['rows'] if r['employee_id']=='1')['state'],'Approved exception')
            self.assertEqual(next(r for r in self.status('2026-11-19 10:31',actions(path))['rows'] if r['employee_id']=='1')['state'],'Follow-up due')
            self.assertEqual(len(actions(path)),2)

class JourneyTests(unittest.TestCase):
    def test_duplicate_gps_missing_and_outside_area(self):
        from team_tracking import visit_journey
        raw=pd.DataFrame({'visit_date':['2026-11-19']*6,'visit_time_local':['2026-11-19 08:00','2026-11-19 08:01','2026-11-19 08:30','2026-11-19 09:00','2026-11-19 10:01','2026-11-19 10:15'], 'location_time_local':['2026-11-19 08:00','2026-11-19 08:00',None,'2026-11-19 09:00','2026-11-19 10:01','2026-11-19 10:15'],'salesman':['A']*6,'sender_id':['1']*6,'region':['1']*6,'latitude':[12,12,None,13,50,12],'longitude':[104,104,None,105,10,104]})
        points=visit_journey(normalize(raw),pd.Timestamp('2026-11-19 11:00'))
        self.assertEqual(len(points),4)
        self.assertEqual(points[0]['check_ins'],2)
        self.assertEqual(points[1]['gap_minutes'],60)
        self.assertFalse(points[1]['long_gap'])
        self.assertTrue(points[2]['long_gap'])
        self.assertFalse(points[2]['mappable'])
        self.assertFalse(points[3]['connect'])
    def test_no_cross_sender_or_day_links_and_conflicting_coordinates(self):
        from team_tracking import visit_journey
        raw=pd.DataFrame({'visit_date':['2026-11-19']*5,'visit_time_local':['2026-11-19 09:00']*5,'location_time_local':['2026-11-18 16:00','2026-11-19 08:00','2026-11-19 08:00','2026-11-19 09:00','2026-11-19 12:00'],'salesman':['A']*5,'sender_id':['1','1','1','2','1'],'region':['1']*5,'latitude':[12,12,13,12,12],'longitude':[104]*5})
        points=visit_journey(normalize(raw),pd.Timestamp('2026-11-19 11:00'))
        self.assertEqual(len(points),2)
        self.assertFalse(points[0]['mappable'])
        self.assertIn('Conflicting',points[0]['status'])
        self.assertIsNone(points[1]['previous_id'])
