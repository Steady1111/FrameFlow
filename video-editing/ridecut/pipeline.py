"""业务编排：调度环境检查、索引、分析、推荐、编排与渲染；算法与调度分离。"""
from __future__ import annotations

import logging
import time
from contextlib import closing
from pathlib import Path

from . import catalog, draft_store, planner, select
from .common import InvalidInputError, setup_logging
from .config import load_config
from .contracts import validate_profile, write_json_atomic
from .draft import clips_to_shots, check_revision
from .ffenv import apply as apply_env, require_dependencies
from .recommenders import recommend
from .render import render_timeline

LOG = logging.getLogger("ridecut")


def run_ingest(source: Path, work: Path, resume: bool = False, verbose: bool = False) -> dict:
    """索引阶段：探测失败不中断其余素材，调用方按 failed 计数决定退出码。"""
    setup_logging(work, verbose)
    if not source.is_dir():
        raise ValueError(f"素材目录不存在：{source}")
    counts = catalog.ingest(source, work, resume=resume)
    LOG.info("索引完成：新增 %d，复用 %d，失败 %d",
             counts["indexed"], counts["reused"], counts["failed"])
    return counts


def run_selects(work: Path, config_path: Path | None = None,
                force: bool = False, verbose: bool = False,
                timings: dict | None = None) -> dict:
    """M1b 阶段：复用 catalog.sqlite，输出审片串片、映射、复核表与报告。"""
    setup_logging(work, verbose)
    if not (work / "catalog.sqlite").is_file():
        raise ValueError("请先执行 ingest 生成 catalog.sqlite")
    config = load_config(work, config_path)
    result = select.run_selects(work, config_path=config_path, force=force,
                                verbose=verbose, timings=timings)
    report = result["report"]
    if report["failed_assets"] or report["ingest_failed_assets"]:
        LOG.warning("部分素材失败：分析失败 %d，索引失败 %d，详见 analysis_report.json",
                    report["failed_assets"], report["ingest_failed_assets"])
    return result


