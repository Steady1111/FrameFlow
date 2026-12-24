"""Shared contract for manual and model-generated edit plans."""
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

SIZES = ((1080, 1920), (1920, 1080), (720, 1280), (1280, 720))


@dataclass(frozen=True)
class Shot:
    source: Path
    start: float
    duration: float


def seconds(value, label):
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
        if isfinite(number):
            return number
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError(f'{label} 必须是有限数值')


def resolve_plan(index, plan):
    if not isinstance(index, dict) or not index:
        raise ValueError('素材索引为空或格式错误')
    if not isinstance(plan, dict):
        raise ValueError('剪辑单应为 JSON 对象')
    size = plan.get('size', list(SIZES[0]))
    if (not isinstance(size, list) or any(type(x) is not int for x in size)
            or tuple(size) not in SIZES):
        raise ValueError(f'不支持的尺寸，可选 {SIZES}')
    clips = plan.get('clips')
    if not isinstance(clips, list) or not clips:
        raise ValueError('clips 必须是非空数组')
    shots = []
    for position, clip in enumerate(clips, 1):
        label = f'第 {position} 个镜头'
        if not isinstance(clip, dict) or 'id' not in clip:
            raise ValueError(f'{label} 缺少 id')
        key = str(clip['id'])
        if key not in index:
            raise ValueError(f'{label} 的候选编号 {key} 不存在')
        label += f' (id={key})'
        entry = index[key]
        if not isinstance(entry, list) or len(entry) != 3 or not isinstance(entry[0], str):
            raise ValueError(f'{label} 对应的索引格式错误')
        source = Path(entry[0])
        start = seconds(entry[1], label + ' 索引起点')
        length = seconds(entry[2], label + ' 候选长度')
        offset = seconds(clip.get('offset', 0), label + ' offset')
        duration = seconds(clip.get('duration'), label + ' duration')
        # scan rounds candidate times to five decimal places.
        if start < 0 or not (0 <= offset < length and 0 < duration <= length - offset + 1e-5):
            raise ValueError(f'{label} 时间越界，offset={offset}，duration={duration}，候选长度={length}')
        if not source.is_file():
            raise ValueError(f'{label} 找不到原片 {source}')
        shots.append(Shot(source, start + offset, duration))
    return tuple(size), shots
