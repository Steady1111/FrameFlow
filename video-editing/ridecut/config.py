"""配置加载与缓存键计算。评分权重、阈值、采样与输出规格全部集中在此，便于调参而不改算法。"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

DEFAULT_CONFIG = {
    "version": 1,
    "tools": {
        "ffmpeg": "",
        "ffprobe": "",
    },
    "analysis": {
        "window_sec": 3.0,
        "sample_fps": 2.0,
        "analysis_width": 320,
        "analysis_height": 180,
        "analysis_version": "a1",
        "batch_windows": 20,
        "context_windows": 1,
        "fingerprint_size": [32, 18],
    },
    "scoring": {
        "weights": {"quality": 0.45, "change": 0.35, "brightness": 0.20},
        "black_mean": 24.0,
        "black_p90": 48.0,
        "over_mean": 225.0,
        "over_bright_ratio": 0.80,
        "blur_gradient": 0.6,
        "duplicate_distance": 0.08,
        "duplicate_min_windows": 2,
        "review_score": 0.22,
    },
    "selects": {
        "size": [1280, 720],
        "fps_num": 30,
        "fps_den": 1,
        "font_size": 22,
        "font_candidates": [
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/simsun.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        ],
    },
    "render": {
        "size": [1920, 1080],
        "fps_num": 60,
        "fps_den": 1,
        "vcodec": "auto",
        "crf": 20,
        "preset": "veryfast",
        "audio": "keep",
        "sample_rate": 48000,
        "gpu_fallback": True,
    },
}

CONFIG_FILE = "config.json"


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(work: Path, config_path: Path | None = None) -> dict:
    """读取活动配置；不存在时返回默认配置。"""
    path = config_path or (work / CONFIG_FILE)
    if not path.is_file():
        return copy.deepcopy(DEFAULT_CONFIG)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} JSON 格式错误，第 {exc.lineno} 行第 {exc.colno} 列") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} 顶层应为 JSON 对象")
    return deep_merge(DEFAULT_CONFIG, data)


def config_hash(config: dict) -> str:
    """仅哈希影响分析结果的字段，避免输出规格变化导致重复解码。"""
    relevant = {
        "sampling_revision": 2,
        "analysis": config["analysis"],
        "scoring": config["scoring"],
        "version": config.get("version", 1),
    }
    raw = json.dumps(relevant, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def pick_font(config: dict) -> str | None:
    for candidate in config["selects"].get("font_candidates", []):
        if Path(candidate).is_file():
            return str(candidate)
    return None
