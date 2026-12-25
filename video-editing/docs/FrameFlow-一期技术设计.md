# FrameFlow 一期技术设计（公开同步版 v1.3）

> 本文档对齐 `develop` 分支当前实现，供公开仓库开发与验收使用。产品范围以 PRD 为准；内部访谈与私人资料不进入公开仓库。

## 1. 运行环境与技术栈

- Python 3.10+（Windows 优先，兼容 macOS/Linux）、FFmpeg / ffprobe 7.1+、NumPy、Pillow、SQLite（标准库）、HTML/CSS/原生 JS。
- 浏览器回归开发依赖 `playwright`（`requirements-dev.txt`），不参与日常运行。
- 不硬编码任何本机工具路径：工具发现顺序为工作目录 `config.json` 的 `tools` 字段 → `RIDECUT_FFMPEG` / `RIDECUT_FFPROBE` 环境变量 → 用户级配置 `~/.frameflow/tools.json`（可用 `RIDECUT_TOOLS_CONFIG` 改位置，供测试隔离）→ PATH → 项目相对目录。
- `Start-FrameFlow.cmd` 不因缺少 PATH 中的 FFmpeg 而退出；页面启动若未检测到工具会自动弹出「环境自检」，用户可直接用系统文件选择器指定 `ffmpeg` / `ffprobe` 并通过 `set_tools` 接口校验保存、立即生效。
- `python -m ridecut env` 与 `ridecut.studio` 启动、工作台「环境自检」均返回实际可执行文件路径、版本、可用编码器（`libx264/libx265/h264_nvenc`）与缺失提示。

## 2. 视频规格

| 场景 | 默认分辨率 | 默认帧率 | 说明 |
|---|---|---|---|
| 分析采样 | 320×180 | 2fps | 3 秒一窗，流式解码，低清帧不落盘 |
| 精选串片（审片） | 1280×720 | 30fps | 叠来源别名与动态原片时间码 |
| 粗剪预览 | 1280×720 | 30fps | 三段式编排结果预览 |
| 正式成片 | 1920×1080 | 60fps | 支持横/竖屏、30/60fps；回到原片编码，禁止用代理/分析流生成 |

默认保留原声（无音轨补静音），支持静音；CPU `libx264` 为默认编码器，显式选择 GPU 时失败自动回退 CPU。时间参数对外 CLI 用秒（浮点），内部与存储统一整数微秒、左闭右开 `[start_us, end_us)`。使用 `-fps_mode` 替代旧 `-vsync`。

## 3. 数据库（catalog.sqlite）

所有 SQLite SQL 集中在 `ridecut/catalog.py`（`open_catalog` / 数据访问函数），业务模块不直接执行 SQL。

- `meta(key, value)`：记录 `schema_version = 2`、`primary_root_id` 等元信息。
- `roots(root_id PK, path UNIQUE, label, added_at)`：`root_id` 为路径摘要 `r<hash12>`。
- `assets(asset_id PK, root_id FK→roots, relpath, bytes, mtime_ns, device, captured_at, duration_us, time_base, model, fingerprint, error, present, UNIQUE(root_id, relpath))`：
  - `asset_id = a + sha256(f"{root_id}|{relpath}")[:12]`，多设备同名文件不冲突。
  - `fingerprint` 由文件大小、`mtime_ns` 与首尾各 64KB 摘要计算；重定位根目录时 `asset_id` 不变。
- `windows(window_id PK, asset_id FK, root_id, relpath, start_us, end_us, analysis_version, status, flags_json, score, group_id, reason, features_json, UNIQUE(asset_id, start_us, end_us, analysis_version))`：
  - `status ∈ {pending, selected, review, rejected, failed}`；`window_id` 含 `asset_id + start_us + analysis_version`。
- `progress(asset_id FK, stage, config_hash, completed_until_us, error, fingerprint, updated_at, PK(asset_id, stage, config_hash))`：断点续跑检查点。

### 旧库迁移与备份

检测到旧五表（`project/media/windows/window_analysis/analysis_progress`）时：
1. 将原库复制备份至 `runs/migrations/catalog-<时间戳>.sqlite`；
2. 在事务内创建新四表并映射旧索引、窗口分析结果与进度；
3. 校验行数与完整性后提交；失败删除临时库并从备份恢复，绝不直接清空用户工作库。

`relocate_root(db, root_id, new_path)` 更新 `roots.path`；`ingest` 支持单路径或路径列表（多素材根目录）。原片内容或配置哈希变化只使对应素材的分析缓存失效。

## 4. 配置与缓存

`config.json` 顶层分 `analysis`、`scoring`、`selects`、`render`、`tools`。
`config_hash` 只哈希 `analysis + scoring + version`：修改导出分辨率/帧率只影响渲染缓存，不触发重新分析。

缓存层级：
1. **分析缓存** 按窗口读取等间隔采样帧，保留一个窗口和下一帧。仅当检查点无错误、覆盖全长且素材指纹与分析配置匹配时跳过解码。切换配置从首窗写入时同步淘汰该素材的旧窗口和旧检查点。
2. **精选串片** 以素材 ID 区分多盘同名文件。复用前校验原片指纹、候选与配置签名、输出指纹及映射结构。
3. **粗剪预览缓存** 按原片指纹、镜头、项目、修订和预览规格生成 `previews/rough-<sig>.mp4`，复用前核对输出指纹与段数。首稿同步写入 `rough.mp4` 和 `rough_map.json`。候选稿使用独立预览路径，保留首稿文件。
4. **正式导出片段缓存**：`cache/parts/<key>.mp4`，key 含源路径、入出点、profile、编码参数、音频模式与 `file_fingerprint`；修改单个镜头时未变化镜头直接复用。片段渲染到临时文件，探测帧数 > 0 后并入；最终输出临时文件校验通过后原子发布。

