"""业务编排：调度分析、推荐、编排与渲染；算法与调度分离。"""
from __future__ import annotations

import logging
from pathlib import Path

from . import catalog, select
from .common import PartialFailureError, setup_logging
from .config import load_config

LOG = logging.getLogger("ridecut")


def run_ingest(source: Path, work: Path, resume: bool = False, verbose: bool = False) -> dict:
    """索引阶段：探测失败不中断其余素材，调用方按 failed 计数决定退出码。"""
    setup_logging(work, verbose)
    if not source.is_dir():
        raise ValueError(f"素材目录不存在：{source}")
    counts = catalog.ingest(source, work, resume=resume)
    LOG.info("索引完成：新增 %d，复用 %d，失败 %d",
             counts["indexed"], counts["reused"], counts["failed"])
    return counts


def run_selects(work: Path, config_path: Path | None = None,
                force: bool = False, verbose: bool = False) -> dict:
    """M1b 阶段：复用 catalog.sqlite，输出审片串片、映射、复核表与报告。"""
    setup_logging(work, verbose)
    if not (work / "catalog.sqlite").is_file():
        raise ValueError("请先执行 ingest 生成 catalog.sqlite")
    config = load_config(work, config_path)
    result = select.run_selects(work, config_path=config_path, force=force)
    report = result["report"]
    if report["failed_assets"] or report["ingest_failed_assets"]:
        LOG.warning("部分素材失败：分析失败 %d，索引失败 %d，详见 analysis_report.json",
                    report["failed_assets"], report["ingest_failed_assets"])
    return result


def run_all(source: Path, work: Path, config_path: Path | None = None,
            resume: bool = True, force: bool = False, verbose: bool = False) -> dict:
    """串联 ingest 与 selects，复用已完成的分析结果。"""
    counts = run_ingest(source, work, resume=resume, verbose=verbose)
    if counts["failed"]:
        LOG.warning("索引阶段有 %d 条素材探测失败，将继续分析可用素材", counts["failed"])
    result = run_selects(work, config_path=config_path, force=force, verbose=verbose)
    result["ingest"] = counts
    return result
