import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ridecut.catalog import ingest, probe, relocate_root, schema_info


class CatalogTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '旅途'
        self.work = Path(temp.name) / 'work'
        self.root.mkdir()
        self.clip = self.root / '原片.MP4'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=64x64:rate=10:duration=3.5', '-vf',
                        r'select=if(lt(n\,10)\,not(mod(n\,2))\,1)',
                        '-fps_mode', 'vfr', '-c:v', 'mpeg4', str(self.clip)], check=True)

    def windows(self, work):
        with closing(sqlite3.connect(work / 'catalog.sqlite')) as db:
            return db.execute('SELECT relpath,start_us,end_us FROM windows '
                              'ORDER BY relpath,start_us').fetchall()

    def test_variable_rate_tail_and_move(self):
        ingest(self.root, self.work)
        self.assertEqual(self.windows(self.work), [('原片.MP4', 0, 3000000),
                                                  ('原片.MP4', 3000000, 3500000)])
        moved = self.root.rename(self.root.with_name('移动硬盘'))
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            self.assertEqual(schema_info(db)['version'], 2)
            rid, aid = db.execute('SELECT root_id FROM roots').fetchone()[0], \
                       db.execute('SELECT asset_id FROM assets').fetchone()[0]
            relocate_root(db, rid, moved)
        self.assertEqual(ingest(moved, self.work, True)['reused'], 1)
        with closing(sqlite3.connect(self.work / 'catalog.sqlite')) as db:
            self.assertEqual(db.execute('SELECT asset_id FROM assets').fetchone()[0], aid)

    def test_bad_file_and_retry(self):
        bad = self.root / 'bad.mov'
        bad.write_bytes(b'broken')
        self.assertEqual(ingest(self.root, self.work)['failed'], 1)
        shutil.copyfile(self.clip, bad)
        self.assertEqual(ingest(self.root, self.work, True),
                         dict(indexed=1, reused=1, failed=0))

    def test_resume_after_interrupt(self):
        folder = self.root / '另一机位'
        folder.mkdir()
        shutil.copyfile(self.clip, folder / self.clip.name)
        with patch('ridecut.catalog.probe', side_effect=[probe(self.clip), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                ingest(self.root, self.work)
        self.assertEqual(ingest(self.root, self.work, True)['reused'], 1)
        fresh = self.work.with_name('fresh')
        ingest(self.root, fresh)
        self.assertEqual(self.windows(self.work), self.windows(fresh))
        self.assertEqual(len(self.windows(fresh)), 4)
