import argparse
import json
import sqlite3
import subprocess
from pathlib import Path

from .catalog import ingest
from .common import (EXIT_DEPENDENCY, EXIT_INVALID, EXIT_PARTIAL,
                     DependencyError, FrameFlowError)
from .config import load_config
from .ffenv import apply as apply_env, environment_report
from .legacy import scan
from .pipeline import run_all, run_rough, run_selects
from .plan import resolve_plan
from .render import render

DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / 'templates' / 'club.json'


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as error:
        raise ValueError(f'{path} JSON 格式错误，第 {error.lineno} 行第 {error.colno} 列') from error


def brief(work, template, request):
    t = read(template)
    idx = read(work / 'index.json')
    example = {'size': t.get('size', [1080, 1920]),
               'clips': [{'id': 1, 'offset': 0, 'duration': 2}]}
    lengths = {key: entry[2] for key, entry in idx.items()}
    prompt = (
        '根据原片编号预览图选择镜头，参考片仅用于分析风格。不要猜测帧间动作。'
        f'仅返回 JSON，格式 {json.dumps(example)}。'
        'offset 是候选内起点秒数，须非负。duration 为正秒数，二者之和不得超过候选长度。'
        '镜头顺序即成片顺序。\n'
        f'模板：{json.dumps(t, ensure_ascii=False)}\n用户要求：{request}\n'
        f'候选长度：{json.dumps(lengths)}'
    )
    (work / 'prompt.txt').write_text(prompt, encoding='utf8')


def main():
    parser = argparse.ArgumentParser(prog='python -m ridecut')
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name in ('scan', 'reference'):
        command = sub.add_parser(name)
        command.add_argument('source', type=Path)
        command.add_argument('work', type=Path)
        command.set_defaults(step=1)
        if name == 'scan':
            command.add_argument('--step', type=float, default=3)
    command = sub.add_parser('brief')
    command.add_argument('work', type=Path)
    command.add_argument('--template', type=Path, default=DEFAULT_TEMPLATE)
    command.add_argument('--request', default='')
    for name in ('validate', 'render'):
        command = sub.add_parser(name)
        command.add_argument('work', type=Path)
        command.add_argument('plan', type=Path)
        if name == 'render':
            command.add_argument('output', type=Path)
            command.add_argument('--music', type=Path)
    command = sub.add_parser('ingest')
    command.add_argument('source', type=Path)
    command.add_argument('work', type=Path)
    command.add_argument('--resume', action='store_true')
    command = sub.add_parser('selects', help='M1b 自动拉片，输出审片串片、映射、复核表与报告')
    command.add_argument('work', type=Path)
    command.add_argument('--config', type=Path, help='可选配置文件，默认读取工作目录 config.json')
    command.add_argument('--force', action='store_true', help='忽略分析缓存，重新解码全部素材')
    command.add_argument('--verbose', action='store_true')
    command = sub.add_parser('rough', help='M2 三段式自动粗剪与预览')
    command.add_argument('work', type=Path)
    command.add_argument('--target-seconds', type=float)
    command.add_argument('--template', type=Path)
    command.add_argument('--no-preview', action='store_true')
    command.add_argument('--verbose', action='store_true')
    command = sub.add_parser('run', help='串联环境检查、索引、分析、精选与自动粗剪')
    command.add_argument('source', type=Path)
    command.add_argument('work', type=Path)
    command.add_argument('--resume', action='store_true')
    command.add_argument('--force', action='store_true')
    command.add_argument('--target-seconds', type=float)
    command.add_argument('--verbose', action='store_true')
    sub.add_parser('env', help='检查 FFmpeg / ffprobe 环境与编码能力')
    args = parser.parse_args()
    try:
        work = getattr(args, 'work', None)
        cfg = None
        if work is not None:
            try:
                cfg = load_config(Path(work))
            except ValueError:
                cfg = None
        report = apply_env(cfg, Path(work) if work else None)
        if args.cmd == 'env':
            print(json.dumps(report, ensure_ascii=False, indent=2))
            if not report['ok']:
                parser.exit(EXIT_DEPENDENCY, report['hint'] + '\n')
            return
        if not report['ok']:
            raise DependencyError(report['hint'])
        if args.cmd == 'ingest':
            counts = ingest(args.source, args.work, args.resume)
            print(json.dumps(counts))
            if counts['failed']:
                parser.exit(EXIT_PARTIAL, '部分素材探测失败，详见 catalog.sqlite 的 media.error\n')
        elif args.cmd == 'selects':
            result = run_selects(args.work, config_path=args.config,
                                 force=args.force, verbose=args.verbose)
            print(json.dumps(result['report'], ensure_ascii=False))
            if result['report']['failed_assets'] or result['report']['ingest_failed_assets']:
                parser.exit(EXIT_PARTIAL, '部分素材分析失败，详见 analysis_report.json\n')
        elif args.cmd == 'rough':
            result = run_rough(args.work, config_path=args.config if hasattr(args, 'config') else None,
                               target_seconds=args.target_seconds, template_path=args.template,
                               preview=not args.no_preview, verbose=args.verbose)
            print(json.dumps(result['report'], ensure_ascii=False))
        elif args.cmd == 'run':
            result = run_all(args.source, args.work, resume=args.resume,
                             force=args.force, verbose=args.verbose,
                             target_seconds=args.target_seconds)
            print(json.dumps({'rough': result['rough']['report'],
                              'analysis': result['selects']['report'],
                              'total_elapsed_s': result['total_elapsed_s']}, ensure_ascii=False))
            if result['selects']['report']['failed_assets'] or result['selects']['report']['ingest_failed_assets']:
                parser.exit(EXIT_PARTIAL, '部分素材失败，详见 analysis_report.json\n')
        elif args.cmd in ('scan', 'reference'):
            scan(args.source.resolve(), args.work.resolve(), args.step)
        elif args.cmd == 'brief':
            brief(args.work, args.template, args.request)
        else:
            size, shots = resolve_plan(read(args.work / 'index.json'), read(args.plan))
            if args.cmd == 'validate':
                total = sum(shot.duration for shot in shots)
                print(f'校验通过，{len(shots)} 个镜头，计划时长 {total:.3f} 秒，{size[0]}x{size[1]}')
            else:
                render(shots, size, args.output, args.music)
    except FrameFlowError as error:
        parser.exit(error.code, f'错误：{error}\n')
    except (OSError, sqlite3.Error, ValueError, subprocess.CalledProcessError) as error:
        if isinstance(error, FileNotFoundError) and error.filename in ('ffmpeg', 'ffprobe'):
            parser.exit(EXIT_DEPENDENCY, f'错误：缺少依赖 {error.filename}\n')
        parser.exit(EXIT_INVALID, f'错误：{error}\n')


if __name__ == '__main__':
    main()
