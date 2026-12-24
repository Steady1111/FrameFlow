"""FFmpeg 执行封装：接受已校验的镜头列表与输出规格，生成 MP4 与播放位置映射。

默认 CPU 编码；GPU 编码按配置启用并在失败时回退 CPU。
输出先写同盘临时文件，探测与完整解码校验通过后才原子发布，禁止覆盖已有成片。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .common import RenderError
from .contracts import validate_profile
from .legacy import fit, run as ff

LOG = logging.getLogger("ridecut")


def _shot_range(shot) -> tuple[float, float, str]:
    if hasattr(shot, "in_us") and hasattr(shot, "out_us"):
        return shot.in_us / 1_000_000, (shot.out_us - shot.in_us) / 1_000_000, str(shot.source)
    return float(shot.start), float(shot.duration), str(shot.source)


def has_audio(path: Path) -> bool:
    out = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True)
    return bool(out.stdout.strip())


def _encode_cli(args: list[str], vcodec: str, fallback: bool) -> None:
    """按配置调用 CPU 或 GPU 编码；GPU 失败时回退 CPU。"""
    try:
        ff(*args)
    except subprocess.CalledProcessError as exc:
        if vcodec == "libx264" or not fallback:
            raise RenderError(f"FFmpeg 编码失败：{exc}") from exc
        LOG.warning("GPU 编码失败，回退 CPU libx264：%s", exc)
        base = list(args)
        # 替换 -c:v 后的编码器，清理仅 NVENC 支持的参数
        cleaned: list[str] = []
        i = 0
        while i < len(base):
            tok = base[i]
            val = base[i + 1] if i + 1 < len(base) else ""
            if tok == "-c:v":
                cleaned.extend(["-c:v", "libx264"])
                i += 2
                continue
            if tok in ("-preset", "-rc", "-cq", "-b:v", "-gpu"):
                if tok == "-preset" and val in ("p1", "p2", "p3", "p4", "p5", "p6", "p7"):
                    cleaned.extend(["-preset", "veryfast"])
                elif tok == "-cq":
                    cleaned.extend(["-crf", val])
                elif tok in ("-rc", "-gpu", "-b:v"):
                    pass  # GPU 专属参数，CPU 回退时丢弃
                else:
                    cleaned.extend([tok, val])
                i += 2
                continue
            cleaned.append(tok)
            i += 1
        ff(*cleaned)


def _verify_output(path: Path) -> None:
    subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                    "-of", "json", str(path)], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                    "-f", "null", "-"], check=True, capture_output=True)


def _frame_count(path: Path) -> int:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "V:0",
        "-show_entries", "stream=nb_frames", "-of",
        "default=noprint_wrappers=1:nokey=1", str(path)], text=True).strip()
    return int(out) if out.isdigit() else 0


def render_timeline(shots: list, profile: dict, output: Path, *,
                    audio_mode: str = "keep", vcodec: str = "auto",
                    crf: int = 20, preset: str = "veryfast",
                    gpu_fallback: bool = True, music: Path | None = None,
                    cache_dir: Path | None = None) -> dict:
    """按输出规格渲染镜头列表，返回按实际编码帧数生成的播放位置映射。"""
    prof = validate_profile(profile)
    w, h = prof["size"]
    fps = f"{prof['fps_num']}/{prof['fps_den']}"
    if not shots:
        raise RenderError("镜头列表为空")
    if output.exists():
        raise RenderError(f"输出已存在，禁止覆盖：{output}")
    if music and not music.is_file():
        raise RenderError(f"找不到音乐文件：{music}")
    if audio_mode not in ("keep", "mute"):
        raise RenderError("audio_mode 仅支持 keep / mute")
    output.parent.mkdir(parents=True, exist_ok=True)

    # vcodec=auto 时优先 CPU；仅显式配置 nvenc 才尝试 GPU
    requested = "libx264" if vcodec == "auto" else vcodec
    cpu_preset = "veryfast" if requested != "libx264" else preset
    keep_audio = audio_mode == "keep" and music is None \
        and any(has_audio(Path(_shot_range(s)[2])) for s in shots)

    tmp_out = output.with_name(output.name + ".tmp.mp4")
    try:
        with tempfile.TemporaryDirectory(prefix="ffrender_") as tmp:
            folder = Path(tmp)
            names: list[str] = []
            segments: list[dict] = []
            first_frame = 0
            reused_parts = 0
            for i, shot in enumerate(shots):
                start, duration, source = _shot_range(shot)
                src_path = Path(source)
                if not src_path.is_file():
                    raise RenderError(f'原片缺失或离线：{source}')
                cached = None
                if cache_dir is not None:
                    from .catalog import file_fingerprint
                    key = hashlib.sha256(repr((
                        source, start, duration, w, h, fps, requested, crf,
                        keep_audio, str(music or ''), file_fingerprint(src_path)
                    )).encode('utf-8')).hexdigest()[:24]
                    cached = Path(cache_dir) / (key + '.mp4')
                part = cached if (cached and cached.is_file() and _frame_count(cached) > 0) \
                    else folder / f"{i:04d}.mp4"
                if not part.exists():
                    vf = f"{fit(w, h)},fps={fps}"
                    need_silence = keep_audio and not has_audio(src_path)
                    # 所有 -i 输入必须先声明，再统一列出 -map 与输出选项
                    cmd = ["-ss", f"{start:.6f}", "-i", source, "-t", f"{duration:.6f}"]
                    if need_silence:
                        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                    if keep_audio:
                        cmd += ["-map", "0:v:0", "-map", "1:a:0" if need_silence else "0:a:0?"]
                        cmd += ["-af", "apad", "-ar", "48000", "-ac", "2",
                                "-c:a", "aac", "-b:a", "128k", "-shortest"]
                    else:
                        cmd += ["-map", "0:v:0", "-an"]
                    quality = ["-cq", str(crf)] if requested != "libx264" else ["-crf", str(crf)]
                    cmd += ["-vf", vf, "-pix_fmt", "yuv420p", "-c:v", requested,
                            *quality, "-preset", cpu_preset,
                            "-r", fps, "-movflags", "+faststart", str(part)]
                    _encode_cli(cmd, requested, gpu_fallback)
                    if cached is not None:
                        cached.parent.mkdir(parents=True, exist_ok=True)
                        tmp_c = cached.with_name(cached.name + '.tmp')
                        shutil.copyfile(part, tmp_c)
                        os.replace(tmp_c, cached)
                else:
                    reused_parts += 1
                frames = _frame_count(part)
                segments.append({
                    "clip_id": getattr(shot, "clip_id", f"c{i + 1:04d}"),
                    "first_frame": first_frame,
                    "end_frame": first_frame + frames,
                    "src_in_us": round(start * 1_000_000),
                })
                first_frame += frames
                names.append(f"file '{part.as_posix()}'")
            listing = folder / "list.txt"
            listing.write_text("\n".join(names) + "\n", encoding="utf-8")
            rough = folder / "concat.mp4"
            ff("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", rough)
            if music:
                ff("-i", rough, "-stream_loop", "-1", "-i", str(music),
                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                   "-shortest", "-movflags", "+faststart", tmp_out)
            else:
                with rough.open("rb") as src, tmp_out.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
        _verify_output(tmp_out)
        os.replace(tmp_out, output)
    except Exception:
        if tmp_out.exists():
            tmp_out.unlink()
        raise
    mapping = {
        "schema": 1,
        "project_id": output.parent.name,
        "revision": 1,
        "render_id": output.stem,
        "fps_num": prof["fps_num"],
        "fps_den": prof["fps_den"],
        "size": prof["size"],
        "segments": segments,
        "reused_parts": reused_parts,
        "output": str(output),
    }
    map_path = output.with_name(output.stem + "_map.json")
    map_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)
    return mapping


def render(shots, size, output, music=None):
    """兼容旧 CLI 签名：默认 30 fps、由 size 决定画幅、CPU 编码。"""
    profile = {"size": list(size), "fps_num": 30, "fps_den": 1}
    return render_timeline(shots, profile, Path(output), music=music)
