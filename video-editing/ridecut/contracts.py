"""跨模块交换契约：UTF-8、明确版本、字符串 ID、整数微秒、左闭右开区间。"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from typing import Any

from .common import InvalidInputError


def read_json(path: Path, expected_schema: int | None = None) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise InvalidInputError(f"{path} JSON 格式错误，第 {exc.lineno} 行第 {exc.colno} 列") from exc
    if not isinstance(data, dict):
        raise InvalidInputError(f"{path} 顶层应为 JSON 对象")
    if expected_schema is not None and data.get("schema") != expected_schema:
        raise InvalidInputError(f"{path} 不支持的 schema={data.get('schema')}，期望 {expected_schema}")
    return data


def write_json_atomic(path: Path, data: dict) -> None:
    """同目录临时文件写入后原子替换；不覆盖调用方已确认的目标。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def check_us(value: Any, label: str, min_value: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInputError(f"{label} 必须是整数微秒")
    if value < min_value:
        raise InvalidInputError(f"{label} 不能小于 {min_value}")
    return value


def check_range(in_us: Any, out_us: Any, duration_us: int, label: str) -> tuple[int, int]:
    start = check_us(in_us, label + ".in_us")
    end = check_us(out_us, label + ".out_us", min_value=1)
    if end <= start:
        raise InvalidInputError(f"{label} 区间必须满足 out_us > in_us")
    if end > duration_us:
        raise InvalidInputError(f"{label} 越界：out_us={end} 超过原片时长 {duration_us}")
    return start, end


def check_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise InvalidInputError(f"{label} 必须是非空字符串 ID")
    return value


@dataclass(frozen=True)
class Shot:
    """渲染输入：一段已校验的原片范围。start_us/out_us 为整数微秒，左闭右开。"""

    asset_id: str
    relpath: str
    source: Path
    in_us: int
    out_us: int
    clip_id: str = ""
    audio: bool = False
    reason: str = ""

    @property
    def duration_us(self) -> int:
        return self.out_us - self.in_us

    def to_dict(self) -> dict:
        data = asdict(self)
        data["source"] = str(self.source)
        return data


def validate_profile(profile: dict) -> dict:
    size = profile.get("size")
    if (not isinstance(size, list) or len(size) != 2
            or any(type(x) is not int for x in size)
            or size[0] < 16 or size[1] < 16 or size[0] % 2 or size[1] % 2):
        raise InvalidInputError("profile.size 必须是两个偶数正整数")
    num, den = profile.get("fps_num"), profile.get("fps_den", 1)
    if (type(num) is not int or type(den) is not int
            or num <= 0 or den <= 0 or not isfinite(num / den)):
        raise InvalidInputError("profile.fps_num / fps_den 必须是正整数")
    if num / den > 240:
        raise InvalidInputError("输出帧率不能超过 240 fps")
    return {"size": [size[0], size[1]], "fps_num": num, "fps_den": den}


def validate_shots(shots: list[Shot], assets_by_id: dict[str, dict] | None = None) -> list[Shot]:
    if not shots:
        raise InvalidInputError("镜头列表不能为空")
    for i, shot in enumerate(shots, 1):
        check_id(shot.asset_id, f"第 {i} 个镜头.asset_id")
        if shot.in_us < 0 or shot.out_us <= shot.in_us:
            raise InvalidInputError(f"第 {i} 个镜头时间区间非法")
        if assets_by_id is not None:
            asset = assets_by_id.get(shot.asset_id)
            if asset is None:
                raise InvalidInputError(f"第 {i} 个镜头引用未知素材 {shot.asset_id}")
            check_range(shot.in_us, shot.out_us, asset["duration_us"], f"第 {i} 个镜头")
        if not shot.source.is_file():
            raise InvalidInputError(f"第 {i} 个镜头找不到原片 {shot.source}")
    return shots


def validate_selects_map(data: dict) -> dict:
    if data.get("schema") != 1:
        raise InvalidInputError("selects_map.json 仅支持 schema=1")
    if not isinstance(data.get("segments"), list):
        raise InvalidInputError("selects_map.json 缺少 segments")
    prev_end = 0
    for i, seg in enumerate(data["segments"], 1):
        label = f"selects_map 第 {i} 段"
        check_id(seg.get("asset_id"), label + ".asset_id")
        check_us(seg.get("src_in_us"), label + ".src_in_us")
        check_us(seg.get("src_out_us"), label + ".src_out_us", min_value=1)
        first = check_us(seg.get("first_frame"), label + ".first_frame")
        end = check_us(seg.get("end_frame"), label + ".end_frame", min_value=1)
        if end <= first or first != prev_end:
            raise InvalidInputError(f"{label} 输出帧不连续")
        prev_end = end
    return data
