import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock,patch
from trip_batch import calculate_trip,monthly_summary,TripBatch

def person(missing=0):
    return {'person_key':'1','salesman':'Test','region':'1','visits':3,'missing_points':missing,'points':[
        {'id':'a','latitude':12,'longitude':104,'mappable':True,'connect':False},
        {'id':'b','previous_id':'a','latitude':12.1,'longitude':104.1,'mappable':True,'connect':True},
        {'id':'c','previous_id':'b','latitude':12.2,'longitude':104.2,'mappable':True,'connect':True}]}

class BatchTests(unittest.TestCase):
    def test_fuel_mode_skips_radial_requests_and_failed_segments_unknown(self):
        route=Mock(return_value={'distance_km':5})
        row=calculate_trip(person(),route)
        self.assertEqual(route.call_count,2);self.assertEqual(row['total_km'],10)
        self.assertIsNone(row['farthest_km'])
        route=Mock(side_effect=[{'distance_km':5},RuntimeError('offline')])
        row=calculate_trip(person(),route)
        self.assertIsNone(row['total_km']);self.assertEqual(row['known_segment_km'],5)

    def test_monthly_cost_and_partial_days(self):
        row=calculate_trip(person(),Mock(return_value={'distance_km':5}))
        rows=[dict(row,day='2026-12-01'),dict(row,day='2026-12-02')]
        summary=monthly_summary(rows,.2)[0]
        self.assertEqual(summary['total_km'],20);self.assertEqual(summary['fuel_cost_usd'],4)
        rows[1].update(complete=False,total_km=None)
        self.assertIsNone(monthly_summary(rows,.2)[0]['fuel_cost_usd'])
        self.assertEqual(monthly_summary(rows,.2)[0]['complete_day_km'],10)

    def test_cancellation_and_persistence_resume(self):
        with self.assertRaises(InterruptedError):calculate_trip(person(),Mock(),lambda:True)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'job.json';job=TripBatch(path)
            row=calculate_trip(person(),Mock(return_value={'distance_km':5}))
            job.job={'state':'running','rows':[dict(row,day='2026-12-01')],'plans':[dict(person(),day='2026-12-01'),dict(person(),day='2026-12-02')],'farthest':False,'routes_processed':0}
            job.save();resumed=TripBatch(path)
            self.assertEqual(resumed.status()['state'],'interrupted')
            self.assertIsNone(resumed.status(.2)['monthly'][0]['total_km'])
            with patch('road_routing.road_distances',return_value=[5,5]):
                resumed.resume();resumed.thread.join(5)
            self.assertEqual(resumed.status()['state'],'complete')
            self.assertEqual(resumed.status()['done'],2)
            self.assertEqual(resumed.status(.2)['monthly'][0]['fuel_cost_usd'],4)

    def test_itinerary_batches_preserve_breaks_and_failures(self):
        route=Mock();many=Mock(return_value=[4,6])
        self.assertEqual(calculate_trip(person(),route,route_many=many)['total_km'],10)
        self.assertEqual(many.call_count,1);route.assert_not_called()
        p=person(1);p['points'][1].update(mappable=False,connect=False)
        p['points'][2]['connect']=False
        many.reset_mock()
        self.assertIsNone(calculate_trip(p,route,route_many=many)['total_km'])
        many.assert_not_called()
        many=Mock(return_value=[4,None])
        row=calculate_trip(person(),route,route_many=many)
        self.assertIsNone(row['total_km']);self.assertEqual(row['known_segment_km'],4)
        route.assert_not_called()

    def test_long_itinerary_chunks_share_boundary(self):
        p=person();p['points']=[dict(id=str(i),previous_id=str(i-1),latitude=12+i/1000,longitude=104,mappable=True,connect=i>0) for i in range(85)]
        many=Mock(side_effect=lambda points:[1]*(len(points)-1))
        row=calculate_trip(p,Mock(),route_many=many)
        self.assertEqual(row['total_km'],84)
        self.assertEqual([len(c.args[0]) for c in many.call_args_list],[41,41,5])
