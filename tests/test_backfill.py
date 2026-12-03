import unittest
from datetime import date
from unittest.mock import patch
from dashboard_api import SyncRequest, start_sync

class BackfillTests(unittest.TestCase):
    def test_rolling_three_months(self):
        with patch('dashboard_api.today',return_value=date(2026,11,18)),patch('dashboard_api.runner.start',return_value=True) as start,patch('dashboard_api.sync_status',return_value={'state':'running'}),patch('dashboard_api.live_until',123):
            result=start_sync(SyncRequest(scope='three_months'))
            start.assert_called_once_with('2026-08-18')
            self.assertEqual(result['range_end'],'2026-11-18')
            import dashboard_api
            self.assertEqual(dashboard_api.live_until,0)

    def test_month_end_clamps(self):
        with patch('dashboard_api.today',return_value=date(2026,5,31)),patch('dashboard_api.runner.start',return_value=True) as start,patch('dashboard_api.sync_status',return_value={}):
            start_sync(SyncRequest(scope='three_months'))
            start.assert_called_once_with('2026-02-28')

class CustomRangeTests(unittest.TestCase):
    def test_inclusive_end_and_single_day(self):
        for start_date,end_date,exclusive in [('2026-08-01','2026-08-31','2026-09-01'),('2026-10-10','2026-10-10','2026-10-11')]:
            with patch('dashboard_api.today',return_value=date(2026,11,18)),patch('dashboard_api.runner.start',return_value=True) as start,patch('dashboard_api.sync_status',return_value={}):
                start_sync(SyncRequest(scope='custom',start_date=start_date,end_date=end_date))
                start.assert_called_once_with(start_date,end_date=exclusive)

    def test_today_ends_at_now(self):
        with patch('dashboard_api.today',return_value=date(2026,11,18)),patch('dashboard_api.runner.start',return_value=True) as start,patch('dashboard_api.sync_status',return_value={}):
            start_sync(SyncRequest(scope='custom',start_date='2026-11-18',end_date='2026-11-18'))
            start.assert_called_once_with('2026-11-18')

    def test_invalid_ranges_do_not_launch(self):
        from fastapi import HTTPException
        for a,b in [(None,None),('2026-11-10','2026-11-01'),('2026-11-18','2026-11-19')]:
            with patch('dashboard_api.today',return_value=date(2026,11,18)),patch('dashboard_api.runner.start') as start:
                with self.assertRaises(HTTPException):
                    start_sync(SyncRequest(scope='custom',start_date=a,end_date=b))
                start.assert_not_called()
