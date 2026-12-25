"""导出镜头边界、缓存恢复和文件保护。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ridecut.catalog import file_fingerprint
from ridecut.common import DependencyError, RenderError
from ridecut.contracts import Shot
from ridecut.draft import clips_to_shots
from ridecut.render import render_timeline
from tests.test_m1b import HAS_FFMPEG, make_clip, probe


@unittest.skipUnless(HAS_FFMPEG, '需要 FFmpeg')
class ExportGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "骑友's work"
        self.video = self.folder / "silent.mp4"
        make_clip(self.video, duration=3, size="128x72")
        self.shots = [Shot("a", self.video.name, self.video, 500000, 1500000, "c1")]
        self.profile = dict(size=[128, 72], fps_num=30)
        self.out = self.folder / "成片.mp4"
        self.sidecar = self.folder / "成片_map.json"

    def test_mixed_audio_respects_trim_and_cache_recovers(self):
        audio = self.folder / "audio.mp4"
        make_clip(audio, duration=2, size="128x72", audio=True)
        self.shots.append(Shot("b", audio.name, audio, 0, 1000000, "c2"))
        cache = self.folder / "cache"
        sentinel = self.folder / "成片.mp4.tmp.mp4"
        sentinel.write_bytes(b"unrelated")
        render_timeline(self.shots, self.profile, self.out, cache_dir=cache,
                        project_id="trip01", revision=7)
        self.assertEqual(sentinel.read_bytes(), b"unrelated")
        data = json.loads(self.sidecar.read_text(encoding="utf-8"))
        self.assertEqual((data["project_id"], data["revision"]), ("trip01", 7))
        self.assertEqual([s["end_frame"] for s in data["segments"]], [30, 60])
        self.assertEqual(probe(self.out, "stream=nb_frames").splitlines()[0], "60")
        part = next(cache.glob("*.mp4"))
        part.write_bytes(part.read_bytes()[:part.stat().st_size // 2])
        again = render_timeline(self.shots, self.profile, self.folder / "second.mp4", cache_dir=cache)
        self.assertEqual(again["reused_parts"], 1)
        self.assertEqual(again["segments"], data["segments"])

    def test_protect_existing_map_and_concurrent_output(self):
        self.sidecar.write_bytes(b"existing")
        with self.assertRaises(RenderError):
            render_timeline(self.shots, self.profile, self.out)
        self.assertEqual(self.sidecar.read_bytes(), b"existing")
        self.sidecar.unlink()
        with patch("ridecut.render._verify_output", side_effect=lambda _: self.out.write_bytes(b"other")):
            with self.assertRaises(RenderError):
                render_timeline(self.shots, self.profile, self.out)
        self.assertEqual(self.out.read_bytes(), b"other")
        self.assertFalse(self.sidecar.exists())

    def test_reject_replaced_original_before_render(self):
        assets = {"a": dict(root_id="r", relpath=self.video.name, duration_us=3000000,
                            fingerprint=file_fingerprint(self.video))}
        self.video.write_bytes(b"another file")
        with self.assertRaises(DependencyError):
            clips_to_shots({"clips": [self.shots[0].to_dict()]}, assets, {"r": self.folder})
