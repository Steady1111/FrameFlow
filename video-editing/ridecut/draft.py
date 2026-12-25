"""版本化草稿契约与编辑操作：所有操作按 clip_id 寻址并经 expected_revision 校验。"""
from __future__ import annotations

import copy
from typing import Any

from .common import InvalidInputError, StaleRevisionError
from .contracts import check_id, check_range, check_us, validate_profile


def validate_draft(data: dict) -> dict:
    if not isinstance(data, dict) or data.get('schema') != 2:
        raise InvalidInputError('草稿仅支持 schema=2')
    check_id(data.get('project_id'), 'project_id')
    rev = data.get('revision')
    if type(rev) is not int or rev < 1:
        raise InvalidInputError('revision 必须是正整数')
    validate_profile(data.get('profile') or {})
    clips = data.get('clips')
    if not isinstance(clips, list):
        raise InvalidInputError('clips 必须是数组')
    seen: set[str] = set()
    for i, clip in enumerate(clips, 1):
        label = f'第 {i} 个镜头'
        if not isinstance(clip, dict):
            raise InvalidInputError(f'{label} 必须是对象')
        cid = check_id(clip.get('clip_id'), label + '.clip_id')
        if cid in seen:
            raise InvalidInputError(f'镜头 ID 重复：{cid}')
        seen.add(cid)
        check_id(clip.get('asset_id'), label + '.asset_id')
        check_range(clip.get('in_us'), clip.get('out_us'), 10**15, label)
        if not isinstance(clip.get('locked', False), bool):
            raise InvalidInputError(f'{label}.locked 必须是布尔值')
    return data


def check_revision(draft: dict, expected_revision: Any) -> None:
    if type(expected_revision) is not int:
        raise InvalidInputError('请提供整数 --revision 修订号')
    if expected_revision != draft['revision']:
        raise StaleRevisionError(
            f'STALE_REVISION：草稿已更新到修订 {draft["revision"]}，请刷新后重试',
            {'current_revision': draft['revision'], 'expected_revision': expected_revision})


def _find(clips: list[dict], clip_id: str) -> tuple[int, dict]:
    for i, c in enumerate(clips):
        if c['clip_id'] == clip_id:
            return i, c
    raise InvalidInputError(f'找不到镜头 {clip_id}')


def _next_clip_id(clips: list[dict]) -> str:
    nums = [int(c['clip_id'][1:]) for c in clips
            if isinstance(c.get('clip_id'), str) and c['clip_id'].startswith('c')
            and c['clip_id'][1:].isdigit()]
    return f'c{max(nums, default=0) + 1}'


