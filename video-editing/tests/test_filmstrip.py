from pathlib import Path
import unittest
from unittest.mock import patch
from ridecut.filmstrip import Original
from ridecut.studio import Project


class StripTests(unittest.TestCase):
    def setUp(self):
        self.original = Original(Path(__file__), Path(__file__).parent, 'a', 60_012_000, '')

    def test_edges(self):
        start = self.original.nearby(0)
        self.assertEqual(len(start['items']), 7)
        self.assertEqual(start['center'], 0)
        self.assertEqual(self.original.nearby(3_000_000)['center'], 1)
        self.assertEqual(self.original.nearby(2_999_999)['center'], 0)
        self.assertEqual(self.original.window(20), (60_000_000, 60_012_000))
        self.assertEqual(self.original.nearby(60_011_999)['items'][-1]['end_us'],60_012_000)
        for bad in (-1,60_012_000,False):
            with self.assertRaises(ValueError):
                self.original.nearby(bad)

    def test_short_source_and_gaps(self):
        short = Original(Path(__file__),Path('.'),'a',140_000,'')
        self.assertEqual(short.nearby(0)['count'],1)
        for at in (0, 25_000_000, 60_000_000):
            r = self.original.nearby(at)
            self.assertIn(r['center'],[s['index'] for s in r['items']])
            for left,right in zip(r['items'],r['items'][1:]):
                self.assertEqual(left['end_us'],right['start_us'])

    def test_registration_does_not_decode(self):
        app = Project()
        app.originals['media/test'] = self.original
        data = dict(url='media/test', at_us=9_000_000)
        with patch('ridecut.studio.subprocess.run') as run:
            a = app.execute('original_windows',data)
            self.assertEqual(a,app.execute('original_windows',data))
            run.assert_not_called()
        self.assertEqual(len(app.thumbs),7)
        with self.assertRaises(ValueError):
            app.execute('original_windows',dict(data,url='stale'))
        with self.assertRaises(ValueError):
            Original(Path(__file__), Path('.'), 'a', 1, 'old').verify()
