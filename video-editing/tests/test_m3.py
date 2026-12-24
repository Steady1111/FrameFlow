"""M3 版本化编辑、快速补找、局部渲染缓存与正式导出回归测试。"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ridecut.catalog import get_media, ingest, open_catalog, relocate_root
from ridecut.common import EXIT_STALE, FrameFlowError, StaleRevisionError, close_logging
from ridecut.draft import clips_to_shots, validate_draft
from ridecut.draft_store import load_draft, load_history, redo, undo
from ridecut.pipeline import run_export, run_rough, run_selects
from ridecut.quickfind import nearby_candidates
from tests.test_m1b import make_clip

HAS_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def probe(path: Path, entry: str) -> str:
    return subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_entries', entry,
        '-of', 'default=noprint_wrappers=1:nokey=1', str(path)], text=True).strip()


@unittest.skipUnless(HAS_FFMPEG, '需要 FFmpeg')
class M3Tests(unittest.TestCase):
    def setUp(self):
        close_logging()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(lambda: (close_logging(), tmp.cleanup()))
        self.base = Path(tmp.name)
        self.raw = self.base / 'raw'
        self.work = self.base / 'work'
        self.raw.mkdir()
        make_clip(self.raw / 'A.MP4', source='testsrc2', duration=6)
        make_clip(self.raw / 'B.MP4', source='smptebars', duration=6)
        ingest(self.raw, self.work)
        run_selects(self.work)
        run_rough(self.work, target_seconds=12, preview=False)
        self.draft = load_draft(self.work)

    def test_edit_operations_and_revision_conflict(self):
        import subprocess as sp
        import sys
        from ridecut.draft import apply_edit
        from ridecut.draft_store import record_change, save_draft

        d = self.draft
        rev = d['revision']
        first = apply_edit(d, 'trim', expected_revision=rev,
                           clip_id=d['clips'][0]['clip_id'], in_us=500_000, out_us=2_500_000)
        self.assertEqual(first['revision'], rev + 1)
        self.assertTrue(first['clips'][0]['locked'])
        self.assertEqual(first['clips'][0]['in_us'], 500_000)
        with self.assertRaises(StaleRevisionError) as ctx:
            apply_edit(first, 'remove', expected_revision=rev, clip_id=d['clips'][0]['clip_id'])
        self.assertIn('STALE_REVISION', str(ctx.exception))
        self.assertEqual(ctx.exception.code, EXIT_STALE)
        save_draft(self.work, first)

        c1, c2 = first['clips'][0]['clip_id'], first['clips'][1]['clip_id']
        moved = apply_edit(first, 'move', expected_revision=first['revision'],
                           clip_id=c2, before=c1)
        self.assertEqual(moved['clips'][0]['clip_id'], c2)
        with self.assertRaises(FrameFlowError):
            apply_edit(moved, 'move', expected_revision=moved['revision'],
                       clip_id=c2, before=c2)
        removed = apply_edit(moved, 'remove', expected_revision=moved['revision'], clip_id=c1)
        self.assertEqual(len(removed['excluded']), 1)
        locked = apply_edit(removed, 'lock', expected_revision=removed['revision'], clip_id=c2)
        self.assertTrue(locked['clips'][0]['locked'])
        unlocked = apply_edit(locked, 'unlock', expected_revision=locked['revision'], clip_id=c2)
        self.assertFalse(unlocked['clips'][0]['locked'])

        # CLI 版本冲突应返回退出码 5
        proc = sp.run([sys.executable, '-m', 'ridecut', 'edit', str(self.work),
                       '--revision', '1', 'lock', '--clip', c2],
                      capture_output=True, text=True,
                      cwd=str(Path(__file__).resolve().parents[1]))
        self.assertEqual(proc.returncode, EXIT_STALE)
        self.assertIn('STALE_REVISION', proc.stderr)

    def test_undo_redo_and_history(self):
        from ridecut.draft import apply_edit
        from ridecut.draft_store import record_change, save_draft
        before = self.draft
        cid = before['clips'][0]['clip_id']
        after = apply_edit(before, 'trim', expected_revision=before['revision'],
                           clip_id=cid, in_us=1_000_000, out_us=2_000_000)
        record_change(self.work, before, after)
        save_draft(self.work, after)
        undone = undo(self.work, after['revision'])
        self.assertEqual(undone['clips'][0]['in_us'], before['clips'][0]['in_us'])
        self.assertEqual(undone['revision'], after['revision'] + 1)
        redone = redo(self.work, undone['revision'])
        self.assertEqual(redone['clips'][0]['in_us'], 1_000_000)
        self.assertEqual(redone['revision'], undone['revision'] + 1)
        self.assertTrue(load_history(self.work)['past'])

    def test_quickfind_nearby_and_group(self):
        first_clip = self.draft['clips'][0]
        res = nearby_candidates(self.work, 0)
        self.assertIsInstance(res['candidates'], list)
        self.assertEqual(res['anchor_clip']['clip_id'], first_clip['clip_id'])
        self.assertEqual(res['source_us'], first_clip['in_us'])
        for c in res['candidates']:
            self.assertNotIn((c['asset_id'], c['start_us'], c['end_us']),
                             {(x['asset_id'], x['in_us'], x['out_us'])
                              for x in self.draft['clips']})

    def test_export_1080p60_partial_cache_and_protection(self):
        out = self.base / '成片.mp4'
        first = run_export(self.work, out, fps=60, size=[1920, 1080], audio_mode='mute')
        self.assertEqual(first['report']['reused_parts'], 0)
        self.assertEqual(probe(out, 'stream=width,height'), '1920\n1080')
        self.assertEqual(probe(out, 'stream=r_frame_rate'), '60/1')
        self.assertTrue((self.base / '成片_map.json').is_file())
        self.assertTrue((self.work / 'exports' / 'export_report.json').is_file())
        with self.assertRaises(FrameFlowError):
            run_export(self.work, out)
        # 编辑一个镜头后再次导出，其余镜头片段应命中缓存
        from ridecut.draft import apply_edit
        from ridecut.draft_store import record_change, save_draft
        updated = apply_edit(self.draft, 'trim', expected_revision=self.draft['revision'],
                             clip_id=self.draft['clips'][0]['clip_id'],
                             in_us=0, out_us=2_000_000)
        record_change(self.work, self.draft, updated)
        save_draft(self.work, updated)
        out2 = self.base / '成片2.mp4'
        second = run_export(self.work, out2, fps=60, size=[1920, 1080], audio_mode='mute')
        self.assertGreaterEqual(second['report']['reused_parts'], 1)
        self.assertTrue(out2.is_file())

    def test_missing_source_and_cross_project_reference(self):
        with closing(open_catalog(self.work)) as db:
            assets = get_media(db)
            rid = assets[0]['root_id']
            with db:
                db.execute('UPDATE roots SET path=? WHERE root_id=?',
                           (str(self.base / '不存在的盘'), rid))
        from ridecut.draft import clips_to_shots
        with closing(open_catalog(self.work)) as db:
            with self.assertRaises(FrameFlowError) as ctx:
                clips_to_shots(self.draft, {m['asset_id']: m for m in get_media(db)},
                               {r[0]: Path(r[1]) for r in db.execute('SELECT root_id,path FROM roots')})
            self.assertEqual(ctx.exception.code, 4)
        import sys
        out = self.base / '离线导出.mp4'
        proc = subprocess.run([sys.executable, '-m', 'ridecut', 'export', str(self.work),
                               '--output', str(out)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 4, proc.stderr)

    def test_cli_exit_codes_for_stale_revision(self):
        import sys
        rev = self.draft['revision']
        cid = self.draft['clips'][0]['clip_id']
        ok = subprocess.run([sys.executable, '-m', 'ridecut', 'edit', str(self.work),
                             '--revision', str(rev), 'lock', '--clip', cid],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        stale = subprocess.run([sys.executable, '-m', 'ridecut', 'edit', str(self.work),
                                '--revision', str(rev), 'lock', '--clip', cid],
                               capture_output=True, text=True)
        self.assertEqual(stale.returncode, EXIT_STALE, stale.stderr)
        self.assertIn('STALE_REVISION', stale.stderr)


if __name__ == '__main__':
    unittest.main()
