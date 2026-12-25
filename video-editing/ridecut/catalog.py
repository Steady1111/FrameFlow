"""素材索引与分析结果的唯一 SQLite 访问入口。

四张核心业务表：roots / assets / windows / progress。
所有时间使用整数微秒、左闭右开。一个事务覆盖一个文件或一批窗口。
旧版 project / media / windows / window_analysis / analysis_progress 库会自动备份并迁移。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

VIDEO = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.mts', '.m2ts', '.webm'}
WINDOW_US = 3_000_000
SCHEMA_VERSION = 2
CATALOG_NAME = 'catalog.sqlite'


def make_root_id(path: Path | str) -> str:
    return 'r' + hashlib.sha256(str(path).encode('utf-8')).hexdigest()[:12]


def asset_id(root_id: str, relpath: str) -> str:
    """稳定素材 ID：由根目录 ID 与相对路径共同决定，支持多根与同名文件。"""
    return 'a' + hashlib.sha256(f'{root_id}|{relpath}'.encode('utf-8')).hexdigest()[:12]


def window_id(aid: str, start_us: int, version: str) -> str:
    return 'w' + hashlib.sha256(f'{aid}|{start_us}|{version}'.encode('utf-8')).hexdigest()[:12]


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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS meta(
         key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS roots(
         root_id TEXT PRIMARY KEY,
         path TEXT NOT NULL UNIQUE,
         label TEXT,
         added_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS assets(
         asset_id TEXT PRIMARY KEY,
         root_id TEXT NOT NULL REFERENCES roots(root_id) ON DELETE CASCADE,
         relpath TEXT NOT NULL,
         bytes INTEGER, mtime_ns INTEGER, device TEXT, captured_at INTEGER,
         duration_us INTEGER, time_base TEXT, model TEXT, fingerprint TEXT,
         error TEXT, present INTEGER NOT NULL DEFAULT 1,
         UNIQUE(root_id, relpath))""",
    """CREATE TABLE IF NOT EXISTS windows(
         window_id TEXT PRIMARY KEY,
         asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
         root_id TEXT NOT NULL,
         relpath TEXT NOT NULL,
         start_us INTEGER NOT NULL, end_us INTEGER NOT NULL,
         analysis_version TEXT NOT NULL,
         status TEXT NOT NULL DEFAULT 'pending'
           CHECK(status IN ('pending','selected','review','rejected','failed')),
         flags_json TEXT NOT NULL DEFAULT '[]',
         score REAL, group_id TEXT, reason TEXT NOT NULL DEFAULT '',
         features_json TEXT NOT NULL DEFAULT '{}',
         UNIQUE(asset_id, start_us, end_us, analysis_version))""",
    """CREATE TABLE IF NOT EXISTS progress(
         asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
         stage TEXT NOT NULL, config_hash TEXT NOT NULL,
         completed_until_us INTEGER NOT NULL DEFAULT 0,
         error TEXT, fingerprint TEXT, updated_at TEXT,
         PRIMARY KEY(asset_id, stage, config_hash))""",
    "CREATE INDEX IF NOT EXISTS idx_assets_root ON assets(root_id, present)",
    "CREATE INDEX IF NOT EXISTS idx_windows_lookup ON windows(analysis_version, status, asset_id, start_us)",
    "CREATE INDEX IF NOT EXISTS idx_windows_rel ON windows(relpath, start_us)",
)


