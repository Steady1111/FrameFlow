"""M1b 与渲染模块的合成测试：全部使用 FFmpeg 临时生成素材，不依赖客户视频。"""
from __future__ import annotations

import csv
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut.catalog import get_analysis_rows, ingest
from ridecut.common import FrameFlowError
from ridecut.contracts import check_range, validate_selects_map
from ridecut.render import render_timeline
from ridecut.select import run_selects, stream_analyze_asset

HAS_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def ff(*args, check=True):
    return subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                           *map(str, args)], check=check, capture_output=True, text=True)


def probe(path: Path, entries: str) -> str:
    return subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_entries', entries,
        '-of', 'default=noprint_wrappers=1:nokey=1', str(path)], text=True).strip()


def make_clip(path: Path, *, size='640x360', rate=30, duration=6,
              source='testsrc2', codec='libx264', audio=False, timecode=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    vf = []
    if timecode:
        vf.append(r"drawtext=fontcolor=white:fontsize=20:text='%{pts\:hms}':x=10:y=10")
    if source.startswith('color='):
        lavfi = f'{source}:s={size}:r={rate}:d={duration}'
    else:
        lavfi = f'{source}=size={size}:rate={rate}:duration={duration}'
    cmd = ['-f', 'lavfi', '-i', lavfi]
    if audio:
        cmd += ['-f', 'lavfi', '-i', f'anullsrc=d={duration}']
    if vf:
        cmd += ['-vf', ','.join(vf)]
    cmd += ['-map', '0:v:0']
    if audio:
        cmd += ['-map', '1:a:0', '-c:a', 'aac']
    else:
        cmd += ['-an']
    cmd += ['-c:v', codec, '-pix_fmt', 'yuv420p', '-r', str(rate), path]
    ff(*cmd)


@unittest.skipUnless(HAS_FFMPEG, '需要 FFmpeg')
class M1bTests(unittest.TestCase):
    def setUp(self):
        self.tmp = __import__('tempfile').TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.raw = self.root / 'raw 素材'
        self.work = self.root / 'work'
        self.raw.mkdir()

    def ingest_and_selects(self, force=False):
        ingest(self.raw, self.work)
        result = run_selects(self.work, force=force)
        review = self.work / 'review' / 'r001'
        return result, review

    def test_chinese_same_name_black_duplicate_review_and_cache(self):
        # 中文与空格路径、同名文件（不同子目录）、黑屏、静态重复、无音轨、损坏视频
        make_clip(self.raw / '机位 A' / '骑行 01.MP4', source='testsrc2', duration=6, timecode=True)
        make_clip(self.raw / '机位 A' / '黑屏.MP4', source='color=c=black', duration=6)
        make_clip(self.raw / '机位 B' / '骑行 01.MP4', source='smptebars', duration=6)
        (self.raw / '机位 B' / 'bad.mov').write_bytes(b'broken')

        result, review = self.ingest_and_selects()
        for name in ('selects.mp4', 'selects_map.json', 'review.csv'):
            self.assertTrue((review / name).is_file(), name)
        self.assertTrue((self.work / 'analysis_report.json').is_file())

        map_data = json.loads((review / 'selects_map.json').read_text(encoding='utf8'))
        validate_selects_map(map_data)
        self.assertEqual(map_data['profile']['size'], [1280, 720])
        self.assertEqual(map_data['profile']['fps_num'], 30)
        from ridecut.config import DEFAULT_CONFIG, pick_font
        self.assertEqual(map_data['font'], pick_font(DEFAULT_CONFIG) or 'short_id')

        with (review / 'review.csv').open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 6)  # 3 个有效素材 × 2 窗，坏片不生成窗口
        flags = [json.loads(r['flags']) for r in rows]
        self.assertIn('black', flags[2])
        self.assertEqual(rows[2]['status'], 'review')
        self.assertTrue(any('duplicate' in x for x in flags))
        # 同名文件分组 ID 不碰撞
        gids = {r['group_id'] for r in rows if r['group_id']}
        self.assertEqual(len(gids), sum(1 for r in rows if '重复组代表' in r['reason']))

        # 定帧率源：映射帧数与源时间严格对应，误差不超过一帧
        for seg in map_data['segments']:
            expected = round((seg['src_out_us'] - seg['src_in_us']) * 30 / 1_000_000)
            self.assertLessEqual(abs((seg['end_frame'] - seg['first_frame']) - expected), 1)
        self.assertEqual(probe(review / 'selects.mp4', 'stream=r_frame_rate'), '30/1')

        # 缓存复用：第二次运行不重新解码，窗口集合与状态一致
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            before = get_analysis_rows(db, 'a1')
        again, _ = self.ingest_and_selects()
        self.assertEqual(again['report']['cached_assets'], 3)
        self.assertEqual(again['report']['cache_reuse_s'], 18.0)
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            after = get_analysis_rows(db, 'a1')
        self.assertEqual([(r['relpath'], r['start_us'], r['status'], r['group_id']) for r in before],
                         [(r['relpath'], r['start_us'], r['status'], r['group_id']) for r in after])

    def test_resume_matches_full_run(self):
        make_clip(self.raw / 'A.MP4', source='testsrc2', duration=9)
        make_clip(self.raw / 'B.MP4', source='smptebars', duration=9)
        ingest(self.raw, self.work)
        full = run_selects(self.work)
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            full_rows = get_analysis_rows(db, 'a1')

        work2 = self.root / 'work_resume'
        (work2 / 'config.json').parent.mkdir(parents=True, exist_ok=True)
        (work2 / 'config.json').write_text(
            json.dumps({'analysis': {'batch_windows': 1}}), encoding='utf8')
        ingest(self.raw, work2)
        first = True

        def flaky(*args, **kwargs):
            nonlocal first
            for i, item in enumerate(stream_analyze_asset(*args, **kwargs)):
                if i >= 2 and first:
                    first = False
                    raise KeyboardInterrupt()
                yield item

        with patch('ridecut.select.stream_analyze_asset', side_effect=flaky):
            with self.assertRaises(KeyboardInterrupt):
                run_selects(work2)
        resumed = run_selects(work2)
        with closing(sqlite3.connect(work2 / 'catalog.sqlite')) as db:
            resume_rows = get_analysis_rows(db, 'a1')
        self.assertEqual([(r['relpath'], r['start_us'], r['end_us']) for r in full_rows],
                         [(r['relpath'], r['start_us'], r['end_us']) for r in resume_rows])
        self.assertEqual(full['report']['status_counts'], resumed['report']['status_counts'])

    def test_4k60_h265_orientations_audio_and_render_profile(self):
        make_clip(self.raw / '4k60.MP4', size='3840x2160', rate=60, duration=1,
                  codec='libx265', source='testsrc2')
        make_clip(self.raw / '1080p60_竖.MP4', size='1080x1920', rate=60, duration=1,
                  codec='libx264', source='smptebars', audio=True)
        result, review = self.ingest_and_selects()
        self.assertEqual(result['report']['assets'], 2)
        self.assertEqual(probe(review / 'selects.mp4', 'stream=width,height').splitlines(),
                         ['1280', '720'])

        from ridecut.contracts import Shot
        shots = [Shot('a1', '4k60.MP4', self.raw / '4k60.MP4', 0, 1_000_000, 'c1'),
                 Shot('a2', '1080p60_竖.MP4', self.raw / '1080p60_竖.MP4', 0, 1_000_000, 'c2')]
        landscape = self.root / 'out_1080p60.mp4'
        mapping = render_timeline(shots, {'size': [1920, 1080], 'fps_num': 60, 'fps_den': 1},
                                  landscape, audio_mode='keep')
        self.assertEqual(probe(landscape, 'stream=width,height'), '1920\n1080')
        self.assertEqual(probe(landscape, 'stream=r_frame_rate').splitlines()[0], '60/1')
        self.assertEqual(probe(landscape, 'stream=codec_name').splitlines()[-1], 'aac')
        self.assertEqual(len(mapping['segments']), 2)
        self.assertTrue((landscape.with_name('out_1080p60_map.json')).is_file())
        with self.assertRaises(FrameFlowError):
            render_timeline(shots, {'size': [1920, 1080], 'fps_num': 60, 'fps_den': 1}, landscape)

        portrait = self.root / 'out_vertical.mp4'
        render_timeline(shots[:1], {'size': [1080, 1920], 'fps_num': 60, 'fps_den': 1},
                        portrait, audio_mode='mute')
        self.assertEqual(probe(portrait, 'stream=width,height'), '1080\n1920')
        self.assertEqual(probe(portrait, 'stream=codec_name'), 'h264')

    def test_gpu_fallback_to_cpu(self):
        make_clip(self.raw / 'a.MP4', duration=1)
        from ridecut.contracts import Shot
        shot = Shot('a1', 'a.MP4', self.raw / 'a.MP4', 0, 1_000_000, 'c1')
        out = self.root / 'fallback.mp4'
        render_timeline([shot], {'size': [1280, 720], 'fps_num': 30, 'fps_den': 1},
                        out, vcodec='h264_nonexistent_encoder', gpu_fallback=True)
        self.assertTrue(out.is_file())
        self.assertEqual(probe(out, 'stream=codec_name'), 'h264')

    def test_contracts_reject_invalid_schema_and_time(self):
        from ridecut.contracts import read_json, validate_profile
        bad = self.root / 'bad.json'
        bad.write_text('{"schema": 99}', encoding='utf8')
        with self.assertRaises(FrameFlowError):
            read_json(bad, expected_schema=1)
        with self.assertRaises(FrameFlowError):
            check_range(5, 3, 10, 'clip')
        with self.assertRaises(FrameFlowError):
            check_range(0, 11, 10, 'clip')
        with self.assertRaises(FrameFlowError):
            validate_profile({'size': [100, 100], 'fps_num': True, 'fps_den': 1})


if __name__ == '__main__':
    unittest.main()
