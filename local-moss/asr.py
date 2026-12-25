"""Local MOSS ASR via transcribe.cpp (GGUF, Vulkan/CUDA/CPU).

Long audio is split into chunks on low-energy (silence) boundaries and
transcribed through one reused Model/Session, so KV cache stays bounded.

Usage:
    .venv/Scripts/python.exe asr.py <audio.wav|mp3|...> [--lang zh|en] [--cpu]
    .venv/Scripts/python.exe asr.py meeting.wav --lang zh --chunk 30 --out meeting.srt
    .venv/Scripts/python.exe asr.py meeting.wav --lang zh --out meeting.json

Importable API:
    from asr import transcribe_file
    result = transcribe_file("meeting.wav", lang="zh")
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field

import numpy as np
import soundfile as sf
import transcribe_cpp as tc

SAMPLE_RATE = 16000
MODEL = "MOSS-Transcribe-Diarize-Q8_0.gguf"
DEFAULT_CHUNK_SEC = 30.0
MIN_CHUNK_SEC = 5.0
SILENCE_SEARCH_SEC = 2.0
FRAME_MS = 20


@dataclass
class Piece:
    start_ms: int
    end_ms: int
    text: str
    segments: list[dict] = field(default_factory=list)
    speaker_turns: list[dict] = field(default_factory=list)


@dataclass
class Transcript:
    audio: str
    duration_ms: int
    chunk_sec: float
    device: str
    elapsed_sec: float
    text: str
    chunks: list[Piece] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def load_pcm16k(path: str) -> np.ndarray:
    """Read any supported audio file as 16 kHz mono float32 PCM."""
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = data.mean(axis=1) if data.shape[1] > 1 else data[:, 0]
    if sr != SAMPLE_RATE:
        n = int(round(len(mono) * SAMPLE_RATE / sr))
        mono = np.interp(
            np.linspace(0, len(mono) - 1, n), np.arange(len(mono)), mono
        ).astype(np.float32)
    return np.ascontiguousarray(mono, dtype=np.float32)


def find_cut_points(
    pcm: np.ndarray,
    chunk_sec: float,
    search_sec: float = SILENCE_SEARCH_SEC,
    min_chunk_sec: float = MIN_CHUNK_SEC,
) -> list[int]:
    """Return chunk boundaries (sample indices), snapped to the quietest 20 ms frame."""
    total = len(pcm)
    chunk_samples = int(chunk_sec * SAMPLE_RATE)
    min_samples = int(min_chunk_sec * SAMPLE_RATE)
    if total <= chunk_samples:
        return [0, total]

    frame = int(FRAME_MS * SAMPLE_RATE / 1000)
    n_frames = total // frame
    rms = np.sqrt(np.mean(pcm[: n_frames * frame].reshape(n_frames, frame) ** 2, axis=1) + 1e-12)

    raw = [0]
    target = chunk_samples
    while target < total:
        lo = max(raw[-1] + frame, target - int(search_sec * SAMPLE_RATE))
        hi = min(total - frame, target + int(search_sec * SAMPLE_RATE))
        f_lo, f_hi = lo // frame, hi // frame
        if f_hi <= f_lo:
            cut = target
        else:
            # Penalise cuts drifting far from the target so chunks stay near chunk_sec.
            win = rms[f_lo:f_hi]
            dist = np.abs(np.arange(f_lo, f_hi) * frame - target) / max(frame, 1)
            cut_frame = f_lo + int(np.argmin(win + 0.002 * dist))
            cut = cut_frame * frame
        raw.append(cut)
        target = cut + chunk_samples
    raw.append(total)

    # Drop cuts that would leave a tiny trailing fragment (a common source of hallucination).
    out = [0]
    for cut in raw[1:-1]:
        if cut - out[-1] >= min_samples and total - cut >= min_samples:
            out.append(cut)
    out.append(total)
    return out


def join_text(parts: list[str]) -> str:
    """Join segments without adding spaces between CJK characters."""
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and re.match(r"[A-Za-z0-9]$", out[-1]) and re.match(r"^[A-Za-z0-9]", part):
            out += " "
        out += part
    return out


def _row_dict(obj) -> dict:
    return {k: v for k, v in vars(obj).items() if not k.startswith("_")} if hasattr(obj, "__dict__") else {}


def transcribe_file(
    path: str,
    *,
    lang: str | None = None,
    cpu: bool = False,
    model_path: str = MODEL,
    chunk_sec: float = DEFAULT_CHUNK_SEC,
    min_chunk_sec: float = MIN_CHUNK_SEC,
    silence_search_sec: float = SILENCE_SEARCH_SEC,
    diarize: bool = True,
    speaker_mode: str = "global",
    verbose: bool = True,
) -> Transcript:
    """Transcribe audio of arbitrary length with bounded GPU memory."""
    pcm = load_pcm16k(path)
    duration_ms = int(round(len(pcm) / SAMPLE_RATE * 1000))
    bounds = find_cut_points(pcm, chunk_sec, silence_search_sec, min_chunk_sec)

    t0 = time.perf_counter()
    with tc.Model(model_path, backend="cpu" if cpu else "auto") as model:
        device = model.device.name
        if verbose:
            print(f"backends: {[b.name + '(' + b.kind + ')' for b in tc.backends()]}", flush=True)
            print(f"model loaded on: {device} | {time.perf_counter() - t0:.2f}s", flush=True)
            print(f"audio: {path} | {duration_ms / 1000:.2f}s | {len(bounds) - 1} chunk(s) x {chunk_sec:g}s", flush=True)

        speaker_map: dict[int, int] = {}
        next_global = 1
        pieces: list[Piece] = []

        with model.session() as session:
            for i, (s0, s1) in enumerate(zip(bounds, bounds[1:]), 1):
                offset_ms = int(round(s0 / SAMPLE_RATE * 1000))
                t1 = time.perf_counter()
                res = session.run(
                    pcm[s0:s1],
                    language=lang,
                    diarize="on" if diarize else "off",
                    timestamps="segment",
                )
                dt = time.perf_counter() - t1
                segs: list[dict] = []
                for seg in getattr(res, "segments", []) or []:
                    d = _row_dict(seg)
                    d["t0_ms"] = int(d.get("t0_ms", 0)) + offset_ms
                    d["t1_ms"] = int(d.get("t1_ms", 0)) + offset_ms
                    spk = d.get("speaker_id", 0)
                    if speaker_mode == "global" and spk:
                        if spk not in speaker_map:
                            speaker_map[spk] = next_global
                            next_global += 1
                        d["speaker_id"] = speaker_map[spk]
                    elif speaker_mode == "off":
                        d["speaker_id"] = 0
                    segs.append(d)

                turns = []
                for spk in getattr(res, "speaker_turns", []) or []:
                    d = _row_dict(spk)
                    for key in ("t0_ms", "t1_ms", "start_ms", "end_ms"):
                        if isinstance(d.get(key), (int, float)):
                            d[key] = int(d[key]) + offset_ms
                    turns.append(d)

                piece = Piece(
                    start_ms=offset_ms,
                    end_ms=int(round(s1 / SAMPLE_RATE * 1000)),
                    text=res.text,
                    segments=segs,
                    speaker_turns=turns,
                )
                pieces.append(piece)
                if verbose:
                    chunk_len = (s1 - s0) / SAMPLE_RATE
                    print(
                        f"  [{i}/{len(bounds) - 1}] {offset_ms / 1000:.1f}-{piece.end_ms / 1000:.1f}s "
                        f"| {dt:.2f}s ({chunk_len / max(dt, 1e-6):.1f}x) | {len(segs)} seg(s)",
                        flush=True,
                    )

    text = join_text([p.text for p in pieces])
    return Transcript(
        audio=path,
        duration_ms=duration_ms,
        chunk_sec=chunk_sec,
        device=device,
        elapsed_sec=time.perf_counter() - t0,
        text=text,
        chunks=pieces,
    )


def _ts(ms: int) -> str:
    h, rem = divmod(int(ms), 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_srt(result: Transcript) -> str:
    blocks = []
    idx = 1
    for piece in result.chunks:
        for seg in piece.segments:
            t0, t1 = int(seg.get("t0_ms", 0)), int(seg.get("t1_ms", 0))
            spk = seg.get("speaker_id", 0)
            body = seg.get("text", "")
            label = f"[S{spk:02d}] " if spk else ""
            blocks.append(f"{idx}\n{_ts(t0)} --> {_ts(t1)}\n{label}{body}\n")
            idx += 1
    return "\n".join(blocks)


def main() -> None:
    ap = argparse.ArgumentParser(description="Local MOSS ASR with automatic long-audio chunking")
    ap.add_argument("audio")
    ap.add_argument("--lang", default=None, choices=["zh", "en"])
    ap.add_argument("--cpu", action="store_true", help="force CPU backend")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--chunk", type=float, default=DEFAULT_CHUNK_SEC, help="max seconds per chunk (default: 30)")
    ap.add_argument("--min-chunk", type=float, default=MIN_CHUNK_SEC, help="merge chunks shorter than N seconds (default: 5)")
    ap.add_argument("--silence-search", type=float, default=SILENCE_SEARCH_SEC,
                    help="snap cut points to quietest frame within +/- N seconds (0 to disable)")
    ap.add_argument("--speaker-mode", default="global", choices=["global", "local", "off"],
                    help="global: renumber speakers across chunks; local: keep per-chunk ids; off: no diarization")
    ap.add_argument("--out", default=None, help="write .txt / .srt / .json")
    ap.add_argument("--quiet", action="store_true", help="suppress progress output")
    args = ap.parse_args()

    result = transcribe_file(
        args.audio,
        lang=args.lang,
        cpu=args.cpu,
        model_path=args.model,
        chunk_sec=args.chunk,
        min_chunk_sec=args.min_chunk,
        silence_search_sec=args.silence_search,
        diarize=args.speaker_mode != "off",
        speaker_mode=args.speaker_mode,
        verbose=not args.quiet,
    )

    if not args.quiet:
        print(f"\n--- elapsed {result.elapsed_sec:.2f}s "
              f"({result.duration_ms / 1000 / max(result.elapsed_sec, 1e-6):.2f}x realtime) ---")
        print("TEXT:", result.text)
        for piece in result.chunks:
            for seg in piece.segments:
                print("SEG:", seg)
        for piece in result.chunks:
            for spk in piece.speaker_turns:
                print("SPK:", spk)

    if args.out:
        ext = args.out.rsplit(".", 1)[-1].lower()
        if ext == "srt":
            content = format_srt(result)
        elif ext == "json":
            content = json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
        else:
            content = result.text
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(content)
        if not args.quiet:
            print(f"written: {args.out}")


if __name__ == "__main__":
    main()
