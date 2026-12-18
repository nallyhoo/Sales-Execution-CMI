import tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard_api import app
from order_reports import roster_coverage
import pandas as pd

class MasterTests(unittest.TestCase):
    def test_edit_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp,patch('salesman_master_api.ROOT',Path(tmp)):
            ref=Path(tmp)/'reference'
            ref.mkdir()
            from salesman_master_api import FILES
            for filename in FILES:
                (ref/filename).write_text((Path('reference')/filename).read_text(encoding='utf-8-sig').splitlines()[0]+'\n',encoding='utf-8')
            client=TestClient(app)
            url='/api/salesman-master'
            def save(**updates):
                data=client.get(url).json()
                body=dict(version=data['version'],employee_id='123',salesman='Test',master_region='1',sender_ids=['456','457'],start_date='2026-01-10')
                return client.post(url,json={**body,**updates},headers={'X-Field-Sales':'local'})
            self.assertEqual(save(create=True).status_code,200)
            self.assertEqual(save(create=True,employee_id='321').status_code,409)
            self.assertEqual(save(version='stale').status_code,409)
            self.assertEqual(save(master_region='3',salesman='Edited').status_code,200)
            result=save(resigned_on='2026-01-12',master_region='3',salesman='Edited').json()
            self.assertEqual(result['rows'][0]['status'],'Resigned')
            self.assertEqual(result['rows'][0]['sender_ids'],['456','457'])
            from salesman_master_api import load
            _,tables=load()
            visits=pd.DataFrame(dict(visit_date=pd.to_datetime(['2026-01-10']),sender_id=['457'],salesman=['Edited'],region=['3']))
            coverage=roster_coverage(visits,[],'2026-01-09','2026-01-13',tables[0][1],tables[1][1],[])
            self.assertEqual([(r['day'],r['visits']) for r in coverage['rows']],[('2026-01-10',1),('2026-01-11',0)])
            self.assertEqual(save(sender_ids=[]).json()['rows'][0]['sender_ids'],[])
