import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from ridecut.studio import Project, WEB


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Project()
        self.plan = {'clips': [{'id': 1, 'duration': 1}]}
        for folder in ['raw', 'ref']:
            d = self.root / folder
            d.mkdir()
            source = d / 'test.mp4'
            source.touch()
            (d / 'index.json').write_text(json.dumps({'1': [str(source), 0, 3]}))
            self.app.open(d, folder == 'ref')
        self.data = dict(folder=str(self.root / 'raw'), plan=self.plan)

    def test_reference_preview_is_independent(self):
        with patch('ridecut.studio.render_timeline', side_effect=lambda s, size, out, **kw: out.touch()) as mock:
            self.app.execute('clip', dict(self.data, folder=str(self.root / 'ref'), ref=True))
            self.assertEqual(mock.call_args.args[0][0].source.parent.name, 'ref')
            self.app.execute('preview', self.data)
            self.assertEqual(mock.call_args.args[0][0].source.parent.name, 'raw')

    def test_reject_stale_plan_and_overwrite(self):
        with self.assertRaises(ValueError):
            self.app.execute('validate', dict(self.data, folder='other'))
        with self.assertRaises(ValueError):
            self.app.execute('render', dict(self.data, output=str(self.root / 'raw/test.mp4')))
        self.assertEqual(self.app.execute('validate', self.data)['duration'], 1)

    def test_cli_actions_have_controls(self):
        page = (WEB / 'index.html').read_text(encoding='utf8')
        for name in ('ingest', 'scan', 'reference', 'brief', 'selects', 'render', 'check'):
            self.assertIn(f'id="{name}"', page)


class StudioWorkflowTests(unittest.TestCase):
    def setUp(self):
        from ridecut.common import close_logging
        close_logging()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(lambda: (close_logging(), tmp.cleanup()))
        self.base = Path(tmp.name)
        self.raw = self.base / 'raw'
        self.work = self.base / 'work'
        self.app = Project()
        from tests.test_m1b import make_clip
        self.raw.mkdir()
        make_clip(self.raw / 'A.MP4', source='testsrc2', duration=6)
        make_clip(self.raw / 'B.MP4', source='smptebars', duration=6)

    def test_env_roots_and_relocate(self):
        env = self.app.execute('env', {})
        self.assertTrue(env['ok'])
        self.assertIn('ffmpeg', env)
        from ridecut.catalog import ingest
        ingest(self.raw, self.work)
        roots = self.app.execute('roots', {'work': str(self.work)})['roots']
        self.assertEqual(len(roots), 1)
        moved = self.raw.rename(self.base / '移动盘')
        res = self.app.execute('relocate', {'work': str(self.work),
                                            'root_id': roots[0]['root_id'],
                                            'path': str(moved)})
        self.assertEqual(res['path'], str(moved.resolve()))

    def test_rough_edit_undo_quickfind_and_export(self):
        from ridecut.pipeline import run_selects
        from ridecut.catalog import ingest
        ingest(self.raw, self.work)
        run_selects(self.work)
        env = self.app.execute('env', {})
        if not env['ok']:
            self.skipTest('缺少 FFmpeg')
        rough = self.app.execute('rough', {'work': str(self.work), 'target_seconds': 12})
        self.assertTrue(rough['draft']['clips'])
        self.assertTrue(rough['preview'])
        data = self.app.execute('draft', {'work': str(self.work)})
        self.assertEqual(data['draft']['revision'], rough['draft']['revision'])
        self.assertEqual(len(data['items']), len(rough['draft']['clips']))
        cid = rough['draft']['clips'][0]['clip_id']
        edited = self.app.execute('edit', {'work': str(self.work),
                                           'revision': rough['draft']['revision'],
                                           'operation': 'lock', 'clip_id': cid})
        self.assertEqual(edited['revision'], rough['draft']['revision'] + 1)
        undone = self.app.execute('undo', {'work': str(self.work),
                                           'revision': edited['revision']})
        self.assertEqual(undone['revision'], edited['revision'] + 1)
        found = self.app.execute('quickfind', {'work': str(self.work), 'at_us': 0})
        self.assertIsInstance(found['candidates'], list)
        out = self.base / '工作台成片.mp4'
        from ridecut.common import StaleRevisionError
        with self.assertRaises(StaleRevisionError):
            self.app.execute('export_draft', {'work': str(self.work), 'output': str(out),
                                               'revision': edited['revision']})
        self.assertFalse(out.exists())
        exported = self.app.execute('export_draft', {'work': str(self.work),
                                                     'output': str(out), 'fps': 60,
                                                     'size': [1920, 1080], 'audio': 'mute'})
        self.assertTrue(out.is_file())
        self.assertIn('url', exported)
        import json
        mapping = json.loads(out.with_name(out.stem + '_map.json').read_text(encoding='utf8'))
        self.assertEqual(mapping['revision'], undone['revision'])
        self.assertEqual(mapping['project_id'], rough['draft']['project_id'])

    def test_controls_include_new_features(self):
        page = (WEB / 'index.html').read_text(encoding='utf8')
        for name in ('oneClick', 'oneClickModal', 'draftBox', 'envCheck', 'targetSeconds',
                     'openProjectBox', 'projectBox', 'projOpen', 'projAddRoot', 'rootRelocate',
                     'draftUndo', 'draftRedo', 'draftFind', 'draftExport',
                     'draftSize', 'draftFps', 'draftAudio', 'draftCodec',
                     'cfgFfmpeg', 'cfgFfprobe', 'saveTools', 'roughTemplate'):
            self.assertIn(f'id="{name}"', page)
        launcher = (WEB.parent.parent / 'Start-FrameFlow.cmd').read_text(encoding='utf8')
        self.assertNotIn('where ffmpeg', launcher)
        self.assertIn('-m ridecut.studio', launcher)

    def test_set_tools_and_profile_override(self):
        import os
        from unittest import mock
        from ridecut.ffenv import environment_report
        with mock.patch.dict(os.environ, {
                'RIDECUT_TOOLS_CONFIG': str(self.base / 'tools.json')}):
            from ridecut.ffenv import _candidate
            real_ff = _candidate('ffmpeg')
            real_probe = _candidate('ffprobe')
            if not real_ff or not real_probe:
                self.skipTest('缺少 FFmpeg')
            with self.assertRaises(Exception):
                self.app.execute('set_tools', {'ffmpeg': str(self.base / 'none.exe'),
                                              'ffprobe': real_probe})
            saved = self.app.execute('set_tools', {'ffmpeg': real_ff, 'ffprobe': real_probe})
            self.assertTrue(saved['ok'])
            self.assertTrue((self.base / 'tools.json').is_file())
            self.assertTrue(environment_report()['ok'])

        from ridecut.catalog import ingest
        from ridecut.pipeline import run_selects
        ingest(self.raw, self.work)
        run_selects(self.work)
        rough = self.app.execute('rough', {'work': str(self.work), 'target_seconds': 12,
                                          'size': [1920, 1080], 'fps': 30})
        self.assertEqual(rough['draft']['profile']['fps_num'], 30)
        self.assertEqual(rough['report']['saved_as'], 'draft')
        again = self.app.execute('rough', {'work': str(self.work), 'target_seconds': 12})
        self.assertEqual(again['report']['saved_as'], 'candidate')
        loaded = self.app.execute('draft', {'work': str(self.work)})['draft']
        self.assertEqual(loaded['revision'], rough['draft']['revision'])
