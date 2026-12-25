"""M1b 自动拉片：流式低清抽样、基础画面评分、重复检测与候选合并。

所有时间以原片首个可播放画面为零，整数微秒、左闭右开。
评分只表达可观察的画面信号，不推断过弯、到达或骑手身份，也不删除原片。
"""
from __future__ import annotations

import csv
import json
import logging
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .catalog import (asset_id, file_fingerprint, get_analysis_rows, get_failed_media,
                      get_media, get_progress, get_roots_map, open_catalog,
                      primary_root, save_analysis_status, save_batch, window_id)
from .common import DependencyError, InvalidInputError, format_tc
from .config import config_hash, load_config, pick_font
from .contracts import validate_selects_map, write_json_atomic

LOG = logging.getLogger("ridecut")
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def require_ffmpeg() -> None:
    if not shutil.which(FFMPEG) or not shutil.which(FFPROBE):
        raise DependencyError("未找到 ffmpeg / ffprobe，请先安装并加入 PATH")


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).astype(np.float32)


def _gradient(gray: np.ndarray) -> float:
    """边缘强度均值，用作清晰度近似。"""
    gx = np.abs(np.diff(gray, axis=1)).mean()
    gy = np.abs(np.diff(gray, axis=0)).mean()
    return float((gx + gy) / 2.0)


def _fingerprint(gray: np.ndarray, size: tuple[int, int]) -> list[float]:
    """低分辨率灰度指纹，用于相邻窗口的近似重复检测。"""
    im = Image.fromarray(np.clip(gray, 0, 255).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)
    arr = np.asarray(im, dtype=np.float32)
    arr = arr - arr.mean()
    norm = float(np.linalg.norm(arr))
    return (arr / norm).ravel().tolist() if norm > 1e-6 else arr.ravel().tolist()


def extract_features(frames: list[np.ndarray], sample_us: list[int],
                     config: dict) -> dict:
    """从一组低清帧提取窗口特征；内存只保留当前窗口。"""
    a = config["analysis"]
    s = config["scoring"]
    fp_size = tuple(a.get("fingerprint_size", [32, 18]))
    grays = [_luminance(f) for f in frames]
    means = [float(g.mean()) for g in grays]
    p90s = [float(np.percentile(g, 90)) for g in grays]
    gradients = [_gradient(g) for g in grays]
    diffs = [float(np.abs(grays[i].astype(np.float32) - grays[i - 1].astype(np.float32)).mean())
             for i in range(1, len(grays))]
    mean_lum = float(np.mean(means))
    p90 = float(np.median(p90s))
    bright_ratio = float(np.mean([float((g > 230).mean()) for g in grays]))
    dark_ratio = float(np.mean([float((g < 20).mean()) for g in grays]))
    hist = np.histogram(np.concatenate([g.ravel() for g in grays]), bins=16, range=(0, 256))[0]
    hist_ratio = (hist / max(1, hist.sum())).round(4).tolist()
    sharp = float(np.median(gradients))
    change = float(np.mean(diffs)) if diffs else 0.0
    peak_change = float(np.max(diffs)) if diffs else 0.0
    representative = int(np.argmax([0.6 * g + 0.4 * (diffs[i - 1] if i > 0 else 0.0)
                                    for i, g in enumerate(gradients)]))
    return {
        "brightness_mean": round(mean_lum, 3),
        "brightness_p90": round(p90, 3),
        "brightness_std": round(float(np.std(means)), 3),
        "dark_ratio": round(dark_ratio, 4),
        "bright_ratio": round(bright_ratio, 4),
        "hist16": hist_ratio,
        "sharpness": round(sharp, 3),
        "frame_diff": round(change, 3),
        "peak_diff": round(peak_change, 3),
        "sample_count": len(frames),
        "sample_us": sample_us,
        "fingerprint": [round(v, 5) for v in _fingerprint(grays[representative], fp_size)],
        "flags": [],
    }


