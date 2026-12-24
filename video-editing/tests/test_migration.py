"""四表数据库迁移、多根目录、重定位与缓存失效回归测试。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut.catalog import (SCHEMA_VERSION, asset_id, get_analysis_rows,
                             get_media, get_progress, ingest, open_catalog,
                             relocate_root, schema_info)
from ridecut.config import config_hash, load_config
from ridecut.select import run_selects
from tests.test_m1b import make_clip


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.raw = self.base / 'raw'
        self.work = self.base / 'work'
        self.raw.mkdir()

    def _make_legacy(self, work: Path, root: Path):
        work.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(work / 'catalog.sqlite')) as db:
            db.executescript("""
                CREATE TABLE project(root TEXT NOT NULL);
                CREATE TABLE media(path TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER,
                    duration_us INTEGER, time_base TEXT, model TEXT, error TEXT,
                    present INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE windows(path TEXT, start_us INTEGER, end_us INTEGER,
                    PRIMARY KEY(path,start_us));
                CREATE TABLE window_analysis(
                    relpath TEXT NOT NULL, start_us INTEGER NOT NULL, end_us INTEGER NOT NULL,
                    analysis_version TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','selected','review','rejected','failed')),
                    flags_json TEXT NOT NULL, score REAL, group_id TEXT, reason TEXT NOT NULL,
                    features_json TEXT NOT NULL,
                    PRIMARY KEY(relpath,start_us,end_us,analysis_version));
                CREATE TABLE analysis_progress(
                    relpath TEXT NOT NULL, stage TEXT NOT NULL, config_hash TEXT NOT NULL,
                    completed_until_us INTEGER NOT NULL DEFAULT 0, error TEXT, fingerprint TEXT,
                    PRIMARY KEY(relpath,stage,config_hash));
            """)
            with db:
                db.execute('INSERT INTO project VALUES (?)', (str(root),))
                db.execute('INSERT INTO media VALUES (?,?,?,?,?,?,?,1)',
                           ('骑行01.MP4', 1024, 12345, 6_000_000, '1/30', 'GoPro', None))
                db.execute('INSERT INTO windows VALUES (?,?,?)',
                           ('骑行01.MP4', 0, 3_000_000))
                db.execute('INSERT INTO windows VALUES (?,?,?)',
                           ('骑行01.MP4', 3_000_000, 6_000_000))
                db.execute('''INSERT INTO window_analysis VALUES
                    ('骑行01.MP4',0,3000000,'a1','selected','[]',0.8,NULL,'画面可用','{"sharpness":3.0}')''')
                db.execute('''INSERT INTO window_analysis VALUES
                    ('骑行01.MP4',3000000,6000000,'a1','review','["blurry"]',0.2,NULL,'清晰度偏低','{"sharpness":0.2}')''')
                db.execute('''INSERT INTO analysis_progress VALUES
                    ('骑行01.MP4','analyze','hash123',6000000,NULL,'fp123')''')

    def test_migrate_legacy_catalog_with_backup(self):
        self._make_legacy(self.work, self.raw)
        with closing(open_catalog(self.work)) as db:
            info = schema_info(db)
            self.assertEqual(info['version'], SCHEMA_VERSION)
            self.assertFalse(info['legacy'])
            self.assertEqual(len(db.execute('SELECT * FROM roots').fetchall()), 1)
            self.assertEqual(len(db.execute('SELECT * FROM assets').fetchall()), 1)
            rows = get_analysis_rows(db, 'a1')
            self.assertEqual(len(rows), 2)
            self.assertEqual([r['status'] for r in rows], ['selected', 'review'])
            self.assertTrue(all(r['window_id'] and r['asset_id'] for r in rows))
            aid = rows[0]['asset_id']
            self.assertEqual(get_progress(db, aid, 'hash123')['fingerprint'], 'fp123')
        backups = list((self.work / 'runs' / 'migrations').glob('backup-*.sqlite'))
        self.assertEqual(len(backups), 1)

    def test_migration_failure_restores_backup(self):
        self._make_legacy(self.work, self.raw)
        with patch('ridecut.catalog.window_id', side_effect=RuntimeError('boom')):
            with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
                with self.assertRaises(RuntimeError):
                    from ridecut.catalog import migrate_legacy
                    migrate_legacy(db, self.work)
        # 备份已恢复，旧库内容完整可读
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM window_analysis').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT root FROM project').fetchone()[0], str(self.raw))
        self.assertEqual(len(list((self.work / 'runs' / 'migrations').glob('backup-*.sqlite'))), 1)

    def test_multi_root_same_name_and_relocation(self):
        raw_a = self.raw / '硬盘A'
        raw_b = self.raw / '硬盘B'
        make_clip(raw_a / '骑行01.MP4', duration=3)
        make_clip(raw_b / '骑行01.MP4', duration=3)
        ingest([raw_a, raw_b], self.work)
        result = run_selects(self.work)
        self.assertEqual(result['report']['assets'], 2)
        with closing(open_catalog(self.work)) as db:
            media = get_media(db)
            self.assertEqual(len(media), 2)
            self.assertNotEqual(media[0]['asset_id'], media[1]['asset_id'])
            self.assertEqual(len(get_analysis_rows(db, 'a1')), 2)
            rid = db.execute('SELECT root_id FROM roots WHERE path=?', (str(raw_a),)).fetchone()[0]
            aid = db.execute('SELECT asset_id FROM assets WHERE root_id=?', (rid,)).fetchone()[0]
        moved = raw_a.rename(self.base / '硬盘A_换盘')
        with closing(open_catalog(self.work)) as db:
            relocate_root(db, rid, moved)
        self.assertEqual(ingest(moved, self.work, True)['reused'], 1)
        with closing(open_catalog(self.work)) as db:
            aids = {m['asset_id'] for m in get_media(db)}
            self.assertIn(aid, aids)
        again = run_selects(self.work)
        self.assertEqual(again['report']['cached_assets'], 2)

    def test_material_change_invalidates_cache_and_report_timings(self):
        src = self.raw / 'A.MP4'
        make_clip(src, duration=6)
        ingest(self.raw, self.work)
        first = run_selects(self.work)
        self.assertIsNotNone(first['report']['analysis_elapsed_s'])
        self.assertIsNotNone(first['report']['selection_elapsed_s'])
        self.assertIsNotNone(first['report']['render_elapsed_s'])
        self.assertIsNotNone(first['report']['total_elapsed_s'])
        self.assertIn('ingest_elapsed_s', first['report'])
        # 替换素材文件内容，缓存必须失效并重分析
        make_clip(src, duration=9, source='smptebars')
        ingest(self.raw, self.work)
        with closing(open_catalog(self.work)) as db:
            cfg = config_hash(load_config(self.work))
            aid = get_media(db)[0]['asset_id']
            self.assertIsNone(get_progress(db, aid, cfg))
        second = run_selects(self.work)
        self.assertEqual(second['report']['windows'], 3)
        self.assertEqual(json.loads((self.work / 'analysis_report.json').read_text(encoding='utf8'))['windows'], 3)


if __name__ == '__main__':
    unittest.main()
