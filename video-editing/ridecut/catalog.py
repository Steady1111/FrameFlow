"""素材索引与分析结果的唯一 SQLite 访问入口。一个事务覆盖一个文件或一批窗口。"""
import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

VIDEO = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.mts', '.m2ts', '.webm'}
WINDOW_US = 3_000_000


def probe(path):
    result = subprocess.run([
        'ffprobe', '-v', 'error', '-select_streams', 'V:0',
        '-show_entries', 'stream=duration,time_base:format=duration:format_tags=model',
        '-of', 'json', str(path)
    ], capture_output=True, encoding='utf8', errors='replace')
    if result.returncode:
        raise ValueError(result.stderr.strip()[-500:] or '探测失败')
    info = json.loads(result.stdout)
    if not info.get('streams'):
        raise ValueError('没有视频流')
    stream = info['streams'][0]
    fmt = info.get('format', {})
    for raw in (stream.get('duration'), fmt.get('duration')):
        try:
            seconds = Decimal(str(raw))
            if seconds.is_finite() and 0 < seconds < 10**12:
                us = round(seconds * 1_000_000)
                if us:
                    return us, stream.get('time_base'), fmt.get('tags', {}).get('model')
        except InvalidOperation:
            continue
    raise ValueError('无法确定时长')


def ingest(source: Path, work: Path, resume=False):
    source, work = source.resolve(), work.resolve()
    if not source.is_dir() or work.is_relative_to(source):
        raise ValueError('请选择有效素材目录，并将工作区放在素材目录外')
    paths = sorted(p for p in source.rglob('*') if p.suffix.lower() in VIDEO and p.is_file())
    if not paths:
        raise ValueError('未找到支持的视频，原索引保持不变')
    work.mkdir(parents=True, exist_ok=True)
    stats = dict(indexed=0, reused=0, failed=0)
    with closing(sqlite3.connect(work / 'catalog.sqlite')) as db:
        db.execute('PRAGMA foreign_keys = ON')
        db.executescript("""
            CREATE TABLE IF NOT EXISTS project(root TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS media(
                path TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER,
                duration_us INTEGER, time_base TEXT, model TEXT, error TEXT,
                present INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS windows(
                path TEXT, start_us INTEGER, end_us INTEGER, PRIMARY KEY(path,start_us));
        """)
        with db:
            db.execute('DELETE FROM project')
            db.execute('INSERT INTO project VALUES (?)', (str(source),))
            db.execute('UPDATE media SET present=0')
            db.executemany('INSERT INTO media(path) VALUES (?) ON CONFLICT(path) DO UPDATE SET present=1',
                           ((p.relative_to(source).as_posix(),) for p in paths))
        for path in paths:
            key = path.relative_to(source).as_posix()
            size = stamp = duration = base = model = error = None
            try:
                st = path.stat()
                size, stamp = st.st_size, st.st_mtime_ns
                if resume and db.execute(
                    'SELECT 1 FROM media WHERE path=? AND size=? AND mtime_ns=? AND duration_us>0',
                    (key, size, stamp)
                ).fetchone():
                    stats['reused'] += 1
                    continue
                duration, base, model = probe(path)
                stats['indexed'] += 1
            except (ValueError, OSError) as exc:
                if isinstance(exc, FileNotFoundError) and exc.filename == 'ffprobe':
                    raise
                error = str(exc)
                stats['failed'] += 1
            with db:
                db.execute('DELETE FROM windows WHERE path=?', (key,))
                db.execute('''UPDATE media SET size=?,mtime_ns=?,duration_us=?,time_base=?,
                              model=?,error=? WHERE path=?''',
                           (size, stamp, duration, base, model, error, key))
                if duration:
                    db.executemany('INSERT INTO windows VALUES (?,?,?)',
                                   ((key, t, min(t+WINDOW_US, duration))
                                    for t in range(0, duration, WINDOW_US)))
    return stats


# ---------- M1b 分析表：不改变既有 media / windows 表结构，保证旧测试与旧索引兼容 ----------

ANALYSIS_SCHEMA = """
CREATE TABLE IF NOT EXISTS window_analysis(
  relpath TEXT NOT NULL, start_us INTEGER NOT NULL, end_us INTEGER NOT NULL,
  analysis_version TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','selected','review','rejected','failed')),
  flags_json TEXT NOT NULL, score REAL, group_id TEXT, reason TEXT NOT NULL,
  features_json TEXT NOT NULL,
  PRIMARY KEY(relpath,start_us,end_us,analysis_version)
);
CREATE INDEX IF NOT EXISTS idx_analysis_lookup
  ON window_analysis(analysis_version,status,relpath,start_us);
CREATE TABLE IF NOT EXISTS analysis_progress(
  relpath TEXT NOT NULL, stage TEXT NOT NULL, config_hash TEXT NOT NULL,
  completed_until_us INTEGER NOT NULL DEFAULT 0, error TEXT, fingerprint TEXT,
  PRIMARY KEY(relpath,stage,config_hash)
);
"""