def score_window(features: dict, scoring: dict) -> tuple[float, str, str, list[str]]:
    """返回 (score, status, reason, flags)。低置信度一律进待复核，不静默丢弃。"""
    flags: list[str] = []
    reasons: list[str] = []
    mean = features["brightness_mean"]
    p90 = features["brightness_p90"]
    sharp = features["sharpness"]
    change = features["frame_diff"]

    black = mean < scoring["black_mean"] and p90 < scoring["black_p90"]
    over = mean > scoring["over_mean"] and features["bright_ratio"] > scoring["over_bright_ratio"]
    blurry = sharp < scoring["blur_gradient"]
    if black:
        flags.append("black")
        reasons.append("疑似黑屏")
    if over:
        flags.append("overexposed")
        reasons.append("疑似过曝")
    if blurry:
        flags.append("blurry")
        reasons.append("清晰度偏低")
    if features["sample_count"] == 0:
        flags.append("no_frame")
        reasons.append("无可读帧")

    # 归一化到 0..1，避免把运动幅度直接当成高光
    q = min(1.0, sharp / max(1e-6, scoring["blur_gradient"] * 6.0))
    c = min(1.0, change / 30.0)
    b = 1.0 - min(1.0, abs(mean - 128.0) / 128.0)
    w = scoring["weights"]
    score = round(max(0.0, min(1.0, w["quality"] * q + w["change"] * c + w["brightness"] * b)), 4)
    if black or over:
        score = min(score, 0.1)

    if black or over or blurry or features["sample_count"] == 0:
        status = "review"
        if not reasons:
            reasons.append("低置信度")
    elif score < scoring["review_score"]:
        status = "review"
        reasons.append(f"综合分偏低({score:.2f})")
    else:
        status = "selected"
        reasons.append(f"画面可用 清晰={sharp:.1f} 变化={change:.1f}")
    return score, status, "；".join(reasons), flags


def fingerprint_distance(a: list[float], b: list[float]) -> float:
    """余弦距离，0 表示完全一致。"""
    dot = sum(x * y for x, y in zip(a, b))
    return max(0.0, 1.0 - dot)


def detect_duplicates(rows: list[dict], scoring: dict) -> list[dict]:
    """仅在同一原片内检测连续重复画面，合并同组并选代表；跨文件不合并。"""
    threshold = scoring["duplicate_distance"]
    min_windows = scoring["duplicate_min_windows"]
    # 先清除上一轮重复标记，保证重跑或改阈值后结果幂等
    for row in rows:
        flags = json.loads(row["flags_json"])
        flags = [f for f in flags if f != "duplicate"]
        row["flags_json"] = json.dumps(flags, ensure_ascii=False)
        row["group_id"] = None
        row["reason"] = DUP_TAG_RE.sub("", row["reason"])
        if row["reason"].startswith("连续重复画面"):
            row["reason"] = "画面可用（恢复重复分组前状态）"
            row["status"] = "selected" if (row["score"] or 0.0) >= scoring["review_score"] \
                and not ({"black", "overexposed", "blurry", "no_frame"} & set(flags)) else "review"
    by_asset: dict[str, list[dict]] = {}
    for row in rows:
        by_asset.setdefault(row["asset_id"], []).append(row)
    for asset, items in by_asset.items():
        items.sort(key=lambda r: r["start_us"])
        group: list[dict] = []
        group_no = 0
        for row in items:
            fp = row["_features"]["fingerprint"]
            if group and fingerprint_distance(fp, group[-1]["_features"]["fingerprint"]) <= threshold:
                group.append(row)
            else:
                _finalize_group(group, group_no, asset, min_windows)
                group_no += 1
                group = [row]
        _finalize_group(group, group_no, asset, min_windows)
    return rows


DUP_TAG_RE = re.compile(r"；?重复组代表\(\d+窗\)")


