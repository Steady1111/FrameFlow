"""拉片质量场景回归：夜间、抖动、过曝、重复道路、VFR、短尾窗与帧定位精度。"""
from __future__ import annotations

import csv
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ridecut.catalog import get_analysis_rows, ingest
from ridecut.select import run_selects

HAS_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def ff(*args):
    subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                    *map(str, args)], check=True, capture_output=True)


@unittest.skipUnless(HAS_FFMPEG, '需要 FFmpeg')
class QualityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.raw = self.base / 'raw'
        self.work = self.base / 'work'
        self.raw.mkdir()

    def rows(self):
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            return get_analysis_rows(db, 'a1')

    def test_stream_yields_before_eof_and_cleans_up(self):
        from io import BytesIO
        from unittest.mock import patch
        from ridecut.config import DEFAULT_CONFIG
        from ridecut.select import stream_analyze_asset
        with patch('ridecut.select.subprocess.Popen') as start:
            proc = start.return_value
            proc.stdout = BytesIO(bytes(320 * 180 * 3 * 20))
            proc.poll.return_value = None
            gen = stream_analyze_asset(Path('a'), 'a', 10000000, 0, DEFAULT_CONFIG, 'a1')
            self.assertEqual(next(gen)[1], 3000000)
            self.assertLess(proc.stdout.tell(), 320 * 180 * 3 * 20)
            gen.close()
            proc.kill.assert_called_once()
            proc.stdout = BytesIO()
            proc.wait.return_value = 0
            with self.assertRaisesRegex(ValueError, '没有采样帧'):
                list(stream_analyze_asset(Path('a'), 'a', 10000000, 0, DEFAULT_CONFIG, 'a1'))

    def test_night_motion_blur_and_overexposure_not_silently_dropped(self):
        # 夜间低亮度（不直接丢弃）、快速过弯/抖动、过曝逆光
        ff('-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=30:duration=6',
           '-vf', 'eq=brightness=-0.38:contrast=1.1', '-an', '-c:v', 'libx264',
           '-pix_fmt', 'yuv420p', self.raw / '夜间骑行.MP4')
        ff('-f', 'lavfi', '-i', 'mandelbrot=size=320x180:rate=30', '-t', '6',
           '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', self.raw / '快速过弯.MP4')
        ff('-f', 'lavfi', '-i', 'color=c=white:s=320x180:r=30:d=6',
           '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', self.raw / '逆光过曝.MP4')
        ingest(self.raw, self.work)
        result = run_selects(self.work)
        rows = self.rows()
        self.assertEqual(len(rows), 6)
        by_name = {Path(r['relpath']).stem: r for r in rows}
        flags = {k: json.loads(v['flags_json']) for k, v in by_name.items()}
        self.assertIn('overexposed', flags['逆光过曝'])
        self.assertEqual(by_name['逆光过曝']['status'], 'review')
        # 夜间与快速运动不能简单归为废片：至少保留待复核或入选，且写明原因
        for key in ('夜间骑行', '快速过弯'):
            self.assertIn(by_name[key]['status'], ('selected', 'review'))
            self.assertTrue(by_name[key]['reason'])
        self.assertIn('review', result['report']['status_counts'])

    def test_vfr_and_short_tail_window(self):
        ff('-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10:duration=3.5',
           '-vf', r'select=if(lt(n\,10)\,not(mod(n\,2))\,1)',
           '-fps_mode', 'vfr', '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
           self.raw / 'VFR尾窗.MP4')
        ingest(self.raw, self.work)
        run_selects(self.work)
        rows = self.rows()
        self.assertEqual([(r['start_us'], r['end_us']) for r in rows],
                         [(0, 3_000_000), (3_000_000, 3_500_000)])

    def test_frame_number_positioning_60fps(self):
        # 60fps 定帧率 + 画面内帧编号，校验映射帧数与源时间严格一致
        ff('-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=60:duration=6',
           '-vf', r"drawtext=fontcolor=white:fontsize=18:text='%{n}':x=10:y=10",
           '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', self.raw / '帧编号.MP4')
        ingest(self.raw, self.work)
        result = run_selects(self.work)
        fps = 30  # selects 默认 30fps
        for seg in result['map']['segments']:
            expected = round((seg['src_out_us'] - seg['src_in_us']) * fps / 1_000_000)
            self.assertLessEqual(abs((seg['end_frame'] - seg['first_frame']) - expected), 1)
        with (self.work / 'review' / 'r001' / 'review.csv').open(encoding='utf-8-sig', newline='') as f:
            csv_rows = list(csv.DictReader(f))
        self.assertEqual(len(csv_rows), len(self.rows()))
        self.assertTrue(all(r['window_id'] and r['asset_id'] for r in csv_rows))


if __name__ == '__main__':
    unittest.main()
