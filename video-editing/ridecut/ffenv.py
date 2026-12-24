"""FFmpeg / ffprobe 环境检测与手动指定，不硬编码任何本机私有路径。"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .common import DependencyError

CONFIG_FILE = 'config.json'


def _candidate(name: str, config: dict | None = None, work: Path | None = None) -> str | None:
    cfg = (config or {}).get('tools', {})
    explicit = cfg.get(name) or os.getenv('RIDECUT_' + name.upper())
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return str(p.resolve())
        raise DependencyError(f'配置的 {name} 不存在：{explicit}')
    found = shutil.which(name)
    if found:
        return found
    # 仅检查项目内与常见相对位置，不绑定特定机器绝对路径
    roots = [work] if work else []
    roots += [Path.cwd(), Path(__file__).resolve().parents[2]]
    for base in roots:
        if base is None:
            continue
        for rel in ('ffmpeg/bin', 'bin', 'tools/ffmpeg/bin'):
            p = base / rel / (name + ('.exe' if os.name == 'nt' else ''))
            if p.is_file():
                return str(p.resolve())
    return None


def _version(binary: str) -> str:
    try:
        out = subprocess.run([binary, '-version'], capture_output=True, text=True, timeout=8)
        return out.stdout.splitlines()[0].strip() if out.stdout else '未知版本'
    except (OSError, subprocess.SubprocessError):
        return '未知版本'


def environment_report(config: dict | None = None, work: Path | None = None) -> dict:
    ffmpeg = _candidate('ffmpeg', config, work)
    ffprobe = _candidate('ffprobe', config, work)
    missing = [n for n, v in (('ffmpeg', ffmpeg), ('ffprobe', ffprobe)) if not v]
    report = {
        'ok': not missing,
        'ffmpeg': ffmpeg,
        'ffprobe': ffprobe,
        'ffmpeg_version': _version(ffmpeg) if ffmpeg else None,
        'ffprobe_version': _version(ffprobe) if ffprobe else None,
        'missing': missing,
        'hint': '未找到 FFmpeg/ffprobe，请安装后加入 PATH，或在 config.json 的 tools 字段指定可执行文件路径',
    }
    if ffmpeg:
        try:
            enc = subprocess.run([ffmpeg, '-hide_banner', '-encoders'],
                                 capture_output=True, text=True, timeout=10).stdout
            hw = subprocess.run([ffmpeg, '-hide_banner', '-hwaccels'],
                                capture_output=True, text=True, timeout=10).stdout
            report['encoders'] = {k: k in enc for k in ('libx264', 'libx265', 'h264_nvenc')}
            report['hwaccels'] = [line.strip() for line in hw.splitlines()[1:] if line.strip()]
        except (OSError, subprocess.SubprocessError):
            pass
    return report


def apply(config: dict | None = None, work: Path | None = None) -> dict:
    """将检测到的工具目录临时前置到当前进程 PATH，让所有 FFmpeg 封装统一生效。"""
    report = environment_report(config, work)
    if not report['ok']:
        return report
    dirs = []
    for key in ('ffmpeg', 'ffprobe'):
        d = str(Path(report[key]).parent)
        if d not in dirs:
            dirs.append(d)
    cur = os.environ.get('PATH', '')
    os.environ['PATH'] = os.pathsep.join(dirs + [p for p in cur.split(os.pathsep) if p])
    return report


def require_dependencies(config: dict | None = None, work: Path | None = None) -> dict:
    report = environment_report(config, work)
    if not report['ok']:
        raise DependencyError(report['hint'])
    return report
