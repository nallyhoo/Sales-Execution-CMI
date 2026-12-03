import unittest
import pandas as pd
from dashboard_data import normalize, ongoing_visit_alerts, location_gap_alerts

class OngoingTests(unittest.TestCase):
    def frame(self, times):
        return normalize(pd.DataFrame({'Date':['2026-10-27']*len(times), 'Location Time':times,
            'Visit Time':times, 'Salesman':['A']*len(times), 'Region':[1]*len(times),
            'Latitude':[12.5]*len(times), 'Longitude':[104.5]*len(times)}))

    def test_overdue_and_threshold(self):
        df=self.frame(['09:00:00'])
        self.assertTrue(ongoing_visit_alerts(df,'2026-10-27 10:00').empty)
        a=ongoing_visit_alerts(df,'2026-10-27 10:01')
        self.assertEqual(len(a),1)
        self.assertEqual(a.iloc[0].overdue_minutes,1)

    def test_next_drop_resets_and_history_remains(self):
        df=self.frame(['09:00:00','10:15:00'])
        self.assertTrue(ongoing_visit_alerts(df,'2026-10-27 10:30').empty)
        self.assertEqual(len(location_gap_alerts(df)),1)

    def test_work_hours_and_previous_day(self):
        df=self.frame(['09:00:00'])
        self.assertTrue(ongoing_visit_alerts(df,'2026-10-27 17:00').empty)
        self.assertTrue(ongoing_visit_alerts(df,'2026-10-28 10:30').empty)

    def test_future_and_missing_drops_excluded(self):
        df=self.frame(['12:00:00',None])
        self.assertTrue(ongoing_visit_alerts(df,'2026-10-27 10:30').empty)
