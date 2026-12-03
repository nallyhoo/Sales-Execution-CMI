import unittest
import pandas as pd
from dashboard_data import normalize, location_gap_alerts

class GapTests(unittest.TestCase):
    def frame(self, times, people=None, dates=None):
        n = len(times)
        return normalize(pd.DataFrame({'Date': dates or ['2026-10-21']*n,
            'Location Time': times, 'Visit Time': ['08:00:00']*n,
            'Salesman': people or ['A']*n, 'Region': [1]*n,
            'Latitude': [12.5]*n, 'Longitude': [104.5]*n,
            'Depot': [f'Depot {i}' for i in range(n)]}))

    def test_strict_threshold_and_location_not_photo_time(self):
        df = self.frame(['08:00:00', '09:00:00', '10:00:01'])
        a = location_gap_alerts(df)
        self.assertEqual(len(a), 1)
        self.assertAlmostEqual(a.iloc[0].gap_minutes, 60+1/60)
        self.assertEqual(a.iloc[0].from_depot, 'Depot 1')

    def test_no_overnight_or_cross_person_gaps(self):
        df = self.frame(['08:00:00','12:00:00','13:00:00'],
            people=['A','B','A'], dates=['2026-10-21','2026-10-21','2026-10-22'])
        self.assertTrue(location_gap_alerts(df).empty)

    def test_duplicate_drop_and_filter_membership(self):
        df = self.frame(['08:00:00','10:00:00','10:00:00'])
        a = location_gap_alerts(df, visible_ids=[df.iloc[2].visit_id])
        self.assertEqual(len(a), 1)
        self.assertEqual(a.iloc[0].gap_minutes, 120)

    def test_filter_does_not_create_gap(self):
        df = self.frame(['08:00:00','08:45:00','09:30:00'])
        self.assertTrue(location_gap_alerts(df, visible_ids=[df.iloc[2].visit_id]).empty)

    def test_missing_time_not_replaced_by_photo_time(self):
        df = self.frame(['', None])
        self.assertTrue(df.location_time_local.isna().all())
        self.assertTrue(location_gap_alerts(df).empty)

if __name__ == '__main__':
    unittest.main()