def _finalize_group(group: list[dict], group_no: int, asset: str, min_windows: int = 2) -> None:
    if len(group) < max(2, min_windows):
        return
    representative = max(group, key=lambda r: (r["score"] or 0.0, r["_features"]["sharpness"]))
    gid = f"g{asset[-6:]}-{group_no:04d}"
    for row in group:
        row["group_id"] = gid
        flags = json.loads(row["flags_json"])
        base_reason = DUP_TAG_RE.sub("", row["reason"])
        if row is representative:
            # 重复检测会随重跑幂等执行，不累积历史标记
            row["status"] = "selected" if row["status"] != "review" else "review"
            row["reason"] = f"{base_reason}；重复组代表({len(group)}窗)"
            if "duplicate" in flags:
                flags.remove("duplicate")
        else:
            row["status"] = "rejected"
            row["reason"] = f"连续重复画面，保留同组代表 {format_tc(representative['start_us'])}"
            if "duplicate" not in flags:
                flags.append("duplicate")
        row["flags_json"] = json.dumps(flags, ensure_ascii=False)


def merge_candidates(rows: list[dict]) -> list[dict]:
    """合并同一原片内相邻且连续的入选窗口；跨文件不合并。"""
    by_asset: dict[str, list[dict]] = {}
    for row in rows:
        if row["status"] == "selected":
            by_asset.setdefault(row["asset_id"], []).append(row)
    merged: list[dict] = []
    for aid, items in by_asset.items():
        items.sort(key=lambda r: r["start_us"])
        cur: dict | None = None
        for row in items:
            if cur and row["start_us"] == cur["end_us"]:
                cur["end_us"] = row["end_us"]
                cur["score"] = round(max(cur["score"], row["score"] or 0.0), 4)
                cur["window_ids"].append(row["window_id"])
                cur["reason"] = cur["reason"] + "；" + row["reason"]
            else:
                if cur:
                    merged.append(cur)
                cur = {
                    "asset_id": aid,
                    "root_id": row["root_id"],
                    "relpath": row["relpath"],
                    "start_us": row["start_us"],
                    "end_us": row["end_us"],
                    "score": row["score"] or 0.0,
                    "reason": row["reason"],
                    "window_ids": [row["window_id"]],
                }
        if cur:
            merged.append(cur)
    return merged


def row_from_window(relpath: str, start_us: int, end_us: int, version: str,
                    features: dict, score: float, status: str, reason: str,
                    flags: list[str], group_id: str | None = None,
                    aid: str = "", root_id: str = "") -> dict:
    return {
        "window_id": window_id(aid, start_us, version),
        "asset_id": aid,
        "root_id": root_id,
        "relpath": relpath,
        "start_us": start_us,
        "end_us": end_us,
        "analysis_version": version,
        "status": status,
        "flags_json": json.dumps(flags, ensure_ascii=False),
        "score": score,
        "group_id": group_id,
        "reason": reason,
        "features_json": json.dumps(features, ensure_ascii=False),
        "_features": features,
    }


