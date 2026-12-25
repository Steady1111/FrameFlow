# FrameFlow 一期 · 视频剪辑
## 本地剪辑工作台
### 原片快览

默认直接生成粗剪。播放到需要调整的地方，点「看原片」，系统从当前镜头找回对应原片，按原始时间顺序显示前后的画面，包括未入选的时段。点击预览图试看，滑动进度条可跳到更远的位置。只有点击「换成这段」或「接在后面」才修改草稿，修改后可撤销。已锁定镜头需解锁才能替换。点「返回粗剪」放弃本次试看。

也可在导入时选择视频或文件夹和工作目录，点「先看原片」。这个入口只浏览，文件夹内可切换视频，无需先运行素材分析。每个虚拟片段 3 秒，最后不足 3 秒的部分保留。只请求当前位置附近最多 7 张原片缩略图。原片保持不变，预览图缓存在工作目录 thumbs 下。原片无法在浏览器直接解码时，会尝试生成当前片段的低清预览。首次加载受视频编码及硬盘速度影响。


Windows 安装 Python 3.10+、FFmpeg 和 ffprobe 后双击 Start-FrameFlow.cmd。首次启动会创建项目虚拟环境，缺少 Pillow 或 NumPy 时需要联网安装。其他系统在已装依赖的环境执行 `python -m ridecut.studio`。保持终端开启，使用支持 H.264 的新版浏览器。仅在本机打开终端显示的地址，勿分享会话链接。系统选择器依赖 Tk，缺少时可粘贴路径。

0. 双击 `Start-FrameFlow.cmd` 始终会先启动页面（不再因 FFmpeg 未进系统 PATH 而退出）。点“环境自检”查看 FFmpeg / ffprobe 版本与编码能力；未检测到时会自动弹出环境自检窗口，直接点“选择 ffmpeg / ffprobe”用文件选择器指定可执行文件并保存即可（存于用户目录 `~/.frameflow/tools.json`，不写仓库、不改系统环境变量）。也支持工作目录 `config.json` 的 `tools` 字段或 `RIDECUT_FFMPEG` / `RIDECUT_FFPROBE` 环境变量。
1. 导入视频或文件夹，指定素材目录之外的工作目录（导入弹窗内可直接点“⚡ 一键生成粗剪”，与顶栏按钮同一逻辑）。可先登记文件夹以复用素材索引。点“自动拉片”直接生成带时间码的串片和可编辑精选序列；一键粗剪会串起索引、分析、精选、三段式编排与粗剪预览。左侧可筛选待复核或已排除镜头，点 ＋ 补回。也可点“手动扫描”生成候选拼图。扫描与登记独立，手动扫描暂不支持断点恢复。建议先用短片试剪。
2. 点击缩略图预览，点 ＋ 加入序列。拖动排序或用前移、后移。选中镜头设置相对入点、出点，点“应用并预览”。撤销与重做针对剪辑序列。
3. 参考片单独扫描。AI 辅助只生成提示词。点击拼图可下载图片，授权后再交给模型。自动拉片提供单镜头缩略图，批量拼图请用手动扫描。导入返回的剪辑单会先校验。仅打开自己信任的候选目录及模板。
4. 选择画幅，预览整片，指定尚不存在的 MP4 文件。可选保留原声、静音或本机授权音频替换。支持 30 和 60 fps，预览固定 30 fps。首次预览需编码，工作目录内的 preview 缓存可在退出后清理。
5. 浏览器按候选目录暂存序列和画幅。重新打开“导入 → 打开已有候选目录”恢复上次序列。切换浏览器或清理存储前，请保存剪辑单。音频路径需重新选择。
6. “草稿审片”读取工作目录 `draft.json`，显示修订号、镜头来源与原片时间码，镜头以横向胶片条排列，支持拖拽排序、锁定/解锁、前移/后移、裁剪、移除、撤销/重做、按播放位置补找附近未入选镜头。左侧精选/待复核/未入选候选（一键粗剪后自动刷新）和补找结果均提供「替换当前镜头」「插入其后」按钮。成片画幅、帧率、声音、编码均在草稿弹窗内选择；输出路径可点“另存为…”选择。每次修改递增修订号，过期修订会被拒绝；页面刷新或重启后点击“草稿审片”会自动按当前/上次工作目录恢复草稿。已有草稿时再次自动编排不会覆盖原稿，而是另存为 `drafts/candidate-*.json` 候选稿并明确提示。
7. 顶栏“项目管理”支持打开/新建工作目录、查看最近项目、添加多个素材根目录、移动硬盘换盘符后重新定位素材（`root_id` 与 `asset_id` 不变）以及环境自检；工作目录、素材目录、重定位目录与成片输出路径均可点“浏览/另存为…”用系统选择器填写，不必手敲路径。

