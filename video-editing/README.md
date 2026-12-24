# FrameFlow 一期 · 视频剪辑
## 本地剪辑工作台

Windows 安装 Python 3.10+、FFmpeg 和 ffprobe 后双击 Start-FrameFlow.cmd。首次启动会创建项目虚拟环境，缺少 Pillow 或 NumPy 时需要联网安装。其他系统在已装依赖的环境执行 `python -m ridecut.studio`。保持终端开启，使用支持 H.264 的新版浏览器。仅在本机打开终端显示的地址，勿分享会话链接。系统选择器依赖 Tk，缺少时可粘贴路径。

1. 导入视频或文件夹，指定素材目录之外的工作目录。可先登记文件夹以复用素材索引。点“自动拉片”直接生成带时间码的串片和可编辑精选序列。左侧可筛选待复核或已排除镜头，点 ＋ 补回。也可点“手动扫描”生成候选拼图。扫描与登记独立，扫描暂不支持断点恢复。建议先用短片试剪。
2. 点击缩略图预览，点 ＋ 加入序列。拖动排序或用前移、后移。选中镜头设置相对入点、出点，点“应用并预览”。撤销与重做针对剪辑序列。
3. 参考片单独扫描。AI 辅助只生成提示词。点击拼图可下载图片，授权后再交给模型。自动拉片提供单镜头缩略图，批量拼图请用手动扫描。导入返回的剪辑单会先校验。仅打开自己信任的候选目录及模板。
4. 选择画幅，预览整片，指定尚不存在的 MP4 文件。可选保留原声、静音或本机授权音频替换。支持 30 和 60 fps，预览固定 30 fps。首次预览需编码，工作目录内的 preview 缓存可在退出后清理。
5. 浏览器按候选目录暂存序列和画幅。重新打开“导入 → 打开已有候选目录”恢复上次序列。切换浏览器或清理存储前，请保存剪辑单。音频路径需重新选择。

开发规范见 AGENTS.md。业务逻辑变更必须同步工作台、文档和测试。浏览器回归另装 playwright 并设置 CHROME_PATH 指向本机 Chrome 可执行文件，执行 `python studio_smoke.py`。测试使用本地合成视频，开发依赖不影响日常使用。


## Windows 快速启动

使用 Python 3.10+，将 ffmpeg 和 ffprobe 加入 PATH。PowerShell 中运行

```powershell
cd E:\MyCodingFiles\FrameFlow\video-editing
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m ridecut ingest "E:\Trip\raw" "..\FrameFlowFiles\FrameFlowWork\trip01" --resume
```

将示例素材目录换成实际路径。每趟行程使用独立工作目录，放在原片目录外。首次索引后可重复运行。按相对路径、大小和修改时间复用成功记录，换盘后保留目录结构即可。若内容变化但三项都相同，去掉 --resume 强制重建。

catalog.sqlite 中 media 保存文件信息、可用的设备型号及错误，present=1 表示本次发现。查询 windows 时按 path 关联当前素材。时间窗为左闭右开整数微秒，末尾不足 3 秒仍保留。中断后按文件恢复。探测失败时仍完成其他文件，退出码为 1。当前仅探测元信息，不检查全部帧，也未自动筛选高光。旧版 scan 仍独立运行。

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
