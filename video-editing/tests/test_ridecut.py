import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ridecut.plan import resolve_plan


class PlanTests(unittest.TestCase):
    index = {'1': [__file__, 3, 2]}

    def test_relative_offset_and_default_size(self):
        size, shots = resolve_plan(self.index, {'clips': [
            {'id': '1', 'offset': 0.5, 'duration': 1.5}]})
        self.assertEqual(size, (1080, 1920))
        self.assertEqual(shots[0].start, 3.5)

    def test_invalid_structure(self):
        for plan in [None, {}, {'clips': []}, {'clips': [{}]}, {'size': [5, 5]}]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                resolve_plan(self.index, plan)

    def test_invalid_times(self):
        for offset, duration in [(0, None), (0, True), (0, float('nan')),
                                 (0, float('inf')), (-1, 1), (0, 0), (1, 1.1)]:
            with self.subTest(offset=offset, duration=duration), self.assertRaises(ValueError):
                resolve_plan(self.index, {'clips': [
                    {'id': 1, 'offset': offset, 'duration': duration}]})

    def test_missing_source(self):
        with self.assertRaisesRegex(ValueError, '找不到原片'):
            resolve_plan({'1': [__file__ + '.missing', 0, 2]},
                         {'clips': [{'id': 1, 'duration': 1}]})

    def test_unknown_id(self):
        with self.assertRaisesRegex(ValueError, '第 2 个镜头.*99'):
            resolve_plan(self.index, {'clips': [{'id': 1, 'duration': 1}, {'id': 99}]})


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg')
class WorkflowTests(unittest.TestCase):
    def cli(self, *args, success=True):
        result = subprocess.run([sys.executable, '-m', 'ridecut', *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result.stdout if success else result.stderr

    def test_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / '骑行 01.mp4'
            work = root / 'raw'
            plan = root / 'plan.json'
            music = root / 'music.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=s=160x90:r=30:d=2', '-c:v', 'libx264', src], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'sine=duration=0.3', music], check=True)
            self.cli('reference', src, root / 'ref')
            self.assertTrue((root / 'ref/board_0001.jpg').is_file())
            self.cli('scan', root, work, '--step', '1')
            self.cli('brief', work, '--request', '车队出发')
            self.assertIn('车队出发', (work / 'prompt.txt').read_text(encoding='utf8'))
            plan.write_text('{"clips":[{"id":99}]}')
            out = root / 'silent.mp4'
            self.assertIn('99', self.cli('render', work, plan, out, success=False))
            self.assertFalse(out.exists())
            plan.write_text(json.dumps({'size': [720, 1280], 'clips': [
                {'id': 2, 'offset': 0.2, 'duration': 0.5}, {'id': 1, 'duration': 0.5}]}))
            self.assertIn('1.000', self.cli('validate', work, plan))
            self.assertFalse(out.exists())
            for args in [[], ['--music', music]]:
                target = root / 'music.mp4' if args else out
                self.cli('render', work, plan, target, *args)
                info = json.loads(subprocess.check_output([
                    'ffprobe', '-v', 'error', '-show_streams', '-of', 'json', target]))
                video, *audio = info['streams']
                self.assertEqual((video['width'], video['height']), (720, 1280))
                self.assertEqual(video['nb_frames'], '30')
                self.assertEqual([a['codec_name'] for a in audio], ['aac'] if args else [])
            self.assertIn('已存在', self.cli('render', work, plan, out, success=False))
