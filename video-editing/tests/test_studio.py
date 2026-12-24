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
