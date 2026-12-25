"""工作台审片应播放当前已保存的修订，并保留旧预览。"""
import json
import shutil
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut import catalog, draft_store, pipeline
from ridecut.common import DependencyError, InvalidInputError, StaleRevisionError
from ridecut.studio import Project
from tests.test_m1b import make_clip


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg')
class DraftPreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name) / '工作区'
        self.src = self.work.parent / '原片' / '出发 01.mp4'
        make_clip(self.src, duration=3, size='320x180')
        catalog.ingest(self.src.parent, self.work)
        with closing(catalog.open_catalog(self.work)) as db:
            aid = catalog.get_media(db)[0]['asset_id']
        draft_store.save_draft(self.work, dict(
            schema=2, revision=1, project_id='trip',
            profile=dict(size=[1920, 1080], fps_num=60, fps_den=1),
            clips=[dict(clip_id='c1', asset_id=aid, in_us=0, out_us=1000000),
                   dict(clip_id='c2', asset_id=aid, in_us=1500000, out_us=2500000)]))
        self.app = Project()

    def preview(self, revision):
        return self.app.execute('preview_draft', dict(work=str(self.work), revision=revision))

    def test_reopen_edit_and_undo(self):
        first = self.preview(1)
        self.assertEqual((first['fps_num'], first['fps_den']), (30, 1))
        self.assertEqual(first['segments'][1], dict(clip_id='c2', first_frame=30,
                                                  end_frame=60, src_in_us=1500000))
        path = self.app.files[first['preview'].split('/')[-1]]
        original = path.read_bytes()
        with patch('ridecut.pipeline.render_timeline', side_effect=AssertionError('不应重复编码')):
            self.app = Project()
            self.assertEqual(self.preview(1)['segments'], first['segments'])
        draft_store.edit_draft(self.work, 'trim', 1, dict(clip_id='c1', in_us=500000,
                                                        out_us=1000000))
        with self.assertRaises(StaleRevisionError):
            self.preview(1)
        draft_dir = self.work / 'drafts'
        snapshot = {p: p.read_bytes() for p in draft_dir.glob('*.json')}
        edited = self.preview(2)
        self.assertEqual(edited['revision'], 2)
        self.assertEqual(edited['segments'][1]['first_frame'], 15)
        self.assertEqual(snapshot, {p: p.read_bytes() for p in draft_dir.glob('*.json')})
        movie = self.app.files[edited['preview'].split('/')[-1]]
        mapping = movie.with_name(movie.stem + '_map.json')
        self.assertEqual(json.loads(mapping.read_text(encoding='utf8'))['reused_parts'], 1)
        draft_store.undo(self.work, 2)
        self.assertEqual(self.preview(3)['segments'], first['segments'])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.work / 'rough_report.json').exists())

    def test_stale_during_render_and_changed_original(self):
        with self.assertRaises(InvalidInputError):
            self.preview(None)
        render = pipeline.render_timeline

        def concurrent_edit(*args, **kwargs):
            result = render(*args, **kwargs)
            draft_store.edit_draft(self.work, 'lock', 1, dict(clip_id='c1'))
            return result

        with patch('ridecut.pipeline.render_timeline', side_effect=concurrent_edit):
            with self.assertRaises(StaleRevisionError):
                self.preview(1)
        self.preview(2)
        self.src.write_bytes(b'changed')
        with self.assertRaises(DependencyError):
            self.preview(2)
