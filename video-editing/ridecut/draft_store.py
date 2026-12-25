"""草稿持久化、版本快照与撤销/重做历史。"""
from __future__ import annotations

import copy
import json
from contextlib import closing
from pathlib import Path

from . import catalog
from .common import InvalidInputError
from .contracts import check_range, read_json, write_json_atomic
from .draft import apply_edit, check_revision, validate_draft

HISTORY_LIMIT = 50


def draft_file(work: Path) -> Path:
    return Path(work) / 'draft.json'


def history_file(work: Path) -> Path:
    return Path(work) / 'drafts' / 'history.json'


def load_draft(work: Path) -> dict | None:
    path = draft_file(work)
    if not path.is_file():
        return None
    return validate_draft(read_json(path, expected_schema=2))


def save_draft(work: Path, draft: dict) -> dict:
    validate_draft(draft)
    write_json_atomic(draft_file(work), draft)
    snap = Path(work) / 'drafts' / f'r{draft["revision"]:03d}.json'
    write_json_atomic(snap, draft)
    return draft


def load_history(work: Path) -> dict:
    path = history_file(work)
    if not path.is_file():
        return {'past': [], 'future': []}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if isinstance(data, dict) and isinstance(data.get('past'), list) \
                and isinstance(data.get('future'), list):
            return data
    except json.JSONDecodeError:
        pass
    return {'past': [], 'future': []}


def save_history(work: Path, history: dict) -> None:
    write_json_atomic(history_file(work), history)


def record_change(work: Path, before: dict | None, after: dict) -> None:
    history = load_history(work)
    if before is not None:
        history['past'].append(copy.deepcopy(before))
        history['past'] = history['past'][-HISTORY_LIMIT:]
    history['future'] = []
    save_history(work, history)


def edit_draft(work: Path, operation: str, revision: int | None, params: dict) -> dict:
    """工作台和 CLI 共用写入入口。所有校验通过后才修改撤销历史及草稿。"""
    current = load_draft(work)
    if current is None:
        raise InvalidInputError('未找到草稿，请先生成粗剪')
    check_revision(current, revision)
    updated = apply_edit(current, operation, expected_revision=revision, **params)
    # 只校验本次编辑的素材，允许用户移除或替换已离线的其他镜头。
    if operation in ('trim', 'insert', 'replace'):
        if operation == 'insert':
            previous = {c['clip_id'] for c in current['clips']}
            clip = next(c for c in updated['clips'] if c['clip_id'] not in previous)
        else:
            clip = next(c for c in updated['clips'] if c['clip_id'] == params['clip_id'])
        with closing(catalog.open_catalog(work)) as db:
            asset = next((a for a in catalog.get_media(db)
                          if a['asset_id'] == clip['asset_id']), None)
        if asset is None:
            raise InvalidInputError(f"当前项目中无可用素材 {clip['asset_id']}，请刷新素材索引")
        check_range(clip['in_us'], clip['out_us'], asset['duration_us'], clip['clip_id'])
        clip['relpath'] = asset['relpath']
    record_change(work, current, updated)
    return save_draft(work, updated)


def undo(work: Path, expected_revision: int) -> dict:
    current = load_draft(work)
    if current is None:
        raise InvalidInputError('没有可撤销的草稿')
    check_revision(current, expected_revision)
    history = load_history(work)
    if not history['past']:
        raise InvalidInputError('没有可撤销的历史')
    previous = history['past'].pop()
    history['future'].append(copy.deepcopy(current))
    save_history(work, history)
    restored = copy.deepcopy(previous)
    restored['revision'] = current['revision'] + 1
    return save_draft(work, restored)


def redo(work: Path, expected_revision: int) -> dict:
    current = load_draft(work)
    if current is None:
        raise InvalidInputError('没有可重做的草稿')
    check_revision(current, expected_revision)
    history = load_history(work)
    if not history['future']:
        raise InvalidInputError('没有可重做的历史')
    nxt = history['future'].pop()
    history['past'].append(copy.deepcopy(current))
    save_history(work, history)
    restored = copy.deepcopy(nxt)
    restored['revision'] = current['revision'] + 1
    return save_draft(work, restored)
