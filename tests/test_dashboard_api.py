import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard_api import app

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)

    def test_real_data_filters_and_pagination(self):
        meta=self.client.get('/api/meta').json()
        response=self.client.get('/api/dashboard',params={'start':'2026-10-01','end':meta['today'],'region':'1','view':'visits'})
        self.assertEqual(response.status_code,200,response.text[:500])
        data=response.json()
        self.assertLessEqual(len(data['rows']),100)
        self.assertTrue(all(r['region']=='1' for r in data['rows']))
        self.assertNotIn('points',data)
        self.assertGreater(data['total'],0)

    def test_alerts_and_invalid_dates(self):
        r=self.client.get('/api/dashboard',params={'view':'alerts'})
        self.assertEqual(r.status_code,200,r.text[:500])
        self.assertIn('ongoing',r.json())
        self.assertEqual(self.client.get('/api/dashboard?start=2026-11-20&end=2026-11-01').status_code,422)

    def test_mutations_require_header_and_no_real_sync(self):
        self.assertEqual(self.client.post('/api/sync',json={'month':False}).status_code,403)
        with patch('dashboard_api.runner.start',return_value=False):
            self.assertEqual(self.client.post('/api/sync',json={'month':False},headers={'X-Field-Sales':'local'}).status_code,409)
        self.assertEqual(self.client.post('/api/auto-sync',json={'enabled':False,'minutes':2},headers={'X-Field-Sales':'local'}).status_code,422)

    def test_source_not_arbitrary_path(self):
        self.assertEqual(self.client.get('/api/meta?source=../.env').status_code,404)

    def test_orders_export_returns_excel(self):
        r=self.client.get('/api/orders/export',params={'start':'2026-11-01','end':'2026-11-30'})
        self.assertEqual(r.status_code,200,r.text[:300])
        self.assertEqual(r.headers['content-type'],'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertIn('.xlsx',r.headers['content-disposition'])
        self.assertEqual(self.client.get('/api/orders/export?start=2026-11-20&end=2026-11-01').status_code,422)
