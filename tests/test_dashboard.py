import unittest
import pandas as pd
from dashboard_data import ROOT, normalize, map_figure, read_source, filtered


class DashboardTests(unittest.TestCase):
    def test_coordinates_stay_numeric_and_outliers_stay_in_table(self):
        df = normalize(pd.DataFrame({'Date': ['2026-10-21'] * 4, 'Region': [1]*4,
            'Salesman': ['A']*4, 'Latitude': ['12.5', None, '20.7', 'bad'],
            'Longitude': ['104.9', None, '0.000005', '104.1']}))
        self.assertEqual(len(df), 4)
        fig = map_figure(df)
        self.assertEqual(sum(len(t.lat) for t in fig.data), 1)
        self.assertEqual(float(fig.data[0].lat[0]), 12.5)
        self.assertEqual(float(fig.data[0].lon[0]), 104.9)
        self.assertEqual(df.coordinate_status.eq('Outside reporting area').sum(), 1)

    def test_literal_search_and_date_filter(self):
        df = normalize(pd.DataFrame({'Date': ['2026-10-21','2026-10-22'], 'Region': [1,2],
            'Salesman': ['A','B'], 'Depot': ['A [shop]', 'Another shop'],
            'Latitude':[12,13], 'Longitude':[104,105]}))
        result = filtered(df, '2026-10-21', '2026-10-22', search='[shop]')
        self.assertEqual(len(result), 1)

    def test_excel_coordinates_match_source(self):
        path = ROOT / 'output/depot_visits_20261021_100601.xlsx'
        if not path.exists():
            self.skipTest('Local reference workbook is unavailable')
        df, _ = read_source(path)
        self.assertEqual(len(df), 685)
        self.assertEqual(df.has_gps.sum(), 648)
        self.assertEqual(df.coordinate_status.eq('Ready to map').sum(), 648)


if __name__ == '__main__':
    unittest.main()
