import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from telethon.tl.types import GeoPoint, MessageMediaGeo, MessageMediaPhoto, PhotoEmpty

from sales_pipeline import build_visits, metadata, persist_group, sync_state, visits

UTC = timezone.utc


def photo(mid, stamp, sender=7, album=None, caption='Depot A\n012345678'):
    return SimpleNamespace(id=mid, date=stamp, sender_id=sender, grouped_id=album,
                           text=caption, media=MessageMediaPhoto(PhotoEmpty(mid)))


def pin(mid, stamp, sender=7):
    return SimpleNamespace(id=mid, date=stamp, sender_id=sender, grouped_id=None,
                           text='', media=MessageMediaGeo(GeoPoint(long=104.9, lat=11.5, access_hash=0)))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 10, 22, 17, tzinfo=UTC)  # Midnight in Cambodia
        self.end = self.start + timedelta(days=1)
        self.engine = create_engine('sqlite:///:memory:')
        metadata.create_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def build(self, messages, group=-1001):
        return build_visits(messages, group, 'Sales Execution-Region 1',
                            self.start, self.end, {7: 'Salesperson'})

    def test_album_is_one_visit_and_ids_are_group_scoped(self):
        messages = [photo(1, self.start, album=99), photo(2, self.start, album=99)]
        rows = self.build(messages)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['photo_count'], 2)
        self.assertNotEqual(rows[0]['visit_id'], self.build(messages, -1002)[0]['visit_id'])

    def test_matching_crosses_midnight_but_never_sender(self):
        rows = self.build([photo(1, self.start), pin(2, self.start, sender=8),
                           pin(3, self.start - timedelta(minutes=2))])
        self.assertEqual(rows[0]['location_message_id'], 3)
        self.assertEqual(rows[0]['gps_match_seconds'], 120)
        self.assertEqual(str(rows[0]['visit_date']), '2026-10-23')

    def test_window_and_exclusive_end(self):
        rows = self.build([photo(1, self.start), pin(2, self.start + timedelta(seconds=601)),
                           photo(3, self.end), photo(4, self.start - timedelta(seconds=1))])
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['latitude'])

    def test_shared_pin_is_flagged(self):
        rows = self.build([photo(1, self.start), photo(2, self.start + timedelta(minutes=1)),
                           pin(3, self.start)])
        self.assertEqual([r['gps_status'] for r in rows], ['shared_pin_review'] * 2)

    def test_rerun_updates_late_pin_without_duplicate(self):
        messages = [photo(1, self.start)]
        persist_group(self.engine, self.build(messages), -1001, 'Region 1', self.start, self.end)
        messages.append(pin(2, self.start + timedelta(minutes=2)))
        persist_group(self.engine, self.build(messages), -1001, 'Region 1', self.start, self.end)
        with self.engine.connect() as conn:
            rows = conn.execute(select(visits)).mappings().all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['latitude'], 11.5)
            self.assertEqual(len(conn.execute(select(sync_state)).all()), 1)

    def test_empty_success_keeps_history_and_advances_state(self):
        persist_group(self.engine, self.build([photo(1, self.start)]), -1001, 'Region 1', self.start, self.end)
        persist_group(self.engine, [], -1001, 'Region 1', self.end, self.end + timedelta(days=1))
        with self.engine.connect() as conn:
            self.assertEqual(len(conn.execute(select(visits)).all()), 1)
            self.assertEqual(conn.execute(select(sync_state.c.visits_in_window)).scalar_one(), 0)

    def test_failed_transaction_does_not_advance_sync_state(self):
        invalid = self.build([photo(1, self.start)])[0]
        invalid['group_id'] = None
        with self.assertRaises(Exception):
            persist_group(self.engine, [invalid], -1001, 'Region 1', self.start, self.end)
        with self.engine.connect() as conn:
            self.assertEqual(len(conn.execute(select(sync_state)).all()), 0)


if __name__ == '__main__':
    unittest.main()