def _tables(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def init_analysis(db) -> None:
    """确保四表结构存在（幂等），并标记 schema 版本。"""
    db.execute('PRAGMA foreign_keys = ON')
    for sql in SCHEMA_STATEMENTS:
        db.execute(sql)
    db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
    db.commit()


def schema_info(db) -> dict:
    tables = _tables(db)
    version = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return {
        'version': int(version[0]) if version else (1 if 'project' in tables else 0),
        'tables': sorted(tables),
        'legacy': 'project' in tables or 'window_analysis' in tables,
    }


def migrate_legacy(db, work: Path) -> dict:
    """旧库备份后迁移到四表；任何异常自动回滚并恢复备份。

    旧表：project / media / windows / window_analysis / analysis_progress。
    """
    backup_dir = work / 'runs' / 'migrations'
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d%H%M%S')
    backup = backup_dir / f'backup-{stamp}.sqlite'
    shutil.copy2(work / CATALOG_NAME, backup)
    try:
        old_roots = db.execute('SELECT root FROM project').fetchall()
        old_media = db.execute(
            'SELECT path,size,mtime_ns,duration_us,time_base,model,error,present FROM media'
        ).fetchall()
        old_windows = db.execute('SELECT path,start_us,end_us FROM windows').fetchall()
        tables = _tables(db)
        old_analysis = db.execute(
            '''SELECT relpath,start_us,end_us,analysis_version,status,flags_json,score,
                      group_id,reason,features_json FROM window_analysis'''
        ).fetchall() if 'window_analysis' in tables else []
        old_progress = db.execute(
            '''SELECT relpath,stage,config_hash,completed_until_us,error,fingerprint
               FROM analysis_progress'''
        ).fetchall() if 'analysis_progress' in tables else []
        with db:
            if 'windows' in _tables(db):
                db.execute('ALTER TABLE windows RENAME TO windows_old')
            for sql in SCHEMA_STATEMENTS:
                db.execute(sql)
            root_map: dict[str, str] = {}
            for (raw_root,) in old_roots:
                resolved = str(Path(raw_root).resolve())
                rid = make_root_id(resolved)
                root_map[raw_root] = rid
                db.execute('INSERT OR IGNORE INTO roots(root_id,path,label,added_at) VALUES(?,?,?,?)',
                           (rid, resolved, None, _now()))
            if not root_map:
                rid = make_root_id(work)
                root_map[''] = rid
                db.execute('INSERT OR IGNORE INTO roots(root_id,path,label,added_at) VALUES(?,?,?,?)',
                           (rid, str(work.resolve()), None, _now()))
            primary_rid = next(iter(root_map.values()))
            aid_map: dict[str, str] = {}
            for relpath, size, mtime_ns, duration_us, time_base, model, error, present in old_media:
                rid = next((r for raw, r in root_map.items() if raw and relpath.startswith(raw + '/')),
                           primary_rid)
                aid = asset_id(rid, relpath)
                aid_map[relpath] = aid
                db.execute('''INSERT OR REPLACE INTO assets(
                    asset_id,root_id,relpath,bytes,mtime_ns,duration_us,time_base,model,error,present)
                    VALUES(?,?,?,?,?,?,?,?,?,?)''',
                           (aid, rid, relpath, size, mtime_ns, duration_us, time_base, model, error, present))
            for relpath, start_us, end_us, version, status, flags, score, gid, reason, features in old_analysis:
                aid = aid_map.get(relpath)
                if aid is None:
                    continue
                row = db.execute('SELECT root_id FROM assets WHERE asset_id=?', (aid,)).fetchone()
                db.execute('''INSERT OR REPLACE INTO windows(
                    window_id,asset_id,root_id,relpath,start_us,end_us,analysis_version,
                    status,flags_json,score,group_id,reason,features_json)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                           (window_id(aid, start_us, version), aid, row[0], relpath, start_us, end_us,
                            version, status, flags, score, gid, reason, features))
            # 补齐只有基础窗口、没有分析结果的行
            for relpath, start_us, end_us in old_windows:
                aid = aid_map.get(relpath)
                if aid is None:
                    continue
                row = db.execute('SELECT root_id FROM assets WHERE asset_id=?', (aid,)).fetchone()
                db.execute('''INSERT OR IGNORE INTO windows(
                    window_id,asset_id,root_id,relpath,start_us,end_us,analysis_version,
                    status,flags_json,reason,features_json)
                    VALUES(?,?,?,?,?,?,?,'pending','[]','','{}')''',
                           (window_id(aid, start_us, 'a1'), aid, row[0], relpath, start_us, end_us, 'a1'))
            for relpath, stage, cfg_hash, until, error, fp in old_progress:
                aid = aid_map.get(relpath)
                if aid is None:
                    continue
                db.execute('''INSERT OR REPLACE INTO progress(
                    asset_id,stage,config_hash,completed_until_us,error,fingerprint,updated_at)
                    VALUES(?,?,?,?,?,?,?)''',
                           (aid, stage, cfg_hash, until, error, fp, _now()))
            for table in ('analysis_progress', 'window_analysis', 'windows_old', 'media', 'project'):
                if table in _tables(db):
                    db.execute(f'DROP TABLE IF EXISTS "{table}"')
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)",
                       (str(SCHEMA_VERSION),))
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('primary_root_id',?)",
                       (primary_rid,))
        # 完整性校验
        new_assets = db.execute('SELECT COUNT(*) FROM assets').fetchone()[0]
        new_analysis = db.execute("SELECT COUNT(*) FROM windows WHERE analysis_version='a1'").fetchone()[0]
        if new_assets < len(old_media) or new_analysis < len(old_analysis):
            raise ValueError('迁移后数据行数不足，已回滚')
        result = {'migrated': True, 'backup': str(backup), 'assets': new_assets,
                  'windows': new_analysis, 'schema_version': SCHEMA_VERSION}
    except Exception:
        db.rollback()
        db.close()
        shutil.copy2(backup, work / CATALOG_NAME)
        raise
    return result


def open_catalog(work: Path):
    """打开工作库；旧库自动备份迁移，新库自动建表。"""
    work = Path(work).resolve()
    db = sqlite3.connect(work / CATALOG_NAME)
    db.execute('PRAGMA foreign_keys = ON')
    tables = _tables(db)
    if 'project' in tables or ('window_analysis' in tables and 'roots' not in tables):
        migrate_legacy(db, work)
        db.close()
        db = sqlite3.connect(work / CATALOG_NAME)
        db.execute('PRAGMA foreign_keys = ON')
    init_analysis(db)
    return db


def list_roots(db) -> list[dict]:
    rows = db.execute('SELECT root_id,path,label,added_at FROM roots ORDER BY added_at,root_id').fetchall()
    return [dict(zip(('root_id', 'path', 'label', 'added_at'), r)) for r in rows]


def primary_root(db) -> Path:
    row = db.execute("SELECT value FROM meta WHERE key='primary_root_id'").fetchone()
    if row:
        found = db.execute('SELECT path FROM roots WHERE root_id=?', (row[0],)).fetchone()
        if found:
            return Path(found[0]).resolve()
    first = db.execute('SELECT path FROM roots ORDER BY added_at LIMIT 1').fetchone()
    if not first:
        raise ValueError('catalog.sqlite 中没有登记素材根目录，请先执行 ingest')
    return Path(first[0]).resolve()


def project_root(work: Path) -> Path:
    with closing(open_catalog(work)) as db:
        return primary_root(db)


def _new_root_id(db, resolved: str) -> str:
    # 换盘后旧路径可能被另一张存储卡复用。原 ID 始终属于已迁移的根。
    rid = make_root_id(resolved)
    suffix = 0
    while db.execute('SELECT 1 FROM roots WHERE root_id=?', (rid,)).fetchone():
        suffix += 1
        rid = make_root_id(f'{resolved}|{suffix}')
    return rid


def add_root(db, path: Path, label: str | None = None) -> str:
    resolved = str(Path(path).resolve())
    rid = _new_root_id(db, resolved)
    with db:
        db.execute('INSERT INTO roots(root_id,path,label,added_at) VALUES(?,?,?,?)',
                   (rid, resolved, label, _now()))
        db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('primary_root_id',?)", (rid,))
    return rid


def relocate_root(db, root_id: str, new_path: Path) -> dict:
    """移动硬盘换盘符后重定位：root_id 与 asset_id 保持不变，缓存得以延续。"""
    resolved = str(Path(new_path).resolve())
    if not Path(resolved).is_dir():
        raise ValueError(f'重定位目标不存在：{resolved}')
    row = db.execute('SELECT path FROM roots WHERE root_id=?', (root_id,)).fetchone()
    if not row:
        raise ValueError(f'未知根目录：{root_id}')
    target = Path(resolved)
    if any(rid != root_id and path == target for rid, path in get_roots_map(db).items()):
        raise ValueError('该目录已绑定其他素材根目录')
    # 全部在用素材通过校验后再修改绑定，避免同名文件被错误用于旧草稿。
    for relpath, expected in db.execute(
            'SELECT relpath,fingerprint FROM assets WHERE root_id=? AND present=1 AND duration_us>0',
            (root_id,)):
        if not expected:
            raise ValueError(f'缺少原片指纹，请先在原目录重新登记素材：{relpath}')
        file = (target / relpath).resolve()
        if not file.is_relative_to(target) or not file.is_file():
            raise ValueError(f'重定位目录缺少原片：{relpath}')
        if file_fingerprint(file) != expected:
            raise ValueError(f'重定位原片指纹不匹配：{relpath}')
    with db:
        db.execute('UPDATE roots SET path=? WHERE root_id=?', (resolved, root_id))
    return {'root_id': root_id, 'old_path': row[0], 'path': resolved}


def ingest(source: Path | list[Path], work: Path, resume=False) -> dict:
    """目录完整刷新，单个视频只登记自身并沿用所属目录的素材身份。"""
    sources = [source] if isinstance(source, (str, Path)) else list(source)
    if not sources:
        raise ValueError('请至少指定一个素材根目录')
    work = Path(work).resolve()
    inputs = []
    for source_path in sources:
        selected = Path(source_path).resolve()
        single = selected.is_file()
        if single and (selected.suffix.lower() not in VIDEO or selected.name.startswith('._')):
            raise ValueError('请选择支持的视频文件')
        root = selected.parent if single else selected
        if not root.is_dir() or work.is_relative_to(root) or (work.exists() and not work.is_dir()):
            raise ValueError('请选择有效的视频或素材文件夹，并将工作区放在素材目录外')
        inputs.append((root, selected if single else None))
    work.mkdir(parents=True, exist_ok=True)
    stats = dict(indexed=0, reused=0, failed=0)
    with closing(open_catalog(work)) as db:
        for src, single_file in inputs:
            paths = [single_file] if single_file else sorted(
                p for p in src.rglob('*') if p.suffix.lower() in VIDEO and p.is_file())
            if not paths:
                raise ValueError('未找到支持的视频，原索引保持不变')
            with db:
                rid = next((k for k, path in get_roots_map(db).items() if path == src), None)
                if rid is None:
                    rid = _new_root_id(db, str(src))
                    db.execute('INSERT INTO roots(root_id,path,label,added_at) VALUES(?,?,?,?)',
                               (rid, str(src), None, _now()))
                db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('primary_root_id',?)", (rid,))
                if single_file is None:
                    db.execute('UPDATE assets SET present=0 WHERE root_id=?', (rid,))
                    # 中断探测时，不能把尚未走到的已有素材误报为离线。
                    db.executemany('UPDATE assets SET present=1 WHERE root_id=? AND relpath=?',
                                   ((rid, p.relative_to(src).as_posix()) for p in paths))
            for path in paths:
                relpath = path.relative_to(src).as_posix()
                aid = asset_id(rid, relpath)
                with db:
                    db.execute('''INSERT INTO assets(asset_id,root_id,relpath,present)
                        VALUES(?,?,?,1)
                        ON CONFLICT(asset_id) DO UPDATE SET present=1''', (aid, rid, relpath))
                old = db.execute('SELECT duration_us,fingerprint,error FROM assets WHERE asset_id=?',
                                 (aid,)).fetchone()
                size = stamp = duration = base = model = fp = error = None
                try:
                    st = path.stat()
                    size, stamp = st.st_size, st.st_mtime_ns
                    fp = file_fingerprint(path)
                    if resume and old[0] and old[1] == fp and old[2] is None:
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
                    # 仅当素材内容/时长变化时清理分析与进度缓存； unchanged 时保留分析结果
                    if old[0] != duration or old[1] != fp:
                        db.execute('DELETE FROM windows WHERE asset_id=?', (aid,))
                        db.execute('DELETE FROM progress WHERE asset_id=?', (aid,))
                    db.execute('''UPDATE assets SET bytes=?,mtime_ns=?,duration_us=?,time_base=?,
                                  model=?,fingerprint=?,error=? WHERE asset_id=?''',
                               (size, stamp, duration, base, model, fp, error, aid))
                    if duration and not db.execute(
                            'SELECT 1 FROM windows WHERE asset_id=? LIMIT 1', (aid,)).fetchone():
                        version = db.execute(
                            "SELECT value FROM meta WHERE key='analysis_version'").fetchone()
                        ver = version[0] if version else 'a1'
                        db.executemany('''INSERT OR IGNORE INTO windows(
                            window_id,asset_id,root_id,relpath,start_us,end_us,analysis_version,status)
                            VALUES(?,?,?,?,?,?,?,'pending')''',
                                       [(window_id(aid, t, ver), aid, rid, relpath, t,
                                         min(t + WINDOW_US, duration), ver)
                                        for t in range(0, duration, WINDOW_US)])
    return stats


# ---------- 统一查询与写入（业务模块不直接写 SQL） ----------

ANALYSIS_COLUMNS = ('window_id', 'asset_id', 'root_id', 'relpath', 'start_us', 'end_us',
                    'analysis_version', 'status', 'flags_json', 'score', 'group_id',
                    'reason', 'features_json')


def get_roots_map(db) -> dict[str, Path]:
    return {r[0]: Path(r[1]).resolve() for r in db.execute('SELECT root_id,path FROM roots')}


def get_media(db) -> list[dict]:
    rows = db.execute('''SELECT asset_id,root_id,relpath,bytes,mtime_ns,duration_us,
                                time_base,model,fingerprint,error,present
                         FROM assets WHERE present=1 AND duration_us>0
                         ORDER BY root_id,relpath''').fetchall()
    cols = ('asset_id', 'root_id', 'relpath', 'bytes', 'mtime_ns', 'duration_us',
            'time_base', 'model', 'fingerprint', 'error', 'present')
    return [dict(zip(cols, r)) for r in rows]


def get_failed_media(db) -> list[dict]:
    rows = db.execute('''SELECT asset_id,root_id,relpath,error FROM assets
                         WHERE present=1 AND error IS NOT NULL ORDER BY relpath''').fetchall()
    return [dict(zip(('asset_id', 'root_id', 'relpath', 'error'), r)) for r in rows]


def get_progress(db, aid: str, config_hash: str, stage: str = 'analyze') -> dict | None:
    row = db.execute('''SELECT completed_until_us,error,fingerprint FROM progress
                        WHERE asset_id=? AND stage=? AND config_hash=?''',
                     (aid, stage, config_hash)).fetchone()
    if row is None:
        return None
    return {'completed_until_us': row[0], 'error': row[1], 'fingerprint': row[2]}


def save_batch(db, aid: str, config_hash: str, rows: list[dict],
               completed_until_us: int, fingerprint: str, error: str | None = None):
    """窗口结果与进度在同一事务内落库，进度只越过已落库的连续范围。"""
    with db:
        # windows 只保存当前配置的窗口。开始全新分析时，原子清除默认
        # 3 秒占位窗及过期检查点，避免切换窗长后重复主键或误命中旧配置。
        if (rows and rows[0]['start_us'] == 0) or (error and not completed_until_us):
            db.execute('DELETE FROM windows WHERE asset_id=?', (aid,))
            db.execute("DELETE FROM progress WHERE asset_id=? AND stage='analyze'", (aid,))
        if rows:
            db.executemany('''INSERT INTO windows(
                window_id,asset_id,root_id,relpath,start_us,end_us,analysis_version,
                status,flags_json,score,group_id,reason,features_json)
                VALUES(:window_id,:asset_id,:root_id,:relpath,:start_us,:end_us,:analysis_version,
                       :status,:flags_json,:score,:group_id,:reason,:features_json)
                ON CONFLICT(asset_id,start_us,end_us,analysis_version) DO UPDATE SET
                  status=excluded.status, flags_json=excluded.flags_json, score=excluded.score,
                  group_id=excluded.group_id, reason=excluded.reason,
                  features_json=excluded.features_json''', rows)
        db.execute('''INSERT INTO progress(
            asset_id,stage,config_hash,completed_until_us,error,fingerprint,updated_at)
            VALUES(?,'analyze',?,?,?,?,?)
            ON CONFLICT(asset_id,stage,config_hash) DO UPDATE SET
              completed_until_us=excluded.completed_until_us, error=excluded.error,
              fingerprint=excluded.fingerprint, updated_at=excluded.updated_at''',
                   (aid, config_hash, completed_until_us, error, fingerprint, _now()))


def get_analysis_rows(db, analysis_version: str, relpath: str | None = None) -> list[dict]:
    sql = (f'SELECT {",".join(ANALYSIS_COLUMNS)} FROM windows WHERE analysis_version=? '
           'AND asset_id IN (SELECT asset_id FROM assets WHERE present=1 AND duration_us>0 '
           'AND error IS NULL)')
    args: list = [analysis_version]
    if relpath is not None:
        sql += ' AND relpath=?'
        args.append(relpath)
    sql += ' ORDER BY root_id,relpath,start_us'
    return [dict(zip(ANALYSIS_COLUMNS, r)) for r in db.execute(sql, args).fetchall()]


def save_analysis_status(db, rows: list[dict]) -> None:
    with db:
        db.executemany('''UPDATE windows SET status=:status, flags_json=:flags_json,
            score=:score, group_id=:group_id, reason=:reason WHERE window_id=:window_id''', rows)


def delete_analysis_rows(db, aid: str, analysis_version: str):
    with db:
        db.execute('DELETE FROM windows WHERE asset_id=? AND analysis_version=?',
                   (aid, analysis_version))


def invalidate_asset(db, aid: str):
    """素材变化后清理分析与进度缓存，等待重新分析。"""
    with db:
        db.execute('DELETE FROM windows WHERE asset_id=?', (aid,))
        db.execute('DELETE FROM progress WHERE asset_id=?', (aid,))
