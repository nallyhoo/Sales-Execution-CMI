import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from road_routing import validate_route, road_route, road_distances, routing_config

class RoadRoutingTests(unittest.TestCase):
    def payload(self):
        return {'code':'Ok','routes':[{'distance':1234.5,'geometry':{'coordinates':[[104,12],[104.1,12.1]]}}], 'waypoints':[{'distance':5},{'distance':10}]}
    def test_metres_to_km_and_lon_lat_order(self):
        r=validate_route(self.payload())
        self.assertEqual(r['distance_km'],1.2345)
        self.assertEqual(r['geometry'][0],[12,104])
    def test_no_route_invalid_geometry_and_distant_snap(self):
        with self.assertRaises(ValueError): validate_route({'code':'NoRoute'})
        payload=self.payload();payload['routes'][0]['geometry']['coordinates'][0]=[999,12]
        with self.assertRaises(ValueError): validate_route(payload)
        payload=self.payload();payload['waypoints'][0]['distance']=501
        with self.assertRaises(ValueError): validate_route(payload)
    def test_external_disabled_without_explicit_config(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'routing.json';path.write_text('{"base_url":"https://example.com"}')
            with patch('road_routing.CONFIG',path):self.assertFalse(routing_config()['enabled'])
    def test_cache_and_coordinate_only_request(self):
        with tempfile.TemporaryDirectory() as d:
            response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(self.payload()).encode()
            with patch('road_routing.CACHE',Path(d)/'cache.db'),patch('road_routing.routing_config',return_value={'enabled':True,'base_url':'https://example.com'}),patch('road_routing.urlopen',return_value=response) as fetch,patch('road_routing.time.sleep'):
                first=road_route(12,104,12.1,104.1);second=road_route(12,104,12.1,104.1)
                self.assertFalse(first['cached']);self.assertTrue(second['cached']);self.assertEqual(fetch.call_count,1)
                self.assertIn('/104.000000,12.000000;104.100000,12.100000?',fetch.call_args.args[0].full_url)
                self.assertNotIn('employee',fetch.call_args.args[0].full_url)

    def test_itinerary_cache_and_failed_requests(self):
        with tempfile.TemporaryDirectory() as d:
            response=MagicMock()
            payload={'code':'Ok','routes':[{'legs':[{'distance':2000},{'distance':3000}]}],'waypoints':[{'distance':5}]*3}
            response.__enter__.return_value.read.return_value=json.dumps(payload).encode()
            with patch('road_routing.CACHE',Path(d)/'cache.db'),patch('road_routing.routing_config',return_value={'enabled':True,'base_url':'https://example.com'}),patch('road_routing.urlopen',return_value=response) as fetch,patch('road_routing.time.sleep'):
                points=[(12,104),(12.1,104.1),(12.2,104.2)]
                self.assertEqual(road_distances(points),[2,3])
                self.assertEqual(road_distances(points),[2,3]);self.assertEqual(fetch.call_count,1)
                self.assertIn('overview=false',fetch.call_args.args[0].full_url)
                fetch.side_effect=TimeoutError()
                self.assertEqual(road_distances(points[::-1]),[None,None])
                fetch.side_effect=None
                self.assertEqual(road_distances(points[::-1]),[2,3])