`analysis_report.json` 字段：`ingest_elapsed_s / analysis_elapsed_s / selection_elapsed_s / render_elapsed_s / total_elapsed_s`（未发生阶段为 null）、`cached_assets`、`cache_reuse_s`（复用素材总时长秒数）、`total_duration_s`、`selected_duration_s`、`compression_ratio`、`cache_bytes`。

## 5. 三段式模板与推荐器

`templates/club.json` 定义三段：
- **开场**：高画面质量与运动变化、时间前段优先，避免连续相似；
- **主段**：按可信时间顺序组织，控制相似镜头密度与行程分布，保持动作上下文；
- **收尾**：时间后段优先，缺失时按时间顺序自然结束。

离线规则不伪造语义标签（如“夕阳”“合影”只在有可靠外部标签时使用）。推荐器接口：
- `BaseRecommender`：协议基类（`recommend(windows, config)`）。
- `RuleBasedRecommender` / `LocalRuleRecommender`：默认本地规则，禁网可用、输出可复现。
- `AssistedRecommender`：接收外部辅助建议 JSON，严格校验素材身份（`asset_id` 属于当前项目）、活动/时间范围合法性与重叠；非法建议逐条拒绝并给原因，失败自动降级本地规则。外部建议不能传入任意原片路径。不上传客户素材。

## 6. 草稿、版本控制与编辑

`draft.json`（`schema: 2`）结构：

```json
{
  "schema": 2,
  "project_id": "trip01",
  "revision": 1,
  "profile": {"size": [1920, 1080], "fps_num": 60, "fps_den": 1},
  "clips": [
    {"clip_id": "c1", "asset_id": "a…", "in_us": 8200000, "out_us": 10200000,
     "locked": false, "origin": "automatic", "section": "开场", "reason": "…"}
  ],
  "exclusions": [],
  "config": {}
}
```

- 每次成功编辑或撤销/重做 `revision + 1`；快照存 `drafts/rNNN.json`，历史栈存 `drafts/history.json`，页面刷新/进程重启后从 `draft.json` 恢复。
- 所有编辑命令必须带 `expected_revision`（CLI `--revision`）。不一致抛 `StaleRevisionError`（信息含 `STALE_REVISION`），退出码 5，绝不覆盖新版本。
- 操作：`trim / remove / move / replace / insert / lock / unlock`。手动修改后的镜头默认锁定；`remove` 记录排除范围。
- `move` 使用稳定 `clip_id`：`--before` 与 `--after` 互斥，禁止移动到自身，目标不存在报错；前端拖拽/前移后移复用 `apply_edit` 同一业务函数。
- 重新推荐（再次 `rough`）若已有草稿，自动结果写入独立候选稿 `drafts/candidate-*.json`，不覆盖用户草稿；零有效候选时不覆盖已有草稿并报退出码 2。

## 7. CLI 与退出码

命令：`env / ingest / selects / rough / run / edit / undo / redo / export / scan / reference / brief / validate / render`。

- `run SOURCE WORK --resume [--target-seconds N]`：环境检查 → 索引 → 分析 → 精选 → 自动编排 → 粗剪预览 → `run_report.json`。各阶段可独立执行、独立恢复。
- `edit WORK --revision 3 move --clip c7 --after c5`、`undo WORK --revision 4`、`export WORK --output X.mp4 --fps 60 --size 1920x1080`。

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 2 | 参数、配置或计划无效（含零有效候选、禁止覆盖已有成片） |
| 3 | 部分素材探测或分析失败 |
| 4 | FFmpeg/ffprobe 依赖缺失，或原片缺失/移动硬盘离线 |
| 5 | 编辑版本冲突 `STALE_REVISION` |
| 6 | 渲染/编码失败 |

正式导出预检所有原片（缺失时列出具体路径并返回退出码 4），禁止覆盖已存在的 `.mp4` 或同名 `_map.json`，输出 `<成片>_map.json` 与 `exports/export_report.json`。删除 `review/` 或 `previews/` 代理文件后仍可正常从原片导出。

## 8. 本地工作台安全边界

- 仅监听 `127.0.0.1`，随机 24 字节 URL 前缀；POST 校验 `Host`、`Origin` 与 `X-Studio: 1`；响应带 CSP、`X-Frame-Options: DENY`；仅通过 `expose()` 白名单映射提供视频流（支持 Range），前端不直接加载 `file://` 本地路径。
- 后端串行锁执行命令，长任务期间前端显示真实处理阶段与耗时弹窗；原片永远只读，禁止修改或删除。
- 业务规范文档：`docs/FrameFlow-phase-1.md`。

## 工作台审片接口

- `new_work` 接收可选的 `source`，创建独立的本地工作目录并返回 `work`。目录登记刷新完整目录，单视频登记只更新选中的文件。
- `rough` 和 `preview_draft` 均返回 `preview`、`revision`、`fps_num`、`fps_den` 和 `segments`。后者要求 `work` 与整数 `revision`，在生成预览前后核对版本，不重做编排，不改历史。未变化片段复用 `cache/preview-parts`。
- 审片按实际输出帧区间 `[first_frame,end_frame)` 匹配镜头，以 `src_in_us` 换算原片位置。仅用户主动打开时请求原片邻域。原片试看、候选稿试看和已保存草稿分别处理，候选稿预览期间禁用原稿写入和导出。
