import io
import tempfile
import unittest
from contextlib import closing, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from ridecut import catalog, draft_store
from ridecut.__main__ import main
from ridecut.common import InvalidInputError, StaleRevisionError
from ridecut.studio import Project


class EditGuardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name) / '工作目录'
        raw = Path(folder.name) / '原片'
        raw.mkdir()
        (raw / 'a.mp4').touch()
        (raw / 'b.mp4').touch()
        with patch('ridecut.catalog.probe', return_value=(2_000_000, '1/30', None)):
            catalog.ingest(raw, self.work)
        with closing(catalog.open_catalog(self.work)) as db:
            first, second = catalog.get_media(db)
        self.other = second['asset_id']
        self.draft = dict(schema=2, project_id='trip', revision=1,
                          profile=dict(size=[1280, 720], fps_num=30),
                          clips=[dict(clip_id='c1', asset_id=first['asset_id'],
                                      in_us=0, out_us=1_000_000, locked=False)])
        draft_store.save_draft(self.work, self.draft)
        self.app = Project()

    def edit(self, **params):
        with patch('ridecut.ffenv.apply'):
            return self.app.execute('edit', dict(work=str(self.work), clip_id='c1', **params))

    def assert_unchanged(self):
        self.assertEqual(draft_store.load_draft(self.work), self.draft)
        self.assertFalse(draft_store.history_file(self.work).exists())
        self.assertFalse((self.work / 'drafts' / 'r002.json').exists())

    def test_locked_replace_requires_unlock(self):
        self.draft['clips'][0]['locked'] = True
        draft_store.save_draft(self.work, self.draft)
        with self.assertRaisesRegex(InvalidInputError, '锁定'):
            self.edit(operation='replace', revision=1, asset_id=self.other,
                      in_us=0, out_us=1_000_000)
        self.assert_unchanged()

    def test_revision_required(self):
        for data in ({}, {'revision': None}, {'revision': True}):
            with self.assertRaises(InvalidInputError):
                self.edit(operation='remove', **data)
        with self.assertRaises(StaleRevisionError):
            self.edit(operation='remove', revision=2)
        self.assert_unchanged()

    def test_reject_unknown_or_overlong_before_history(self):
        for op in ('insert', 'replace', 'trim'):
            with self.assertRaises(InvalidInputError):
                self.edit(operation=op, revision=1, asset_id=self.other,
                          in_us=0, out_us=2_000_001)
            self.assert_unchanged()
        for op in ('insert', 'replace'):
            with self.assertRaises(InvalidInputError):
                self.edit(operation=op, revision=1, asset_id='not-in-project',
                          in_us=0, out_us=1_000_000)
            self.assert_unchanged()
        saved = self.edit(operation='replace', revision=1, asset_id=self.other,
                          in_us=0, out_us=2_000_000)
        self.assertEqual(saved['draft']['clips'][0]['relpath'], 'b.mp4')
        self.assertEqual(draft_store.load_history(self.work)['past'], [self.draft])

    def test_cli_uses_same_validation(self):
        args = ['ridecut', 'edit', str(self.work), '--revision', '1',
                'trim', '--clip', 'c1', '--in', '0', '--out', '2.1']
        with patch('sys.argv', args), patch('ridecut.__main__.apply_env', return_value={'ok': True}), \
                redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as err:
            main()
        self.assertEqual(err.exception.code, 2)
        self.assertIn('越界', errors.getvalue())
        self.assert_unchanged()