开发规范见 AGENTS.md。业务逻辑变更必须同步工作台、文档和测试。浏览器回归执行 `.venv/Scripts/python.exe -m pip install -r requirements-dev.txt`，设置 `CHROME_PATH` 指向本机 Chrome 可执行文件后运行 `python studio_smoke.py`（覆盖旧剪辑流程、中文文件名、已有成片保护、环境自检、一键粗剪、锁定/撤销/重做/补找、项目管理、刷新恢复草稿与 1080P60 导出，并检查控制台零报错）。测试使用本地合成视频，开发依赖不影响日常使用。技术规范见 `docs/FrameFlow-一期技术设计.md` 与 `docs/FrameFlow-phase-1.md`。


## Windows 快速启动

使用 Python 3.10+，将 ffmpeg 和 ffprobe 加入 PATH（或启动工作台后在“环境自检”里选择可执行文件）。PowerShell 中运行

```powershell
cd E:\MyCodingFiles\FrameFlow\video-editing
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m ridecut ingest "E:\Trip\raw" "..\FrameFlowFiles\FrameFlowWork\trip01" --resume
```

将示例素材目录换成实际路径。每趟行程使用独立工作目录，放在原片目录外。首次索引后可重复运行。使用 --resume 时按根目录、相对路径和素材指纹复用成功记录。指纹取文件大小、修改时间和首尾各 64 KiB，无法识别仅中间变化且大小与时间不变的文件。换盘请保留相对路径与修改时间，在项目管理中重定位。工作台逐一检查在用原片，缺失或指纹不匹配会保留原绑定。旧库缺指纹时先在原目录重新登记。

### 审片与导出保护

- 在草稿弹窗点击镜头，从该镜头的原片入点播放。补找会把播放位置换算到当前草稿时间线。换序后仍选中移动的镜头。
- 编辑必须带整数修订号。插入、替换和裁剪会校验当前项目的素材及入出点。工作台导出前检查所见修订，遇到版本冲突请重新打开草稿确认修改。
- 再次编排会单独显示候选稿预览。编辑和导出仍操作已保存的原稿。候选预览路径见 rough_report.json。
- 混合音轨按镜头裁剪长度补静音。原片与索引不符时请先核对原片，再重新登记和审片。导出映射记录项目与修订号，视频或同名映射已存在时请更换文件名。

catalog.sqlite 核心业务表为 `roots / assets / windows / progress`（另有 `meta` 记录 schema 版本）：`roots` 保存素材根目录，`assets` 保存文件指纹、时长、设备型号、错误与 `present` 标记，`windows` 通过 `asset_id` 关联素材并保存 `[start_us, end_us)` 整数微秒时间窗（末尾不足一个完整窗口仍保留），`progress` 保存各素材分析检查点。探测失败仍继续处理其余素材，退出码为 3（部分失败）。首次打开旧版五表工作库会自动备份到 `runs/migrations/` 后迁移，失败自动回滚。

本地 CLI 原型；Python 3.10+，Pillow、NumPy、FFmpeg/ffprobe。无网络调用。

## M1b 自动拉片（一期）

```powershell
cd E:\MyCodingFiles\FrameFlow\video-editing
.\.venv\Scripts\python.exe -m ridecut ingest "..\FrameFlowFiles\FrameFlowTest\raw" "..\FrameFlowFiles\FrameFlowWork\test01" --resume
.\.venv\Scripts\python.exe -m ridecut selects "..\FrameFlowFiles\FrameFlowWork\test01"
.\.venv\Scripts\python.exe -m unittest -v
```

以上示例路径相对 `video-editing` 目录。素材、工作目录、缓存和临时产物统一放在仓库根 `FrameFlowFiles/`，该目录已由根 `.gitignore` 忽略，不会进入版本库。

`selects` 复用 `catalog.sqlite`，默认每 3 秒一窗、每秒 2 个采样点、320×180 低清流式分析，
不把全部帧读入内存或落盘。输出在活动工作目录：

| 文件 | 内容 |
|---|---|
| `review/r001/selects.mp4` | 1280×720@30 审片串片，叠加来源别名、文件名与原片时间码 |
| `review/r001/selects_map.json` | 每段素材 ID、原片入出点与精选视频帧范围 |
| `review/r001/review.csv` | 所有已分析窗口的入选/待复核/未选/重复原因与串片位置 |
| `analysis_report.json` | 素材数、总时长、精选时长、压缩比例、耗时、缓存复用与失败数 |