def run_rough(work: Path, config_path: Path | None = None,
              target_seconds: float | None = None,
              template_path: Path | None = None,
              engine=None, preview: bool = True, verbose: bool = False,
              profile: dict | None = None) -> dict:
    """M2 阶段：三段式自动编排，保存版本化草稿并生成粗剪预览。"""
    setup_logging(work, verbose)
    env = apply_env(load_config(work, config_path), work)
    if not env['ok']:
        raise InvalidInputError(env['hint'])
    config = load_config(work, config_path)
    template = planner.load_template(template_path)
    started = time.perf_counter()
    with closing(catalog.open_catalog(work)) as db:
        version = config["analysis"]["analysis_version"]
        rows = catalog.get_analysis_rows(db, version)
        assets = {m["asset_id"]: m for m in catalog.get_media(db)}
        roots_map = catalog.get_roots_map(db)
        project_id = work.name
    if not rows:
        raise InvalidInputError('没有已分析窗口，请先执行 selects')
    suggestions = recommend(rows, config, engine)
    draft = planner.plan_rough(suggestions, assets, template, config,
                               target_seconds=target_seconds, project_id=project_id)
    if not draft['clips']:
        raise InvalidInputError('无有效候选镜头，已保留已有草稿')
    if profile:
        merged_prof = {**draft['profile'], **profile}
        draft['profile'] = validate_profile(merged_prof)
    existing = draft_store.load_draft(work)
    saved_as, candidate_path = 'draft', ''
    if existing is None:
        draft_store.save_draft(work, draft)
        draft_store.record_change(work, None, draft)
    else:
        # 不覆盖用户已有草稿，保存为独立候选稿
        candidate = Path(work) / 'drafts' / f'candidate-{int(time.time() * 1000)}.json'
        from .contracts import write_json_atomic
        write_json_atomic(candidate, draft)
        saved_as, candidate_path = 'candidate', str(candidate)
        LOG.info('已有草稿，自动编排结果另存为 %s', candidate.name)
    preview_map = None
    preview_path = None
    if preview:
        import hashlib
        import json
        import shutil
        from .contracts import write_json_atomic
        shots = clips_to_shots(draft, assets, roots_map)
        preview_prof = {'size': [1280, 720], 'fps_num': 30, 'fps_den': 1}
        import tempfile
        sources = {s.source for s in shots}
        sig = hashlib.sha256(json.dumps({
            'shots': shots, 'prof': preview_prof, 'schema': 2,
            'sources': {str(src): catalog.file_fingerprint(src) for src in sources},
            'project_id': draft['project_id'], 'revision': draft['revision'],
            'vcodec': config['render'].get('vcodec', 'auto'),
        }, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:12]
        out = Path(work) / 'previews' / f'rough-{sig}.mp4'
        map_file = out.with_name(out.stem + '_map.json')
        reused = False
        if out.is_file() and map_file.is_file():
            try:
                preview_map = json.loads(map_file.read_text(encoding='utf-8-sig'))
                reused = (isinstance(preview_map, dict) and preview_map.get('signature') == sig
                          and preview_map.get('video_stamp') == catalog.file_fingerprint(out)
                          and len(preview_map.get('segments') or []) == len(shots))
            except (OSError, ValueError, TypeError):
                reused = False
        if reused:
            LOG.info('复用粗剪预览缓存：%s', out.name)
        else:
            # 在同一卷的独立目录生成，损坏的缓存只在新预览可用后替换。
            out.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
                staged = Path(tmp) / out.name
                preview_map = render_timeline(
                    shots, preview_prof, staged, revision=draft['revision'],
                    project_id=draft['project_id'],
                    vcodec=config['render'].get('vcodec', 'auto'),
                    gpu_fallback=config['render'].get('gpu_fallback', True))
                preview_map.update(signature=sig, output=str(out),
                                   video_stamp=catalog.file_fingerprint(staged))
                staged.replace(out)
                write_json_atomic(map_file, preview_map)
        preview_path = out
        # 同步规范命名 previews/rough.mp4 与 rough_map.json；浏览器播放占用时跳过覆盖
        canonical = Path(work) / 'previews' / 'rough.mp4'
        try:
            if existing is not None:
                LOG.info('保留原稿预览，候选稿单独播放')
            else:
                with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
                    staged = Path(tmp) / canonical.name
                    shutil.copy2(out, staged)
                    staged.replace(canonical)
                write_json_atomic(Path(work) / 'previews' / 'rough_map.json',
                              {**preview_map, 'output': str(canonical), 'signature': sig})
        except PermissionError:
            LOG.info('previews/rough.mp4 正被播放器占用，保留现有文件')
    elapsed = round(time.perf_counter() - started, 2)
    report = {
        'schema': 1,
        'project_id': project_id,
        'clips': len(draft['clips']),
        'duration_s': round(sum(c['out_us'] - c['in_us'] for c in draft['clips']) / 1_000_000, 3),
        'sections': draft['sections'],
        'revision': draft['revision'],
        'elapsed_s': elapsed,
        'preview': str(preview_path or ''),
        'saved_as': saved_as,
        'candidate_path': candidate_path,
    }
    from .contracts import write_json_atomic
    write_json_atomic(Path(work) / 'rough_report.json', report)
    LOG.info('粗剪完成：%d 段 / %.2fs，耗时 %.2fs',
             report['clips'], report['duration_s'], elapsed)
    return {'draft': draft, 'preview': preview_map, 'report': report}


def run_export(work: Path, output: Path, *, config_path: Path | None = None,
               fps: int | None = None, size: list[int] | None = None,
               audio_mode: str = 'keep', vcodec: str | None = None,
               verbose: bool = False, expected_revision: int | None = None) -> dict:
    """正式导出：从原片渲染，复用未变化镜头片段缓存，禁止覆盖已有成片。"""
    setup_logging(work, verbose)
    config = load_config(work, config_path)
    draft = draft_store.load_draft(work)
    if draft is None:
        raise InvalidInputError('未找到草稿，请先执行 rough 或建立剪辑序列')
    if expected_revision is not None:
        check_revision(draft, expected_revision)
    out = Path(output).resolve()
    if out.suffix.lower() != '.mp4':
        raise InvalidInputError('输出文件必须是 .mp4')
    if out.exists() or out.with_name(out.stem + '_map.json').exists():
        raise InvalidInputError(f'成片已存在，禁止覆盖：{out}')
    with closing(catalog.open_catalog(work)) as db:
        assets = {m['asset_id']: m for m in catalog.get_media(db)}
        roots_map = catalog.get_roots_map(db)
    shots = clips_to_shots(draft, assets, roots_map)
    profile = dict(draft['profile'])
    if fps is not None:
        profile['fps_num'], profile['fps_den'] = int(fps), 1
    if size is not None:
        profile['size'] = list(size)
    started = time.perf_counter()
    mapping = render_timeline(
        shots, profile, out, audio_mode=audio_mode,
        revision=draft['revision'], project_id=draft['project_id'],
        vcodec=vcodec or config['render'].get('vcodec', 'auto'),
        crf=int(config['render'].get('crf', 20)),
        preset=config['render'].get('preset', 'veryfast'),
        gpu_fallback=bool(config['render'].get('gpu_fallback', True)),
        cache_dir=Path(work) / 'cache' / 'parts')
    elapsed = round(time.perf_counter() - started, 2)
    report = {
        'schema': 1,
        'project_id': draft['project_id'],
        'revision': draft['revision'],
        'output': str(out),
        'map': str(out.with_name(out.stem + '_map.json')),
        'profile': profile,
        'shots': len(shots),
        'reused_parts': mapping.get('reused_parts', 0),
        'elapsed_s': elapsed,
        'sources': [str(s.source) for s in shots],
    }
    write_json_atomic(Path(work) / 'exports' / 'export_report.json', report)
    LOG.info('正式导出完成：%s（%d 段，复用 %d 段，耗时 %.2fs）',
             out, len(shots), report['reused_parts'], elapsed)
    return {'report': report, 'map': mapping}


def run_all(source: Path, work: Path, config_path: Path | None = None,
            resume: bool = True, force: bool = False, verbose: bool = False,
            target_seconds: float | None = None) -> dict:
    """串联环境检查 → 索引 → 分析 → 精选 → 自动编排 → 粗剪 → 报告。"""
    env = require_dependencies(load_config(work, config_path), work)
    started = time.perf_counter()
    ingest_t = time.perf_counter()
    counts = run_ingest(source, work, resume=resume, verbose=verbose)
    ingest_s = round(time.perf_counter() - ingest_t, 2)
    if counts['failed']:
        LOG.warning("索引阶段有 %d 条素材探测失败，将继续分析可用素材", counts['failed'])
    selects = run_selects(work, config_path=config_path, force=force,
                          verbose=verbose, timings={'ingest_s': ingest_s})
    rough = run_rough(work, config_path=config_path,
                      target_seconds=target_seconds, verbose=verbose)
    result = {'env': env, 'ingest': counts, 'selects': selects, 'rough': rough}
    result['total_elapsed_s'] = round(time.perf_counter() - started, 2)
    from .contracts import write_json_atomic
    write_json_atomic(Path(work) / 'run_report.json', {
        'schema': 1,
        'ffmpeg_version': env.get('ffmpeg_version'),
        'ingest': counts,
        'analysis_report': selects['report'],
        'rough_report': rough['report'],
        'total_elapsed_s': result['total_elapsed_s'],
    })
    return result