def asset_id(relpath: str) -> str:
    """活动内稳定的字符串素材 ID；同名不同盘由 relpath 区分。"""
    return 'a' + hashlib.sha256(relpath.encode('utf-8')).hexdigest()[:12]


def file_fingerprint(path: Path) -> str:
    """大小 + 修改时间 + 首尾 64KB 摘要，用于识别缓存失效与重定位。"""
    st = path.stat()
    h = hashlib.sha256()
    h.update(str(st.st_size).encode('ascii'))
    h.update(str(st.st_mtime_ns).encode('ascii'))
    with path.open('rb') as f:
        h.update(f.read(65536))
        if st.st_size > 65536:
            f.seek(-65536, 2)
            h.update(f.read(65536))
    return h.hexdigest()[:24]


def init_analysis(db):
    db.execute('PRAGMA foreign_keys = ON')
    db.executescript(ANALYSIS_SCHEMA)


def get_media(db) -> list[dict]:
    rows = db.execute('''SELECT path,size,mtime_ns,duration_us,time_base,model,error,present
                         FROM media WHERE present=1 AND duration_us>0 ORDER BY path''').fetchall()
    return [dict(zip(('relpath', 'size', 'mtime_ns', 'duration_us', 'time_base',
                      'model', 'error', 'present'), row)) for row in rows]


def get_failed_media(db) -> list[dict]:
    rows = db.execute('''SELECT path,error FROM media WHERE present=1 AND error IS NOT NULL
                         ORDER BY path''').fetchall()
    return [{'relpath': r[0], 'error': r[1]} for r in rows]


def get_progress(db, relpath: str, config_hash: str, stage: str = 'analyze') -> dict | None:
    row = db.execute('''SELECT completed_until_us,error,fingerprint FROM analysis_progress
                        WHERE relpath=? AND stage=? AND config_hash=?''',
                     (relpath, stage, config_hash)).fetchone()
    if row is None:
        return None
    return {'completed_until_us': row[0], 'error': row[1], 'fingerprint': row[2]}


def save_batch(db, relpath: str, config_hash: str, rows: list[dict],
               completed_until_us: int, fingerprint: str, error: str | None = None):
    """窗口结果与进度在同一事务内落库，进度只越过已落库的连续范围。"""
    with db:
        db.executemany('''INSERT INTO window_analysis(
            relpath,start_us,end_us,analysis_version,status,flags_json,score,group_id,reason,features_json)
            VALUES(:relpath,:start_us,:end_us,:analysis_version,:status,:flags_json,:score,
                   :group_id,:reason,:features_json)
            ON CONFLICT(relpath,start_us,end_us,analysis_version) DO UPDATE SET
              status=excluded.status, flags_json=excluded.flags_json, score=excluded.score,
              group_id=excluded.group_id, reason=excluded.reason,
              features_json=excluded.features_json''', rows)
        db.execute('''INSERT INTO analysis_progress(
            relpath,stage,config_hash,completed_until_us,error,fingerprint)
            VALUES(?,'analyze',?,?,?,?)
            ON CONFLICT(relpath,stage,config_hash) DO UPDATE SET
              completed_until_us=excluded.completed_until_us, error=excluded.error,
              fingerprint=excluded.fingerprint''',
                   (relpath, config_hash, completed_until_us, error, fingerprint))


def get_analysis_rows(db, analysis_version: str, relpath: str | None = None) -> list[dict]:
    sql = '''SELECT relpath,start_us,end_us,analysis_version,status,flags_json,score,
                    group_id,reason,features_json FROM window_analysis
             WHERE analysis_version=?'''
    args: list = [analysis_version]
    if relpath is not None:
        sql += ' AND relpath=?'
        args.append(relpath)
    sql += ' ORDER BY relpath,start_us'
    cols = ('relpath', 'start_us', 'end_us', 'analysis_version', 'status', 'flags_json',
            'score', 'group_id', 'reason', 'features_json')
    return [dict(zip(cols, row)) for row in db.execute(sql, args).fetchall()]


def delete_analysis_rows(db, relpath: str, analysis_version: str):
    with db:
        db.execute('DELETE FROM window_analysis WHERE relpath=? AND analysis_version=?',
                   (relpath, analysis_version))


def project_root(work: Path) -> Path:
    with closing(sqlite3.connect(work / 'catalog.sqlite')) as db:
        return Path(db.execute('SELECT root FROM project LIMIT 1').fetchone()[0]).resolve()
