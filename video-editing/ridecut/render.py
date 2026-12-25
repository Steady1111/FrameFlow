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
        # 本次编码的私有片段可能已经写入文件，-n 会阻止 CPU 重试。
        Path(args[-1]).unlink(missing_ok=True)
        ff(*cleaned)


def _verify_output(path: Path) -> None:
    subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                    "-of", "json", str(path)], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                    "-f", "null", "-"], check=True, capture_output=True)


def _frame_count(path: Path) -> int:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "V:0",
        "-show_entries", "stream=nb_frames", "-of",
        "default=noprint_wrappers=1:nokey=1", str(path)], text=True,
        stderr=subprocess.PIPE).strip()
    return int(out) if out.isdigit() else 0


def _cached_frames(path: Path | None) -> int:
    if not path or not path.is_file():
        return 0
    try:
        # faststart 的帧数在文件头，文件截断后仍可能读到原帧数。
        result = subprocess.run([
            "ffprobe", "-v", "error", "-select_streams", "V:0", "-count_packets",
            "-show_entries", "stream=nb_frames,nb_read_packets", "-of",
            "default=noprint_wrappers=1:nokey=1", str(path)
        ], check=True, capture_output=True)
        counts = result.stdout.split()
        if not result.stderr and len(counts) == 2 and counts[0].isdigit() and counts[0] == counts[1]:
            return int(counts[0])
    except subprocess.CalledProcessError:
        pass
    LOG.warning("片段缓存不完整，重新渲染：%s", path)
    return 0


def _publish(src: Path, dest: Path) -> None:
    """同盘原子发布，目标在编码期间出现也绝不替换。"""
    if os.name == "nt":
        os.rename(src, dest)
    else:
        os.link(src, dest)


def render_timeline(shots: list, profile: dict, output: Path, *,
                    audio_mode: str = "keep", vcodec: str = "auto",
                    crf: int = 20, preset: str = "veryfast",
                    gpu_fallback: bool = True, music: Path | None = None,
                    cache_dir: Path | None = None, revision: int = 1,
                    project_id: str | None = None) -> dict:
    """按输出规格渲染镜头列表，返回按实际编码帧数生成的播放位置映射。"""
    prof = validate_profile(profile)
    w, h = prof["size"]
    fps = f"{prof['fps_num']}/{prof['fps_den']}"
    if not shots:
        raise RenderError("镜头列表为空")
    map_path = output.with_name(output.stem + "_map.json")
    if output.exists() or map_path.exists():
        raise RenderError(f"输出或映射已存在，禁止覆盖：{output}")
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

    try:
        with tempfile.TemporaryDirectory(prefix="ffrender_", dir=output.parent) as tmp:
            folder = Path(tmp).resolve()
            tmp_out = folder / "publish.mp4"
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
                        "parts-v2", source, start, duration, w, h, fps, requested, crf, cpu_preset,
                        keep_audio, str(music or ''), file_fingerprint(src_path)
                    )).encode('utf-8')).hexdigest()[:24]
                    cached = Path(cache_dir).absolute() / (key + '.mp4')
                frames = _cached_frames(cached)
                if not frames:
                    part = folder / f"{i:04d}.mp4"
                    vf = f"{fit(w, h)},fps={fps}"
                    need_silence = keep_audio and not has_audio(src_path)
                    # 所有 -i 输入必须先声明，再统一列出 -map 与输出选项
                    cmd = ["-ss", f"{start:.6f}", "-i", source]
                    if need_silence:
                        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                    # -t 必须是输出选项，否则只限制补入的静音，视频会一直播放到片尾。
                    cmd += ["-t", f"{duration:.6f}"]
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
                    frames = _frame_count(part)
                    if not frames:
                        raise RenderError(f"镜头没有可输出的视频帧：{source}")
                    if cached is not None:
                        cached.parent.mkdir(parents=True, exist_ok=True)
                        with tempfile.TemporaryDirectory(dir=cached.parent) as staging:
                            tmp_c = Path(staging) / cached.name
                            shutil.copyfile(part, tmp_c)
                            os.replace(tmp_c, cached)
                else:
                    part = cached
                    reused_parts += 1
                segments.append({
                    "clip_id": getattr(shot, "clip_id", f"c{i + 1:04d}"),
                    "first_frame": first_frame,
                    "end_frame": first_frame + frames,
                    "src_in_us": round(start * 1_000_000),
                })
                first_frame += frames
                escaped = part.as_posix().replace("'", "'\\''")
                names.append(f"file '{escaped}'")
            listing = folder / "list.txt"
            listing.write_text("\n".join(names) + "\n", encoding="utf-8")
            rough = folder / "concat.mp4"
            ff("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", rough)
            if music:
                ff("-i", rough, "-stream_loop", "-1", "-i", str(music),
                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                   "-shortest", "-movflags", "+faststart", tmp_out)
            else:
                tmp_out = rough
            _verify_output(tmp_out)
            mapping = {
                "schema": 1,
                "project_id": project_id or output.parent.name,
                "revision": revision,
                "render_id": output.stem,
                "fps_num": prof["fps_num"],
                "fps_den": prof["fps_den"],
                "size": prof["size"],
                "segments": segments,
                "reused_parts": reused_parts,
                "output": str(output),
            }
            tmp_map = folder / "map.json"
            tmp_map.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _publish(tmp_map, map_path)
            try:
                _publish(tmp_out, output)
            except OSError:
                map_path.unlink(missing_ok=True)
                raise
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RenderError(f"渲染或发布失败：{exc}") from exc
    print(output)
    return mapping


def render(shots, size, output, music=None):
    """兼容旧 CLI 签名：默认 30 fps、由 size 决定画幅、CPU 编码。"""
    profile = {"size": list(size), "fps_num": 30, "fps_den": 1}
    return render_timeline(shots, profile, Path(output), music=music)
