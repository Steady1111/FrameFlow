"""M2 三段式自动粗剪、辅助建议校验与草稿保护回归测试。"""
from __future__ import annotations

import json
import shutil
import socket
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut.catalog import get_analysis_rows, get_media, ingest, open_catalog
from ridecut.draft import validate_draft
from ridecut.draft_store import load_draft
from ridecut.pipeline import run_rough, run_selects
from ridecut.planner import load_template, plan_rough
from ridecut.recommenders import AssistedRecommender, recommend
from tests.test_m1b import make_clip

HAS_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


@unittest.skipUnless(HAS_FFMPEG, '需要 FFmpeg')
class M2Tests(unittest.TestCase):
    def setUp(self):
        from ridecut.common import close_logging
        close_logging()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(lambda: (close_logging(), tmp.cleanup()))
        self.base = Path(tmp.name)
        self.raw = self.base / 'raw'
        self.work = self.base / 'work'
        self.raw.mkdir()
        make_clip(self.raw / 'A.MP4', source='testsrc2', duration=6)
        make_clip(self.raw / 'B.MP4', source='smptebars', duration=6)
        make_clip(self.raw / 'C.MP4', source='testsrc', duration=6)
        ingest(self.raw, self.work)
        run_selects(self.work)

    def _context(self):
        with closing(open_catalog(self.work)) as db:
            rows = get_analysis_rows(db, 'a1')
            assets = {m['asset_id']: m for m in get_media(db)}
        return rows, assets

    def test_three_section_plan_reproducible_and_no_fill(self):
        rows, assets = self._context()
        template = load_template()
        self.assertEqual([s['name'] for s in template['sections']], ['开场', '主段', '收尾'])
        sugg = recommend(rows, {})
        first = plan_rough(sugg, assets, template, {}, target_seconds=100, project_id='work')
        second = plan_rough(sugg, assets, template, {}, target_seconds=100, project_id='work')
        validate_draft(first)
        self.assertEqual(first, second)
        self.assertTrue(first['clips'])
        self.assertLessEqual(sum(c['out_us'] - c['in_us'] for c in first['clips']), 18_000_000)
        # 不重复填充同一原片范围
        seen = set()
        for c in first['clips']:
            key = (c['asset_id'], c['in_us'], c['out_us'])
            self.assertNotIn(key, seen)
            seen.add(key)
        self.assertEqual({c['section'] for c in first['clips']}, {'开场', '主段', '收尾'})

    def test_offline_rough_and_report(self):
        with patch('socket.socket', side_effect=AssertionError('禁止网络调用')):
            result = run_rough(self.work, target_seconds=12)
        draft = load_draft(self.work)
        self.assertEqual(draft['revision'], 1)
        self.assertEqual(draft['schema'], 2)
        self.assertTrue((self.work / 'previews' / 'rough.mp4').is_file())
        self.assertTrue((self.work / 'previews' / 'rough_map.json').is_file())
        self.assertTrue((self.work / 'rough_report.json').is_file())
        self.assertGreater(result['report']['duration_s'], 0)
        self.assertEqual(result['report']['sections'], draft['sections'])
        again = run_rough(self.work, target_seconds=12)
        self.assertEqual(again['report']['preview'], result['report']['preview'])
        self.assertTrue((self.work / 'previews' / 'rough.mp4').is_file())

    def test_preview_cache_recovery_and_source_identity(self):
        from ridecut.select import _map_position
        segments = [{'asset_id': aid, 'relpath': 'same.mp4', 'src_in_us': 0,
                     'src_out_us': 1000000, 'first_frame': i * 30}
                    for i, aid in enumerate(('a', 'b'))]
        row = dict(asset_id='b', relpath='same.mp4', start_us=0, end_us=1000000)
        self.assertEqual(_map_position(row, segments, 30), ('30', '60'))
        result = run_rough(self.work, target_seconds=12)
        cache = Path(result['report']['preview'])
        cache.write_bytes(b'broken')
        original = self.work / 'previews' / 'rough.mp4'
        saved = original.read_bytes()
        run_rough(self.work, target_seconds=12)
        self.assertGreater(cache.stat().st_size, 100)
        for src in self.raw.glob('*.MP4'):
            import os
            os.utime(src, ns=(src.stat().st_atime_ns, src.stat().st_mtime_ns + 2000000000))
        ingest(self.raw, self.work)
        run_selects(self.work)
        new = run_rough(self.work, target_seconds=12)
        self.assertNotEqual(new['report']['preview'], str(cache))
        self.assertEqual(original.read_bytes(), saved)

    def test_zero_candidates_keeps_existing_draft(self):
        run_rough(self.work, target_seconds=12)
        before = load_draft(self.work)
        with patch('ridecut.pipeline.recommend', return_value=[]):
            with self.assertRaises(Exception):
                run_rough(self.work, target_seconds=12)
        self.assertEqual(load_draft(self.work), before)

    def test_assisted_rejects_invalid_and_falls_back(self):
        rows, assets = self._context()
        aid = next(iter(assets))
        engine = AssistedRecommender([
            {'schema': 2, 'project_id': 'wrong', 'asset_id': aid, 'in_us': 0, 'out_us': 1_000_000},
            {'schema': 2, 'project_id': self.work.name, 'asset_id': aid,
             'source': 'D:/private/raw.MP4', 'in_us': 0, 'out_us': 1_000_000},
            {'schema': 2, 'project_id': self.work.name, 'asset_id': 'unknown',
             'in_us': 0, 'out_us': 1_000_000},
            {'schema': 2, 'project_id': self.work.name, 'asset_id': aid,
             'in_us': 0, 'out_us': 10**12},
        ], self.work.name, assets)
        result = engine.recommend(rows, {})
        self.assertEqual(len(engine.rejected), 5)
        self.assertTrue(result)  # 降级本地规则

    def test_assisted_accepts_valid_suggestion(self):
        rows, assets = self._context()
        aid, asset = next(iter(assets.items()))
        engine = AssistedRecommender([
            {'schema': 2, 'project_id': self.work.name, 'asset_id': aid,
             'in_us': 0, 'out_us': min(1_000_000, asset['duration_us']),
             'score': 0.95, 'reason': '外部辅助'},
        ], self.work.name, assets)
        result = engine.recommend(rows, {})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].reason, '外部辅助')
        self.assertEqual(engine.rejected, [])


if __name__ == '__main__':
    unittest.main()
