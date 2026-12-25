"""Single-user, loopback-only video studio. No external web dependencies."""
import csv
import hashlib
from contextlib import closing
import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


from .catalog import ingest, file_fingerprint
from .filmstrip import Original
from .legacy import scan
from .plan import resolve_plan
from .render import render_timeline

WEB = Path(__file__).parent / 'web'
DEFAULT = WEB.parents[1] / 'templates' / 'club.json'
WORK_ROOT = WEB.resolve().parents[2] / 'FrameFlowFiles' / 'FrameFlowWork'


def choose(kind):
    # Tk owns its process's main thread, also on macOS.
    script = """import tkinter as tk,sys
from tkinter import filedialog as d
root=tk.Tk()
root.withdraw()
root.attributes('-topmost', True)
fn={'dir':d.askdirectory,'file':d.askopenfilename,'out':d.asksaveasfilename}[sys.argv[1]]
print(fn(parent=root,**({'defaultextension':'.mp4'} if sys.argv[1]=='out' else {})))
"""
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', script, kind],
                            capture_output=True, encoding='utf8')
    if result.returncode:
        raise ValueError('系统选择器不可用，请粘贴本机完整路径')
    return result.stdout.strip()


def path(value):
    if not value.strip():
        raise ValueError('请先填写路径')
    return Path(value.strip().strip('"')).expanduser().resolve()


