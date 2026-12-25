"""单视频粗剪及自动工作目录的保护性回归。"""
import shutil
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut import catalog, studio
from ridecut.common import close_logging


class SingleSourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(close_logging)
        self.raw = Path(tmp.name) / '摩旅 样片'
        self.raw.mkdir()
        self.clip = self.raw / '机位 A.MP4'
        self.work = Path(tmp.name) / '工作目录'
        self.app = studio.Project()

    def test_new_work_is_unique_and_outside_source(self):
        expected = Path(__file__).resolve().parents[2] / 'FrameFlowFiles' / 'FrameFlowWork'
        self.assertEqual(studio.WORK_ROOT, expected)
        with patch.object(studio, 'WORK_ROOT', self.work):
            first = Path(self.app.execute('new_work', {})['work'])
            second = Path(self.app.execute('new_work', {'source': str(self.raw)})['work'])
            self.assertNotEqual(first, second)
            for item in (first, second):
                self.assertTrue(item.is_dir() and item.is_absolute())
                self.assertEqual(item.parent, self.work.resolve())
        with patch.object(studio, 'WORK_ROOT', self.raw / 'inside'):
            with self.assertRaisesRegex(ValueError, '素材目录内'):
                self.app.execute('new_work', {'source': str(self.raw)})
            self.assertFalse((self.raw / 'inside').exists())

    def test_refresh_one_preserves_siblings_and_folder_refresh_removes_missing(self):
        sibling = self.raw / '其他视频.mov'
        for file in (self.clip, sibling):
            file.touch()
        with patch.object(catalog, 'probe', return_value=(3000000, '1/30', None)):
            catalog.ingest(self.raw, self.work)
            with closing(catalog.open_catalog(self.work)) as db:
                before = catalog.get_media(db)
            with patch.object(Path, 'rglob', side_effect=AssertionError('不应遍历相邻视频')):
                self.assertEqual(catalog.ingest(self.clip, self.work, resume=True)['reused'], 1)
            with closing(catalog.open_catalog(self.work)) as db:
                self.assertEqual(catalog.get_media(db), before)
            sibling.unlink()
            catalog.ingest(self.raw, self.work)
            with closing(catalog.open_catalog(self.work)) as db:
                self.assertEqual([a['relpath'] for a in catalog.get_media(db)], [self.clip.name])

    def test_reject_invalid_file_or_work_before_creating_index(self):
        self.clip.touch()
        other = self.raw / 'test.txt'
        other.touch()
        for src, work in [(other, self.work), (self.clip, self.clip),
                          (self.clip, self.raw / 'inside'), (self.raw, self.raw / 'inside')]:
            with self.subTest(src=src, work=work), self.assertRaises(ValueError):
                self.app.selects({'source': str(src), 'work': str(work)})
            self.assertFalse((work / 'catalog.sqlite').exists())

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg')
    def test_single_clip_rough_skips_unselected_neighbor(self):
        from tests.test_m1b import make_clip
        make_clip(self.clip, duration=4)
        sibling = self.raw / '未选择.mp4'
        sibling.write_bytes(b'broken')
        original = self.clip.read_bytes()
        with patch.object(studio, 'WORK_ROOT', self.work):
            data = self.app.execute('new_work', {'source': str(self.clip)})
        result = self.app.execute('selects', dict(data, source=str(self.clip)))
        self.assertEqual(result['report']['assets'], 1)
        self.assertEqual(result['report']['ingest_failed_assets'], 0)
        rough = self.app.execute('rough', data)
        self.assertTrue(rough['preview'])
        self.assertTrue(rough['draft']['clips'])
        self.assertEqual(self.clip.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, '无法读取所选视频'):
            self.app.execute('selects', dict(data, source=str(sibling)))
