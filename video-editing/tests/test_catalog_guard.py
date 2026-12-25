"""重定位、变更与检查点隔离回归。"""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut import catalog


class CatalogGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name) / '原片'
        self.work = self.raw.with_name('工作区')
        self.raw.mkdir()
        self.file = self.raw / '骑行.mp4'
        self.file.write_bytes(b'aaaa')
        probe = patch.object(catalog, 'probe', return_value=(6_000_000, '1/30', None))
        probe.start()
        self.addCleanup(probe.stop)

    def test_relocate_rejects_missing_and_same_metadata_wrong_content(self):
        catalog.ingest(self.raw, self.work)
        other = self.raw.with_name('错误目录')
        other.mkdir()
        with closing(catalog.open_catalog(self.work)) as db:
            rid = catalog.list_roots(db)[0]['root_id']
            with self.assertRaisesRegex(ValueError, '缺少原片'):
                catalog.relocate_root(db, rid, other)
            wrong = other / self.file.name
            wrong.write_bytes(b'bbbb')
            stamp = self.file.stat().st_mtime_ns
            os.utime(wrong, ns=(stamp, stamp))
            with self.assertRaisesRegex(ValueError, '指纹不匹配'):
                catalog.relocate_root(db, rid, other)
            self.assertEqual(catalog.get_roots_map(db)[rid], self.raw.resolve())

    def test_reused_drive_letter_cannot_steal_moved_root(self):
        catalog.ingest(self.raw, self.work)
        moved = self.raw.rename(self.raw.with_name('新位置'))
        with closing(catalog.open_catalog(self.work)) as db:
            original = catalog.get_media(db)[0]
            catalog.relocate_root(db, original['root_id'], moved)
        self.raw.mkdir()
        self.file.write_bytes(b'bbbb')
        catalog.ingest(self.raw, self.work, resume=True)
        with closing(catalog.open_catalog(self.work)) as db:
            self.assertEqual(catalog.get_roots_map(db)[original['root_id']], moved.resolve())
            self.assertEqual(len(catalog.get_media(db)), 2)
            self.assertIn(original, catalog.get_media(db))

    def test_same_duration_replacement_and_removed_asset(self):
        removed = self.raw / 'removed.mp4'
        removed.write_bytes(b'cccc')
        catalog.ingest(self.raw, self.work)
        with closing(catalog.open_catalog(self.work)) as db:
            row = catalog.get_analysis_rows(db, 'a1', self.file.name)[0]
            row['status'] = 'selected'
            aid = row['asset_id']
            catalog.save_batch(db, aid, 'A', [row], row['end_us'], catalog.file_fingerprint(self.file))
        removed.unlink()
        stamp = self.file.stat().st_mtime_ns
        self.file.write_bytes(b'bbbb')
        os.utime(self.file, ns=(stamp, stamp))
        self.assertEqual(catalog.ingest(self.raw, self.work, resume=True)['indexed'], 1)
        with closing(catalog.open_catalog(self.work)) as db:
            self.assertIsNone(catalog.get_progress(db, aid, 'A'))
            rows = catalog.get_analysis_rows(db, 'a1')
            self.assertEqual([(r['asset_id'], r['status']) for r in rows], [(aid, 'pending')] * 2)

    def test_window_config_switch_replaces_one_asset_progress(self):
        catalog.ingest(self.raw, self.work)
        with closing(catalog.open_catalog(self.work)) as db:
            row = catalog.get_analysis_rows(db, 'a1')[0]
            aid = row['asset_id']
            for config, size, old in [('A', 3, 'B'), ('B', 2, 'A'), ('A', 3, 'B')]:
                for t in range(0, 6, size):
                    win = dict(row, start_us=t*1_000_000, end_us=(t+size)*1_000_000,
                               window_id=catalog.window_id(aid, t*1_000_000, 'a1'))
                    catalog.save_batch(db, aid, config, [win], win['end_us'], 'fp')
                self.assertEqual(len(catalog.get_analysis_rows(db, 'a1')), 6 // size)
                self.assertIsNone(catalog.get_progress(db, aid, old))

    def test_legacy_ingest_only_catalog(self):
        self.work.mkdir()
        with closing(sqlite3.connect(self.work / catalog.CATALOG_NAME)) as db:
            db.executescript("""
                CREATE TABLE project(root TEXT);
                CREATE TABLE media(path,size,mtime_ns,duration_us,time_base,model,error,present);
                CREATE TABLE windows(path,start_us,end_us);
                INSERT INTO media VALUES ('a.mp4',4,1,1000,'1/30',NULL,NULL,1);
                INSERT INTO windows VALUES ('a.mp4',0,1000);
            """)
            with db:
                db.execute('INSERT INTO project VALUES (?)', (str(self.raw),))
        with closing(catalog.open_catalog(self.work)) as db:
            self.assertEqual(catalog.get_analysis_rows(db, 'a1')[0]['status'], 'pending')