def apply_edit(draft: dict, operation: str, *, expected_revision: int | None = None,
               **params: Any) -> dict:
    """返回新版本草稿（不修改入参）。所有手动修改默认锁定对应镜头。"""
    validate_draft(draft)
    if expected_revision is not None:
        check_revision(draft, expected_revision)
    out = copy.deepcopy(draft)
    clips = out['clips']
    excluded = out.setdefault('excluded', [])
    if operation in ('undo', 'redo'):
        raise InvalidInputError('撤销与重做请使用 undo 命令')

    if operation == 'trim':
        cid = check_id(params.get('clip_id'), 'clip_id')
        _, clip = _find(clips, cid)
        start, end = check_range(params.get('in_us'), params.get('out_us'),
                                 10**15, cid)
        clip['in_us'], clip['out_us'], clip['locked'] = start, end, True
        clip['origin'] = 'manual'
        clip['reason'] = '手动裁剪'
    elif operation == 'remove':
        cid = check_id(params.get('clip_id'), 'clip_id')
        idx, clip = _find(clips, cid)
        excluded.append({'clip_id': clip['clip_id'], 'asset_id': clip['asset_id'],
                         'in_us': clip['in_us'], 'out_us': clip['out_us'],
                         'reason': '手动移除'})
        clips.pop(idx)
    elif operation == 'move':
        cid = check_id(params.get('clip_id'), 'clip_id')
        before, after = params.get('before'), params.get('after')
        if bool(before) == bool(after):
            raise InvalidInputError('--before 与 --after 必须且只能指定一个')
        if cid == before or cid == after:
            raise InvalidInputError('禁止把镜头移动到自身')
        idx, clip = _find(clips, cid)
        target, side = (before, 'before') if before else (after, 'after')
        tid, _ = _find(clips, target)
        clips.pop(idx)
        tid, _ = _find(clips, target)
        pos = tid if side == 'before' else tid + 1
        clips.insert(pos, clip)
    elif operation == 'replace':
        cid = check_id(params.get('clip_id'), 'clip_id')
        idx, old = _find(clips, cid)
        if old.get('locked'):
            raise InvalidInputError('当前镜头已锁定，请先解锁再替换')
        check_id(params.get('asset_id'), 'asset_id')
        start, end = check_range(params.get('in_us'), params.get('out_us'), 10**15, cid)
        excluded.append({'clip_id': old['clip_id'], 'asset_id': old['asset_id'],
                         'in_us': old['in_us'], 'out_us': old['out_us'],
                         'reason': '手动替换'})
        clips[idx] = {'clip_id': cid, 'asset_id': params['asset_id'],
                      'relpath': params.get('relpath', old.get('relpath', '')),
                      'in_us': start, 'out_us': end, 'locked': True,
                      'origin': 'manual', 'section': old.get('section', ''),
                      'reason': params.get('reason', '手动替换')}
    elif operation == 'insert':
        anchor = params.get('after') or params.get('before')
        check_id(params.get('asset_id'), 'asset_id')
        start, end = check_range(params.get('in_us'), params.get('out_us'), 10**15, '插入镜头')
        clip = {'clip_id': _next_clip_id(clips), 'asset_id': params['asset_id'],
                'relpath': params.get('relpath', ''), 'in_us': start, 'out_us': end,
                'locked': True, 'origin': 'manual',
                'reason': params.get('reason', '手动补入')}
        if anchor:
            aidx, _ = _find(clips, anchor)
            pos = aidx + 1 if params.get('after') else aidx
        else:
            pos = len(clips)
        clips.insert(pos, clip)
    elif operation in ('lock', 'unlock'):
        cid = check_id(params.get('clip_id'), 'clip_id')
        _, clip = _find(clips, cid)
        clip['locked'] = operation == 'lock'
        clip['reason'] = '手动锁定' if clip['locked'] else '解除锁定'
    else:
        raise InvalidInputError(f'不支持的编辑操作：{operation}')
    out['revision'] += 1
    validate_draft(out)
    return out


def clips_to_shots(draft: dict, assets_by_id: dict[str, dict], roots_map: dict):
    """把草稿镜头解析为渲染用 Shot，逐项校验原片存在与时长范围。"""
    from .catalog import file_fingerprint
    from .common import DependencyError
    from .contracts import Shot
    shots = []
    verified = set()
    for i, c in enumerate(draft['clips'], 1):
        aid = c['asset_id']
        asset = assets_by_id.get(aid)
        if asset is None:
            raise InvalidInputError(f'第 {i} 个镜头引用未知素材 {aid}')
        check_range(c['in_us'], c['out_us'], asset['duration_us'], f'第 {i} 个镜头')
        base = roots_map.get(asset['root_id'])
        if base is None:
            raise DependencyError(f'素材根目录缺失：{asset["root_id"]}')
        source = (base / asset['relpath']).resolve()
        if not source.is_relative_to(base.resolve()):
            raise InvalidInputError(f'原片路径超出素材目录：{source}')
        if not source.is_file():
            raise DependencyError(f'原片缺失或离线：{source}')
        if aid not in verified and asset.get('fingerprint'):
            if file_fingerprint(source) != asset['fingerprint']:
                raise DependencyError(f'原片与索引不一致，请核对素材并重新登记：{source}')
            verified.add(aid)
        shots.append(Shot(asset_id=aid, relpath=asset['relpath'], source=source,
                          in_us=c['in_us'], out_us=c['out_us'],
                          clip_id=c['clip_id'], reason=c.get('reason', '')))
    if not shots:
        raise InvalidInputError('剪辑序列为空，请先加入镜头')
    return shots