class Project:
    def __init__(self):
        self.files = {}
        self.originals = {}
        self.browse_files = {}
        self.thumbs = {}
        self.thumb_lock = threading.Semaphore(2)
        self.lock = threading.Lock()

    def expose(self, file):
        key = secrets.token_hex(16) + file.suffix
        self.files[key] = file
        return 'media/' + key

    def preview_response(self, file, mapping):
        return dict(preview=self.expose(file), revision=mapping['revision'],
                    segments=mapping['segments'], fps_num=mapping['fps_num'],
                    fps_den=mapping['fps_den'])

    def selects(self, data):
        from .pipeline import run_selects
        from .catalog import project_root
        work = path(data['work'])
        if data.get('source'):
            src = path(data['source'])
            stats = ingest(src, work, data.get('resume', True))
            if src.is_file() and stats['failed']:
                raise ValueError('无法读取所选视频，请检查原片或重新选择')
        config = path(data['config']) if data.get('config') else None
        if config and not config.is_file():
            raise ValueError('配置文件不存在')
        result = run_selects(work, config, data.get('force', False), data.get('verbose', False))
        review = work / 'review' / 'r001'
        folder = work / ('edit-' + secrets.token_hex(5))
        folder.mkdir()
        from .catalog import get_media, get_roots_map, open_catalog
        with closing(open_catalog(work)) as db:
            root = project_root(work)
            roots_map = get_roots_map(db)
            assets_by_id = {m['asset_id']: m for m in get_media(db)}
        index, meta = {}, {}
        with (review / 'review.csv').open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                start, end = int(row['start_us']), int(row['end_us'])
                if end <= start or row['status'] == 'failed':
                    continue
                key = str(len(index)+1)
                asset = assets_by_id.get(row.get('asset_id'), {})
                base = roots_map.get(asset.get('root_id'), root)
                file = (base / row['relpath']).resolve()
                if not file.is_relative_to(base.resolve()):
                    raise ValueError('原片路径超出素材目录')
                index[key] = [str(file), start / 1e6, (end-start) / 1e6]
                meta[key] = {k: row[k] for k in ('status', 'reason', 'relpath', 'score')}
                meta[key].update(asset_id=row.get('asset_id', ''),
                                 start_us=start, end_us=end)
        (folder / 'index.json').write_text(json.dumps(index), encoding='utf8')
        (folder / 'review.json').write_text(json.dumps(meta), encoding='utf8')
        return dict(self.open(folder, False), report=result['report'],
                    reel=self.expose(review / 'selects.mp4'), review=str(review))

    def register_thumb(self, folder, file, start, end, fingerprint):
        digest = hashlib.sha256(repr((file, fingerprint, start, end)).encode()).hexdigest()
        self.thumbs[digest] = (folder, str(file), (start + end)/2e6, start/1e6)
        return 'thumbnail/' + digest

    def thumbnail(self, key):
        folder, file, at, start = self.thumbs[key]
        target = folder / 'thumbs' / (key + '.jpg')
        with self.thumb_lock:
            if target.exists():
                return target.read_bytes()
            for point in (at, start):
                frame = subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(point),
                                        '-i',file,'-frames:v','1','-vf','scale=320:-2',
                                        '-f','image2pipe','-c:v','mjpeg','-threads','1','-'],
                                       capture_output=True)
                if frame.returncode == 0 and frame.stdout:
                    target.parent.mkdir(exist_ok=True)
                    tmp = target.with_suffix('.' + secrets.token_hex(6) + '.tmp')
                    tmp.write_bytes(frame.stdout)
                    tmp.replace(target)
                    return frame.stdout
            raise ValueError('缩略图生成失败')

    def browse(self, data):
        from .catalog import VIDEO
        src, work = path(data['source']), path(data['work'])
        if work.is_relative_to(src) or (work.exists() and not work.is_dir()):
            raise ValueError('请选择素材以外的工作目录')
        files = [src] if src.is_file() else sorted(src.rglob('*'))
        self.browse_files = {}
        for file in files:
            if file.suffix.lower() in VIDEO and file.is_file() and not file.name.startswith('._'):
                key = secrets.token_hex(12)
                self.browse_files[key] = (work, file)
        if not self.browse_files:
            raise ValueError('未找到可预览的视频')
        work.mkdir(parents=True, exist_ok=True)
        return dict(files=[dict(id=k, name=f.name if src.is_file() else str(f.relative_to(src)))
                           for k, (_, f) in self.browse_files.items()])

    def browse_file(self, key):
        from .catalog import probe
        if key not in self.browse_files:
            raise ValueError('请选择原片')
        work, file = self.browse_files[key]
        duration, _, _ = probe(file)
        url = self.expose(file)
        self.originals[url] = Original(file, work, key, duration, file_fingerprint(file))
        return dict(url=url)

    def original_windows(self, cmd, data):
        original = self.originals.get(data.get('url'))
        if original is None:
            raise ValueError('原片会话已失效，请重新打开草稿')
        original.verify()
        fp = original.fingerprint or file_fingerprint(original.file)
        if cmd == 'original_proxy':
            index = data['index']
            key = hashlib.sha256(repr((fp,original.asset_id,index)).encode()).hexdigest()
            return dict(url=self.expose(original.proxy(index, key)))
        result = original.nearby(data['at_us'])
        for item in result['items']:
            item['thumb'] = self.register_thumb(original.work, original.file,
                                                 item['start_us'], item['end_us'], fp)
        return result

    def open(self, folder, ref):
        index = json.loads((folder / 'index.json').read_text(encoding='utf-8-sig'))
        if not index:
            raise ValueError('候选列表为空')
        boards = {f.stem: self.expose(f) for f in sorted(folder.glob('board_*.jpg'))}
        meta_file = folder / 'review.json'
        meta = json.loads(meta_file.read_text(encoding='utf8')) if meta_file.exists() else {}
        items = []
        for k, (source, start, length) in index.items():
            i = int(k) - 1
            items.append(dict(id=k, name=Path(source).name, start=start, length=length,
                              row=i % 6, board=boards.get(f'board_{i//6+1:04}')))
            if k in meta:
                item = items[-1]
                item.update({key:meta[k][key] for key in
                             ('status','reason','relpath','score','asset_id','start_us','end_us')
                             if key in meta[k]})
                digest = hashlib.sha256(str((folder,k,source,start,length)).encode()).hexdigest()
                self.thumbs[digest] = (folder, source, start + length/2, start)
                item['thumb'] = 'thumbnail/' + digest
        if ref:
            self.ref_index, self.ref_folder = index, folder
        else:
            self.index, self.folder = index, folder
        return dict(items=items, folder=str(folder), boards=list(boards.values()))

    def execute(self, cmd, data):
        if cmd == 'new_work':
            base = WORK_ROOT.resolve()
            if data.get('source'):
                src = path(data['source'])
                if not src.exists():
                    raise ValueError('素材已离线，请重新选择视频或文件夹')
                if base.is_relative_to(src.parent if src.is_file() else src):
                    raise ValueError('默认工作目录位于素材目录内，请另选素材以外的工作目录')
            work = base / (datetime.now().strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(5))
            work.mkdir(parents=True)
            return dict(work=str(work))
        from .__main__ import brief
        from .ffenv import apply as apply_env, environment_report, save_tools
        if cmd == 'env':
            return environment_report()
        if cmd == 'set_tools':
            return save_tools(data.get('ffmpeg'), data.get('ffprobe'))
        if cmd in ('original_windows', 'original_proxy'):
            return self.original_windows(cmd, data)
        apply_env()
        if cmd == 'browse':
            return self.browse(data)
        if cmd == 'browse_file':
            return self.browse_file(data['id'])
        if cmd == 'roots':
            from .catalog import list_roots, open_catalog
            with closing(open_catalog(path(data['work']))) as db:
                return dict(roots=list_roots(db))
        if cmd == 'relocate':
            from .catalog import open_catalog, relocate_root
            with closing(open_catalog(path(data['work']))) as db:
                return relocate_root(db, data['root_id'], path(data['path']))
        if cmd == 'preview_draft':
            from .pipeline import preview_draft
            work = path(data.get('work') or '')
            return self.preview_response(*preview_draft(work, data.get('revision')))
        if cmd == 'rough':
            from .pipeline import run_rough
            prof = {}
            if data.get('size'):
                prof['size'] = [int(x) for x in data['size']]
            if data.get('fps'):
                prof['fps_num'], prof['fps_den'] = int(data['fps']), 1
            result = run_rough(path(data['work']),
                               config_path=path(data['config']) if data.get('config') else None,
                               target_seconds=data.get('target_seconds'),
                               template_path=path(data['template']) if data.get('template') else None,
                               profile=prof or None)
            playback = self.preview_response(Path(result['report']['preview']), result['preview'])
            return dict(draft=result['draft'], report=result['report'], **playback)
        if cmd == 'draft':
            from .catalog import get_media, get_roots_map, open_catalog
            from .draft_store import load_draft
            work = path(data['work'])
            draft = load_draft(work)
            if draft is None:
                return dict(draft=None, items=[])
            with closing(open_catalog(work)) as db:
                assets = {m['asset_id']: m for m in get_media(db)}
                roots = get_roots_map(db)
            items, urls = [], {}
            for c in draft['clips']:
                a = assets.get(c['asset_id'], {})
                base = roots.get(a.get('root_id'))
                src_file = (base / a['relpath']) if base and a.get('relpath') else None
                aid = c['asset_id']
                if aid not in urls and src_file and src_file.is_file():
                    url = self.expose(src_file)
                    urls[aid] = url
                    self.originals[url] = Original(src_file, work, aid, a['duration_us'], a['fingerprint'])
                thumb = self.register_thumb(work, src_file, c['in_us'], c['out_us'],
                                            a.get('fingerprint')) if aid in urls else ''
                items.append(dict(thumb=thumb, clip_id=c['clip_id'], asset_id=c['asset_id'],
                                  relpath=a.get('relpath', ''),
                                  source=str(src_file) if src_file else '',
                                  url=urls.get(aid, ''),
                                  in_us=c['in_us'], out_us=c['out_us'],
                                  locked=c['locked'], section=c.get('section', ''),
                                  reason=c.get('reason', '')))
            return dict(draft=draft, items=items)
        if cmd == 'edit':
            from .draft_store import edit_draft
            work = path(data['work'])
            params = {k: v for k, v in data.items()
                      if k in ('clip_id', 'asset_id', 'in_us', 'out_us', 'before', 'after', 'reason')}
            updated = edit_draft(work, data['operation'], data.get('revision'), params)
            return dict(draft=updated, revision=updated['revision'])
        if cmd in ('undo', 'redo'):
            from .draft_store import redo as do_redo, undo as do_undo
            updated = (do_undo if cmd == 'undo' else do_redo)(
                path(data['work']), data.get('revision'))
            return dict(draft=updated, revision=updated['revision'])
        if cmd == 'quickfind':
            from .quickfind import nearby_candidates
            return nearby_candidates(path(data['work']), int(data.get('at_us', 0)))
        if cmd == 'export_draft':
            from .pipeline import run_export
            result = run_export(path(data['work']), path(data['output']),
                                expected_revision=data.get('revision'),
                                fps=data.get('fps'), size=data.get('size'),
                                audio_mode=data.get('audio', 'keep'),
                                vcodec=data.get('codec', 'auto'))
            return dict(report=result['report'],
                        url=self.expose(Path(result['report']['output'])))
        if cmd == 'selects':
            return self.selects(data)
        if cmd == 'choose':
            return dict(path=choose(data['kind']))
        if cmd == 'open':
            return self.open(path(data['folder']), data.get('ref'))
        if cmd in ('ingest', 'scan', 'reference'):
            src, root = path(data['source']), path(data['work'])
            if root.is_relative_to(src):
                raise ValueError('工作目录必须位于素材目录之外')
            if cmd == 'ingest':
                return ingest(src, root, data.get('resume', True))
            folder = root / (cmd + '-' + secrets.token_hex(5))
            scan(src, folder, 1 if cmd == 'reference' else float(data['step']))
            return self.open(folder, cmd == 'reference')
        ref = cmd == "clip" and data.get("ref")
        index, folder = (self.ref_index, self.ref_folder) if ref else (getattr(self, "index", None), getattr(self, "folder", None))
        if not index or data.get("folder") != str(folder):
            raise ValueError('项目已切换，请重新打开候选目录')
        if cmd == 'brief':
            template = path(data['template']) if data.get('template') else DEFAULT
            brief(self.folder, template, data['request'])
            return dict(prompt=(self.folder / 'prompt.txt').read_text(encoding='utf8'))
        size, shots = resolve_plan(index, data['plan'])
        if cmd == 'validate':
            return dict(duration=sum(s.duration for s in shots))
        music = path(data['music']) if data.get('music') else None
        fps = int(data.get('fps',30)) if cmd == 'render' else 30
        audio = data.get('audio','keep')
        codec = data.get('codec','libx264') if cmd == 'render' else 'libx264'
        if fps not in (30,60) or codec not in ('libx264','h264_nvenc'):
            raise ValueError('导出参数无效')
        if cmd == 'render':
            out = path(data['output'])
            if out.suffix.lower() != '.mp4':
                raise ValueError('请指定 .mp4 输出文件')
            if out.exists() or out.with_name(out.stem + "_map.json").exists():
                raise ValueError('成片已存在，请修改文件名')
        elif cmd in ('clip', 'preview'):
            cache = folder / 'preview'
            cache.mkdir(exist_ok=True)
            size = (768, 432) if size[0] > size[1] else (432, 768)
            if cmd == 'clip':
                music = None
                size = (768, 432)
            key = repr((shots, size, audio, music, [s.source.stat().st_mtime_ns for s in shots],
                        music.stat().st_mtime_ns if music else None))
            out = cache / (hashlib.sha256(key.encode()).hexdigest() + '.mp4')
            if out.exists():
                return dict(url=self.expose(out))
        else:
            raise ValueError('未知操作')
        render_timeline(shots, dict(size=list(size), fps_num=fps, fps_den=1), out,
                        audio_mode=audio, music=music, vcodec=codec,
                        preset='p4' if codec=='h264_nvenc' else 'veryfast')
        return dict(url=self.expose(out), output=str(out))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep local session URLs out of logs.

    def route(self):
        route = urlsplit(self.path).path
        if self.headers.get('Host') != self.server.host or not route.startswith(self.server.prefix):
            raise ValueError('无效会话')
        return route[len(self.server.prefix):]

    def respond(self, body, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def do_POST(self):
        try:
            cmd = self.route()
            if self.headers.get('Origin') != 'http://' + self.server.host or self.headers.get('X-Studio') != '1':
                raise ValueError('拒绝跨站请求')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 8 * 1024**2:
                raise ValueError('请求大小异常')
            data = json.loads(self.rfile.read(length))
            with self.server.project.lock:
                result = self.server.project.execute(cmd, data)
        except (Exception, SystemExit) as exc:
            message = str(exc)
            if isinstance(exc, subprocess.CalledProcessError):
                message = '视频处理失败，请检查 FFmpeg、源文件、编码和磁盘空间'
            result = dict(error=message or '操作失败，请检查输入')
        self.respond(json.dumps(result).encode(), 'application/json')

    def do_GET(self):
        try:
            if urlsplit(self.path).path == '/favicon.ico':
                return self.respond(b'', 'image/x-icon')
            name = self.route() or 'index.html'
            if name == 'favicon.ico':
                return self.respond(b'', 'image/x-icon')
            types = {'index.html': 'text/html; charset=utf-8', 'ui.js': 'text/javascript',
                     'studio.css': 'text/css', 'road.svg': 'image/svg+xml'}
            if name in types:
                return self.respond((WEB / name).read_bytes(), types[name])
            if name.startswith('thumbnail/'):
                return self.respond(self.server.project.thumbnail(name[10:]), 'image/jpeg')
            if not name.startswith('media/'):
                raise ValueError()
            file = self.server.project.files[name[6:]]
            if file.suffix == '.jpg':
                return self.respond(file.read_bytes(), 'image/jpeg')
            self.video(file)
        except (KeyError, ValueError, FileNotFoundError):
            self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def video(self, file):
        total = file.stat().st_size
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        first = int(match[1]) if match else 0
        last = min(total-1, int(match[2])) if match and match[2] else total-1
        if first > last:
            return self.send_error(416)
        self.send_response(206 if match else 200)
        if match:
            self.send_header('Content-Range', f'bytes {first}-{last}/{total}')
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(last-first+1))
        self.end_headers()
        with file.open('rb') as stream:
            stream.seek(first)
            left = last-first+1
            while left:
                part = stream.read(min(left, 256*1024))
                if not part:
                    break
                self.wfile.write(part)
                left -= len(part)


def server(port=8765):
    http = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    http.daemon_threads = True
    http.host = f'127.0.0.1:{http.server_port}'
    http.prefix = '/' + secrets.token_urlsafe(24) + '/'
    http.project = Project()
    orig_close = http.server_close

    def close_all():
        from .common import close_logging
        close_logging()
        orig_close()
    http.server_close = close_all
    return http


def main():
    from .ffenv import apply as apply_env
    report = apply_env()
    if not report['ok']:
        print('环境自检失败：' + report['hint'], flush=True)
    else:
        print('环境自检：' + (report['ffmpeg_version'] or ''), flush=True)
    with server() as http:
        url = 'http://' + http.host + http.prefix
        print('FrameFlow  ' + url, flush=True)
        webbrowser.open(url)
        http.serve_forever()


if __name__ == '__main__':
    main()
