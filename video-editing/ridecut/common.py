"""统一异常、退出码、日志与进度反馈。"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_PARTIAL = 3
EXIT_DEPENDENCY = 4
EXIT_STALE = 5
EXIT_RENDER = 6


class FrameFlowError(Exception):
    code = EXIT_INVALID

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.details = details or {}


class InvalidInputError(FrameFlowError):
    code = EXIT_INVALID


class PartialFailureError(FrameFlowError):
    code = EXIT_PARTIAL


class DependencyError(FrameFlowError):
    code = EXIT_DEPENDENCY


class StaleRevisionError(FrameFlowError):
    code = EXIT_STALE


class RenderError(FrameFlowError):
    code = EXIT_RENDER


def setup_logging(work: Path | None = None, verbose: bool = False) -> logging.Logger:
    logger = logging.getLogger("ridecut")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    for handler in list(logger.handlers):
        handler.flush()
        handler.close()
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    logger.addHandler(stream)
    if work is not None:
        runs = work / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(runs / "ridecut.log", encoding="utf-8")
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    logger.propagate = False
    return logger


def close_logging() -> None:
    """释放日志文件句柄，便于 Windows 下清理临时工作目录。"""
    logger = logging.getLogger("ridecut")
    for handler in list(logger.handlers):
        handler.flush()
        handler.close()
    logger.handlers.clear()


def format_tc(us: int) -> str:
    """整数微秒转 HH:MM:SS.mmm，用于审片叠字与复核表。"""
    ms = max(0, int(us)) // 1000
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{milli:03d}"


def progress(done: int, total: int, label: str = "") -> None:
    if total <= 0:
        return
    ratio = done / total
    msg = f"\r{label} {done}/{total} ({ratio * 100:5.1f}%)"
    sys.stderr.write(msg + ("\n" if done >= total else ""))
    sys.stderr.flush()