可选在工作目录放 `config.json` 覆盖 `analysis / scoring / selects / render` 参数，
例如调整 `window_sec`、`sample_fps`、`duplicate_distance`、`scoring.weights`。
`--force` 忽略分析缓存重新解码；默认按素材指纹、分析版本与配置哈希复用缓存，
中断后从检查点续跑。退出码：0 成功、2 参数或计划无效、3 部分素材失败、4 依赖或原片缺失、5 版本冲突、6 渲染失败。

## M2 自动粗剪与 M3 版本化编辑

```powershell
cd E:\MyCodingFiles\FrameFlow\video-editing
.\.venv\Scripts\python.exe -m ridecut env
.\.venv\Scripts\python.exe -m ridecut ingest "..\FrameFlowFiles\FrameFlowTest\raw" "..\FrameFlowFiles\FrameFlowWork\test01" --resume
.\.venv\Scripts\python.exe -m ridecut selects "..\FrameFlowFiles\FrameFlowWork\test01"
.\.venv\Scripts\python.exe -m ridecut rough "..\FrameFlowFiles\FrameFlowWork\test01"
.\.venv\Scripts\python.exe -m ridecut run "..\FrameFlowFiles\FrameFlowTest\raw" "..\FrameFlowFiles\FrameFlowWork\test01" --resume
.\.venv\Scripts\python.exe -m ridecut edit "..\FrameFlowFiles\FrameFlowWork\test01" --revision 1 trim --clip c1 --in 0.5 --out 3.0
.\.venv\Scripts\python.exe -m ridecut edit "..\FrameFlowFiles\FrameFlowWork\test01" --revision 2 move --clip c2 --before c1
.\.venv\Scripts\python.exe -m ridecut undo "..\FrameFlowFiles\FrameFlowWork\test01" --revision 3
.\.venv\Scripts\python.exe -m ridecut export "..\FrameFlowFiles\FrameFlowWork\test01" --output "..\FrameFlowFiles\FrameFlowWork\test01\exports\成片.mp4" --fps 60
```

- **数据库四表**：`roots / assets / windows / progress` + `meta` 版本管理；旧五表库首次打开自动备份到 `runs/migrations/` 并迁移，失败自动恢复。支持多素材根目录、同名文件、移动硬盘重定位与单素材缓存失效。
- **三段式模板**：`templates/club.json` 声明开场 / 主段 / 收尾；离线规则按画面特征与时间分布编排，不伪造语义识别，结果可复现、不重复填充、素材不足时缩短。
- **规格**：分析采样 320×180@2fps、审片串片与粗剪预览 1280×720@30、正式成片默认 1920×1080@60；支持横竖屏、30/60fps、原声/静音、CPU 默认与 GPU 失败回退。正式导出回到原片，未变化镜头复用 `cache/parts` 片段缓存，禁止覆盖已有成片，输出 `*_map.json` 与 `exports/export_report.json`。
- **草稿**：`draft.json` schema=2，每个镜头有稳定 `clip_id`、绝对整数微秒范围、`locked` 与 `origin`；`drafts/rNNN.json` 存版本快照，`drafts/history.json` 存撤销/重做历史。所有 `edit` 必须带 `--revision`，过期返回 `STALE_REVISION`（退出码 5）。
- **退出码**：0 成功 / 2 参数或计划无效 / 3 部分素材失败 / 4 依赖或原片缺失 / 5 编辑版本冲突 / 6 渲染失败。
- **统计**：`analysis_report.json` 区分 `ingest_elapsed_s / analysis_elapsed_s / selection_elapsed_s / render_elapsed_s / total_elapsed_s`，未发生阶段为 null；`config_hash` 只哈希分析与评分配置，改导出规格不会触发重新分析。审片串片和粗剪预览复用前检查原片指纹、输出指纹和签名。首次生成草稿时写入 `previews/rough.mp4` 与 `rough_map.json`。

## 实测性能参考（合成素材，非真实摩旅验收）

样本为 65 秒合成素材（2×1080P60 + 1×4K60 H265，Windows + FFmpeg 7.1.1，CPU libx264，目标粗剪时长 30s，实际按可用精选输出 8s）：