def strip_private(row: dict) -> dict:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def stream_analyze_asset(path: Path, relpath: str, duration_us: int,
                         start_us: int, config: dict, version: str,
                         aid: str = "", root_id: str = "",
                         log: logging.Logger = LOG):
    """逐素材一次 FFmpeg 调用，按窗口流式产出特征；不落全量帧、不驻留全量内存。"""
    a = config["analysis"]
    sample_fps = float(a["sample_fps"])
    window_sec = float(a["window_sec"])
    aw, ah = int(a["analysis_width"]), int(a["analysis_height"])
    frame_size = aw * ah * 3
    window_us = round(window_sec * 1_000_000)
    if not (window_us > 0 and sample_fps > 0 and aw > 0 and ah > 0):
        raise ValueError("分析窗口、采样率及采样尺寸必须大于零")
    cmd = [FFMPEG, "-nostdin", "-hide_banner", "-nostats", "-loglevel", "error"]
    if start_us > 0:
        cmd += ["-ss", f"{start_us / 1_000_000:.6f}"]
    # fps 滤镜已生成等间隔采样。按采样序号换算微秒，避免逐帧累加舍入误差。
    cmd += ["-i", str(path), "-map", "0:v:0",
            "-vf", f"fps={sample_fps}:round=up,scale={aw}:{ah}:force_original_aspect_ratio=decrease:"
                   f"force_divisible_by=2,pad={aw}:{ah},setsar=1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    chunk, times = [], []
    w_start = start_us

    def finish_window():
        w_end = min(duration_us, w_start + window_us)
        features = extract_features(chunk, times, config)
        score, status, reason, flags = score_window(features, config["scoring"])
        return row_from_window(relpath, w_start, w_end, version, features,
                               score, status, reason, flags, aid=aid, root_id=root_id), w_end

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None
    try:
        index = 0
        while True:
            raw = proc.stdout.read(frame_size)
            if not raw:
                break
            if len(raw) != frame_size:
                raise ValueError("FFmpeg 返回了不完整的采样帧")
            t = start_us + round(index * 1_000_000 / sample_fps)
            index += 1
            if t >= duration_us:
                continue
            if t >= w_start + window_us:
                yield finish_window()
                chunk.clear()
                times.clear()
                w_start = t // window_us * window_us
            chunk.append(np.frombuffer(raw, dtype=np.uint8).reshape((ah, aw, 3)))
            times.append(t)
        rc = proc.wait()
        if rc or not chunk:
            raise ValueError(f"FFmpeg 解码失败或没有采样帧（退出码 {rc}）")
        yield finish_window()
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def analyze_work(work: Path, config: dict, version: str, force: bool = False) -> dict:
    """分析全部有效素材，按批写库并支持断点恢复与缓存复用。"""
    from contextlib import closing

    require_ffmpeg()
    db_path = work / "catalog.sqlite"
    if not db_path.is_file():
        raise ValueError("未找到 catalog.sqlite，请先执行 ingest")
    started = time.perf_counter()
    stats = {"assets": 0, "reused": 0, "failed": 0, "windows": 0,
             "total_duration_us": 0, "cached_duration_us": 0, "cache_bytes": 0}
    with closing(open_catalog(work)) as db:
        roots = get_roots_map(db)
        media = get_media(db)
        failed_media = get_failed_media(db)
        if not media:
            raise ValueError("catalog.sqlite 中没有可用素材，请先执行 ingest")
        cfg_hash = config_hash(config)
        batch_size = max(1, int(config["analysis"]["batch_windows"]))
        context = max(1, int(config["analysis"]["context_windows"]))
        window_us = int(round(config["analysis"]["window_sec"] * 1_000_000))
        for item in media:
            relpath, duration = item["relpath"], item["duration_us"]
            aid, rid = item["asset_id"], item["root_id"]
            path = roots.get(rid, primary_root(db)) / relpath
            stats["assets"] += 1
            stats["total_duration_us"] += duration
            if not path.is_file():
                stats["failed"] += 1
                LOG.error("原片缺失：%s", relpath)
                save_batch(db, aid, cfg_hash, [], 0, "", "原片缺失")
                continue
            fingerprint = file_fingerprint(path)
            prior = get_progress(db, aid, cfg_hash)
            if not force and prior and not prior["error"] and prior["fingerprint"] == fingerprint \
                    and prior["completed_until_us"] >= duration:
                stats["reused"] += 1
                stats["cached_duration_us"] += duration
                LOG.info("复用缓存：%s", relpath)
                continue
            resume_us = 0 if force or prior is None or prior["error"] or prior["fingerprint"] != fingerprint \
                else max(0, prior["completed_until_us"] - context * window_us)
            if resume_us > 0:
                LOG.info("断点继续：%s 从 %s 起", relpath, format_tc(resume_us))
            batch: list[dict] = []
            tail = resume_us
            try:
                for row, end_us in stream_analyze_asset(
                        path, relpath, duration, resume_us, config, version,
                        aid=aid, root_id=rid):
                    if row["start_us"] < resume_us:
                        continue
                    batch.append(strip_private(row))
                    tail = max(tail, end_us)
                    if len(batch) >= batch_size:
                        save_batch(db, aid, cfg_hash, batch, tail, fingerprint)
                        stats["windows"] += len(batch)
                        batch.clear()
                save_batch(db, aid, cfg_hash, batch, duration, fingerprint)
                stats["windows"] += len(batch)
                LOG.info("分析完成：%s (%s)", relpath, format_tc(duration))
            except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                stats["failed"] += 1
                LOG.error("素材失败，继续处理其余：%s -> %s", relpath, exc)
                save_batch(db, aid, cfg_hash, batch, tail, fingerprint, str(exc)[:500])
        stats["ingest_failed"] = len(failed_media)
        rows = get_analysis_rows(db, version)
    stats["elapsed_s"] = round(time.perf_counter() - started, 2)
    stats["cache_bytes"] = _dir_size(work / "cache") + (db_path.stat().st_size if db_path.exists() else 0)
    return stats, rows


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


# ---------- 审片串片与输出 ----------

def _fit_filter(w: int, h: int) -> str:
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")


def _filter_path(path: str) -> str:
    """FFmpeg filtergraph 中 Windows 盘符冒号需要转义。"""
    return path.replace("\\", "/").replace(":", "\\:")


def _drawtext(font: str | None, label_file: Path, font_size: int) -> str:
    if font:
        font_arg = f"fontfile='{_filter_path(font)}':"
    else:
        font_arg = ""
    static = f"expansion=none:textfile='{_filter_path(label_file.as_posix())}'"
    common = f"{font_arg}fontsize={font_size}:box=1:boxcolor=black@0.6"
    return (f",drawtext={common}:fontcolor=white:{static}:x=12:y=12"
            f",drawtext={common}:fontcolor=yellow:text='%{{pts\\:hms}}':x=12:y={12 + font_size + 8}")


def _probe_frames(path: Path) -> int:
    out = subprocess.check_output([
        FFPROBE, "-v", "error", "-select_streams", "V:0",
        "-show_entries", "stream=nb_frames", "-of", "default=noprint_wrappers=1:nokey=1",
        str(path)], text=True).strip()
    return int(out) if out.isdigit() else 0


def render_selects(root: Path, candidates: list[dict], work: Path, config: dict) -> dict:
    """生成带文件名与原片时间码的审片串片，以及逐段帧映射。"""
    require_ffmpeg()
    prof = config["selects"]
    w, h = int(prof["size"][0]), int(prof["size"][1])
    fps = f"{prof['fps_num']}/{prof['fps_den']}"
    font = pick_font(config)
    font_size = int(prof["font_size"])
    review_dir = work / "review" / "r001"
    review_dir.mkdir(parents=True, exist_ok=True)
    import hashlib as _hashlib
    from contextlib import closing
    with closing(open_catalog(work)) as db:
        roots_map = get_roots_map(db)
    sources = {roots_map.get(c.get('root_id'), root) / c['relpath'] for c in candidates}
    stamps = {str(src): file_fingerprint(src) if src.is_file() else None for src in sources}
    signature = _hashlib.sha256(json.dumps({
        'config_hash': config_hash(config), 'candidates': candidates,
        'profile': prof, 'font': font, 'sources': stamps,
    }, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:24]
    existing_map = review_dir / 'selects_map.json'
    if existing_map.is_file() and (review_dir / 'selects.mp4').is_file():
        try:
            old = json.loads(existing_map.read_text(encoding='utf-8-sig'))
            if (isinstance(old, dict) and old.get('signature') == signature
                    and old.get('video_stamp') == file_fingerprint(review_dir / 'selects.mp4')
                    and old.get('segments')):
                validate_selects_map(old)
                LOG.info('复用审片串片缓存：%s', existing_map)
                return old
        except (ValueError, OSError, AttributeError, TypeError, InvalidInputError):
            pass
    segments: list[dict] = []
    if not candidates:
        raise ValueError("没有可用候选镜头，保留旧版审片结果，请检查失败与复核清单")
    with tempfile.TemporaryDirectory(prefix="ffselects_") as tmp:
        tmpdir = Path(tmp)
        names: list[str] = []
        for idx, cand in enumerate(candidates):
            relpath = cand["relpath"]
            base = roots_map.get(cand.get("root_id"), root)
            source = base / relpath
            if not source.is_file():
                LOG.warning("候选原片缺失，跳过：%s", relpath)
                continue
            in_us, out_us = cand["start_us"], cand["end_us"]
            aid = cand.get("asset_id") or asset_id(root, relpath)
            alias = Path(relpath).parent.as_posix()
            alias = "" if alias == "." else alias + "/"
            label = (f"{alias}{source.name}  [{format_tc(in_us)} - {format_tc(out_us)}]"
                     if font else f"{aid}")
            label_file = tmpdir / f"label_{idx:04d}.txt"
            label_file.write_text(label, encoding="utf-8")
            part = tmpdir / f"part_{idx:04d}.mp4"
            vf = (f"fps={fps},setpts=PTS+{in_us / 1_000_000:.6f}/TB,"
                  f"{_fit_filter(w, h)}{_drawtext(font, label_file, font_size)},"
                  f"setpts=PTS-STARTPTS")
            subprocess.run([
                FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-ss", f"{in_us / 1_000_000:.6f}", "-i", str(source),
                "-t", f"{(out_us - in_us) / 1_000_000:.6f}",
                "-map", "0:v:0", "-an", "-vf", vf,
                "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-r", fps, str(part)], check=True)
            frames = _probe_frames(part)
            first = segments[-1]["end_frame"] if segments else 0
            segments.append({
                "asset_id": aid,
                "relpath": relpath,
                "src_in_us": in_us,
                "src_out_us": out_us,
                "first_frame": first,
                "end_frame": first + frames,
                "score": cand["score"],
                "reason": cand["reason"],
            })
            names.append(f"file '{part.as_posix()}'")
        if not segments:
            raise ValueError("所有候选原片均缺失或无法编码")
        listing = tmpdir / "list.txt"
        listing.write_text("\n".join(names) + "\n", encoding="utf-8")
        merged = tmpdir / "selects.mp4"
        subprocess.run([
            FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
            "-movflags", "+faststart", str(merged)], check=True)
        target = review_dir / "selects.mp4"
        tmp_out = target.with_suffix(".mp4.tmp")
        shutil.copyfile(merged, tmp_out)
        tmp_out.replace(target)
    map_data = {
        "schema": 1,
        "project_id": work.name,
        "data_version": config["analysis"]["analysis_version"],
        "profile": {"size": [w, h], "fps_num": prof["fps_num"], "fps_den": prof["fps_den"]},
        "font": font or "short_id",
        "signature": signature,
        "video_stamp": file_fingerprint(target),
        "segments": segments,
    }
    validate_selects_map(map_data)
    write_json_atomic(review_dir / "selects_map.json", map_data)
    return map_data


def _map_position(row: dict, segments: list[dict], fps: float) -> tuple[str, str]:
    for seg in segments:
        if seg["asset_id"] == row["asset_id"] and row["start_us"] < seg["src_out_us"] \
                and row["end_us"] > seg["src_in_us"]:
            first = seg["first_frame"] + round((max(row["start_us"], seg["src_in_us"])
                                                - seg["src_in_us"]) * fps / 1_000_000)
            end = seg["first_frame"] + round((min(row["end_us"], seg["src_out_us"])
                                              - seg["src_in_us"]) * fps / 1_000_000)
            return str(first), str(end)
    return "", ""


def write_review_csv(rows: list[dict], map_data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fps = map_data["profile"]["fps_num"] / map_data["profile"]["fps_den"]
    segments = map_data["segments"]
    fields = ["window_id", "asset_id", "relpath", "start_us", "end_us", "status",
              "flags", "score", "group_id", "reason", "selects_first_frame", "selects_end_frame"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            first, end = _map_position(row, segments, fps)
            writer.writerow({
                "window_id": row.get("window_id") or f"{row.get('asset_id', '')}:{row['start_us']}",
                "asset_id": row.get("asset_id") or asset_id(row.get("root_id") or "", row["relpath"]),
                "relpath": row["relpath"],
                "start_us": row["start_us"],
                "end_us": row["end_us"],
                "status": row["status"],
                "flags": json.dumps(json.loads(row["flags_json"]), ensure_ascii=False),
                "score": row["score"],
                "group_id": row["group_id"] or "",
                "reason": row["reason"],
                "selects_first_frame": first,
                "selects_end_frame": end,
            })


def write_analysis_report(stats: dict, rows: list[dict], candidates: list[dict],
                          work: Path, config: dict, version: str,
                          timings: dict | None = None) -> dict:
    total = max(1, stats["total_duration_us"])
    selected = sum(c["end_us"] - c["start_us"] for c in candidates)
    timings = timings or {}
    analysis_s = stats["elapsed_s"]
    selection_s = timings.get("selection_s")
    render_s = timings.get("render_s")
    ingest_s = timings.get("ingest_s")
    stages = [v for v in (ingest_s, analysis_s, selection_s, render_s) if v is not None]
    total_s = round(sum(stages), 2) if stages else analysis_s
    report = {
        "schema": 1,
        "project_id": work.name,
        "analysis_version": version,
        "config_hash": config_hash(config),
        "assets": stats["assets"],
        "cached_assets": stats["reused"],
        "failed_assets": stats["failed"],
        "ingest_failed_assets": stats.get("ingest_failed", 0),
        "total_duration_s": round(stats["total_duration_us"] / 1_000_000, 3),
        "selected_duration_s": round(selected / 1_000_000, 3),
        "compression_ratio": round(selected / total, 4),
        "windows": len(rows),
        "status_counts": {s: sum(1 for r in rows if r["status"] == s)
                          for s in ("selected", "review", "rejected", "failed")},
        # 分阶段统计：未发生的阶段为 null，避免把分析速度当作完整处理速度
        "ingest_elapsed_s": ingest_s,
        "analysis_elapsed_s": analysis_s,
        "selection_elapsed_s": selection_s,
        "render_elapsed_s": render_s,
        "total_elapsed_s": total_s,
        "elapsed_s": analysis_s,  # 兼容旧字段
        "cache_reuse_s": round(stats["cached_duration_us"] / 1_000_000, 3),
        "cache_bytes": stats["cache_bytes"],
    }
    write_json_atomic(work / "analysis_report.json", report)
    return report


def run_selects(work: Path, config_path: Path | None = None, force: bool = False,
                verbose: bool = False, timings: dict | None = None) -> dict:
    """完整 M1b 流程：分析 → 重复分组 → 候选合并 → 审片输出 → 复核表与报告。"""
    from contextlib import closing

    config = load_config(work, config_path)
    version = config["analysis"]["analysis_version"]
    started = time.perf_counter()
    stats, rows = analyze_work(work, config, version, force=force)
    for row in rows:
        row["_features"] = json.loads(row["features_json"])
    detect_duplicates(rows, config["scoring"])
    selection_s = round(time.perf_counter() - started - stats["elapsed_s"], 2)
    # 分组结果写回数据库，保证重跑与复核表一致
    with closing(open_catalog(work)) as db:
        save_analysis_status(db, [strip_private(r) for r in rows])
    candidates = merge_candidates(rows)
    with closing(open_catalog(work)) as db:
        root = primary_root(db)
    render_started = time.perf_counter()
    map_data = render_selects(root, candidates, work, config)
    render_s = round(time.perf_counter() - render_started, 2)
    review_dir = work / "review" / "r001"
    write_review_csv(rows, map_data, review_dir / "review.csv")
    merged_timings = dict(timings or {}, selection_s=selection_s, render_s=render_s)
    report = write_analysis_report(stats, rows, candidates, work, config, version, merged_timings)
    LOG.info("M1b 完成：%d 段候选，精选 %.2fs / 总计 %.2fs（%.1f%%），总耗时 %.2fs",
             len(candidates), report["selected_duration_s"], report["total_duration_s"],
             report["compression_ratio"] * 100, report["total_elapsed_s"])
    return {"map": map_data, "report": report, "candidates": candidates}
