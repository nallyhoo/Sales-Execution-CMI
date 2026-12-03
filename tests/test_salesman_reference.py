import tempfile
import unittest
from pathlib import Path
import pandas as pd
from salesman_reference import enrich_master

class MasterReferenceTests(unittest.TestCase):
    def test_explicit_id_link_preserves_geography_and_unmatched_names(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'employees.csv'
            path.write_text('sender_id,employee_id,salesman,master_region,responsible_district\n123,9001,Official Name,2,Assigned district\n', encoding='utf-8')
            raw = pd.DataFrame({'sender_id':['123.0','456'], 'salesman':['Old name','Official Name'],
                                'region':['1','1'], 'district':['Actual district','Other'],
                                'latitude':[12,13], 'longitude':[104,105]})
            result = enrich_master(raw, path)
            self.assertEqual(result.master_employee_id.tolist(), ['9001',''])
            self.assertEqual(result.master_match_status.tolist(), ['Linked','Not linked'])
            self.assertEqual(result.responsible_district.tolist(), ['Assigned district',''])
            pd.testing.assert_frame_equal(result[raw.columns], raw)

    def test_duplicate_sender_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'employees.csv'
            path.write_text('sender_id,employee_id\n123,9001\n123,9002\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Duplicate Telegram'):
                enrich_master(pd.DataFrame({'sender_id':['123']}), path)