| 阶段 | 首次运行 | 缓存重跑 / 局部修改 |
|---|---|---|
| 索引（ingest） | 0.37s | 计入缓存重跑总耗时 |
| 画面分析 | 3.08s | 0.00s（复用 3/3 素材） |
| 精选串片渲染 | 2.44s | 0.00s（复用审片串片缓存） |
| 三段式编排 + 粗剪预览 | 3.10s | 0.01s（复用预览缓存） |
| 完整 `run` 墙钟耗时 | **9.78s** | **0.77s** |
| 1080P60 正式导出（回到原片） | **4.60s**（复用 0 段） | 裁剪首镜后 **2.27s**（复用 2/3 片段） |

进程峰值工作集（Python 编排进程，不含 FFmpeg 子进程）约 **55 MB**；工作目录 32.18 MB（含导出成片），其中片段缓存 11.72 MB。以上为合成样本参考值，真实摩旅素材的召回率与人工节时指标见 `docs/FrameFlow-phase-1.md` 试点验收表，均标记为待验证。

## 常见故障排查

| 现象 | 处理方式 |
|---|---|
| 提示未找到 FFmpeg / ffprobe（退出码 4） | 直接在工作台“环境自检”弹窗里选择 `ffmpeg.exe` / `ffprobe.exe` 并点“保存并应用路径”（立即生效）；或在 `config.json` 的 `tools` 指定路径 |
| 退出码 5 `STALE_REVISION` | 草稿已被其他操作更新，重新打开“草稿审片”获取最新 `revision` 后再编辑 |
| 退出码 3 部分素材失败 | 在 `analysis_report.json` 与 `review.csv` 查看损坏/离线文件；修复后重新运行（其余素材走缓存） |
| 退出码 6 渲染失败 | 检查磁盘空间、原片编码与输出路径权限；使用 GPU 失败会自动回退 CPU |
| 工作目录报错 | 工作目录必须位于素材目录之外；不要手工删除 `catalog.sqlite` 中的行，离线盘用“项目管理 → 重新定位素材” |

## Mac 安装
```
brew install ffmpeg
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
## 工作流程（在项目根目录运行）
```
python -m ridecut reference /Volumes/素材/满意成片 work/ref
python -m ridecut scan /Volumes/素材/原片 work/raw --step 3
python -m ridecut brief work/raw --request '突出车队出发和风景'
```
将 reference 及 scan 生成的 board 图片和 work/raw/prompt.txt 分批发给 ChatGPT，先分析参考风格，再选择候选镜头。保存返回的 JSON 为 plan.json，例如：
```
{"size":[1080,1920],"clips":[{"id":1,"offset":0,"duration":2}]}
```
```
python -m ridecut validate work/raw plan.json
python -m ridecut render work/raw plan.json output/first.mp4
# 可选：添加有授权的背景音乐
python -m ridecut render work/raw plan.json output/music.mp4 --music music.mp3
```
每次扫描使用新目录。原片路径写入索引，渲染时保持硬盘连接。预览图上传需授权。先用短素材试验，长素材会生成大量预览图。
## 当前边界
参考分析和模型选片由 ChatGPT 手工协助，未实现自动 API 或本地模型调用。三帧采样不能可靠理解所有动作。模板仅为初始假设；没有自动卡点、转场、字幕、原声混音、场景检测。竖屏采用完整画幅补黑而非智能裁切。背景音乐直接铺设。当前不修改源文件，不覆盖成片。模型输出需要人工检查。后续以真实成片反馈决定优先级。

## v0.1.1 开发说明

scan 和 reference 均接受单个视频或目录。reference 默认每秒一个候选，scan 默认每三秒一个候选。不同扫描的编号各自从 1 开始，提交预览图时请标明参考片或原片，剪辑单只引用原片编号。

brief 生成提示词，ChatGPT 或后续其他模型只需提供相同格式的 JSON。ridecut/plan.py 根据原片索引将相对时间转换为源文件时间，ridecut/render.py 只接收解析后的镜头和渲染参数。原有扫描和画幅适配仍在 ridecut/legacy.py。

validate 无需编码，检查编号、时间、原片路径和输出尺寸，报告计划时长。render 自动执行同样的检查。支持 1080×1920、1920×1080、720×1280、1280×720，省略 size 时默认 1080×1920。校验不检查实际解码能力或镜头质量。旧版 CLI render 默认 30 fps，实际时长可能受帧取整影响。

在项目根目录执行测试

```
python -m unittest discover -v
```

集成测试临时生成视频和音频，需 FFmpeg 含 libx264 和 AAC 编码器。缺少 ffmpeg 或 ffprobe 时集成测试会跳过。
