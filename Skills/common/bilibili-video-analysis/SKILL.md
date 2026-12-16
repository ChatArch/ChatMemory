---
name: bilibili-video-analysis
description: "拉取并深度分析 B 站（Bilibili）视频（b23.tv 短链、BV/AV 号或完整链接）。优先用 yt-dlp/uvx 直接拉取视频、元数据与弹幕，结合多模态读取或音帧拆解提取完整口播与画面，并做一手来源核验与规范归档。"
version: 1.0.0
tags:
  - bilibili
  - video-analysis
  - yt-dlp
  - research
reference:
  - workspace-task-kickoff: "需要持久归档、逐字稿与一手核验报告时先建立规范 Project 目录"
---

# B 站视频拉取与深度分析

用于用户给出 B 站链接（`https://b23.tv/...`、`https://www.bilibili.com/video/BV...` 或裸 `BV...`）并要求“查看、拉取、理解、整理、核验或横向对比”视频内容的场景。

## 核心原则

1. **优先直接用 CLI 拉取视频，不要先在浏览器里反复折腾未登录页**。
   - B 站未登录态（无 cookie）下，播放器 UI 与接口会返回 `need_login_subtitle: true`，AI 字幕、CC 字幕与多数评论会被登录墙拦截；在浏览器里手点既慢又拿不到完整文案。
   - 直接用 `yt-dlp`（或 `uvx yt-dlp`）拉取 720p 以内 MP4，通常 10–20 秒即可拿到完整视频、`.info.json` 元数据、简介与 `.danmaku.xml` 全量弹幕。
2. **仅在必要时补用浏览器**：需要补充置顶评论、UP 主回复、分 P 看点，或在用户已登录浏览器中读取平台 AI 字幕时，再辅以浏览器检查；不得绕过登录墙或验证码。
3. **先落盘边界，再拉大文件**：
   - 若用户要求“开任务 / 理解整理 / 深度分析 / 多片对比”，先按 `workspace-task-kickoff` 在 `<workspace>/projects/MM-DD-<topic>/` 建好 `PRD.md`、`progress.md`、`links.md` 与 `playground/`、`reference/`、`reports/`。
   - 原始视频、音频和 JSON 缓存放入 `<project>/playground/`，不要散落到 `/tmp` 或工作区根目录；清理冗余抽帧优先移入 `<project>/.trash/`。

## 工具发现（不要写死机器私有路径）

执行拉取前先按通用顺序定位依赖，不在共享脚本或报告中记录具体本机路径：

1. **下载器**：优先 `PATH` 中的 `yt-dlp`；缺失时使用 `uvx yt-dlp`（无需修改全局环境），或 `python3 -m yt_dlp`。
2. **合流与抽帧工具（`ffmpeg`）**：
   - 优先 `PATH` 中的 `ffmpeg`；
   - 其次查阅当前 workspace 的 `skills/local/`（如有本地媒体工具登记）或显式传入 `--ffmpeg <ffmpeg-bin>` / 环境变量 `FFMPEG_BIN`；
   - 其次探测当前或指定 Python 环境内已安装的 `imageio_ffmpeg`。
   - 若确实无可用 `ffmpeg`，拉取时回退为单流 MP4 格式，避免 DASH 音视频分离后合流失败。

## 标准拉取流程

使用配套脚本 `scripts/fetch_bilibili.py`（仅依赖 Python 3 标准库）：

```bash
# 1. 先预览目标规范链接与探测到的 yt-dlp / ffmpeg（不下载）
python3 scripts/fetch_bilibili.py "https://b23.tv/<short-code>" \
  --out-dir "<project-root>/playground" --dry-run

# 2. 拉取 720p MP4 + 元数据 + 简介 + 弹幕，并自动输出清洗后的摘要与时间轴弹幕
python3 scripts/fetch_bilibili.py "BV<video-id>" \
  --out-dir "<project-root>/playground" \
  --ffmpeg "<ffmpeg-bin-if-not-in-path>"

# 3. 按需抽音频 / 按时间点或间隔抽清晰幻灯片关键帧 / 对长视频切片
python3 scripts/fetch_bilibili.py "BV<video-id>" \
  --out-dir "<project-root>/playground" \
  --skip-download \
  --extract-audio \
  --frames-dir "<project-root>/reference/slides" \
  --frames-at "00:00:02,00:00:30,00:01:15"
```

常用参数说明：
- `--max-height 720`：默认限制清晰度以控制体量与下载速度（幻灯片文字在 720p 下通常清晰可读；若文字极小可调至 `1080`）。
- `--split-minutes 5`：对超过 10 分钟或体积偏大的视频按分钟无损切片，便于分段多模态读取。
- `--sample-interval 5`：按固定秒数批量抽帧定位页面切换，挑出清晰代表帧后将临时批量帧移入 `.trash/`。
- `--cookies-from-browser <browser>`：仅在用户明确要求拉取登录态字幕或高码率时显式启用；严禁打印、落盘或提交 cookie。

## 内容理解策略

拿到本地文件后，按视频时长与当前工具能力选择最稳妥的消费路径，**禁止仅凭标题、简介或零散几帧猜测正文**：

1. **短中视频（≤ 10 分钟且体积适中）**：
   - 若当前运行环境支持直接读取视频文件，直接读取合流后的 `.mp4`，一次性获取完整口播逐字内容与逐秒画面文字/图表/公式；
   - 再针对 PPT/核心信息图页，用 `--frames-at` 抽取无压缩清晰 PNG 存档到 `reference/slides/`。
2. **长视频（> 10 分钟或单文件超出读取上限）**：
   - 用 `--split-minutes 5` 切片后逐段读取，或用 `--extract-audio` 导出压缩音频配合转写/音频读取 + `--sample-interval` 抽帧对齐画面。
3. **弹幕与简介**：
   - 读取脚本生成的 `<id>.summary.json` 与 `<id>.danmaku.txt`；弹幕高频词往往能快速暴露争议点、玩梗语境、硬伤指正或关联事件线索。

## 整理与一手事实核验

技术、科学、财经或新闻解读类视频常存在压缩合并、省略前提、把推论当本体、概念混淆或发布时间滞后等问题。输出整理报告时，必须显式区分三层内容：

1. **视频原述还原**：
   - 元数据（标题、UP 主、发布时间、时长、互动数据、标签与简介）；
   - 按时间轴整理的章节结构、幻灯片/视觉清单与完整（或关键段落）逐字口播稿，落盘至 `reference/`。
2. **一手来源核验**：
   - 对视频提到的论文、GitHub 仓库、官方文档、基准数字、代码实现、第三方审计或公告，优先回到一手原文核对；
   - 用对照表逐条标明“视频原述 vs. 一手事实 vs. 判定（准确 / 简化压缩 / 概念混淆 / 后续已更新）”。
3. **延伸分析与多片对比**：
   - 若用户追加同主题视频，默认归入同一 Project；除单篇归档外，补充横向对比表（发布时间窗口、受众定位、叙事结构、技术深度、表述严谨度与互补盲区）。

## 安全与完成检查

- [ ] 原始视频/音频/JSON 缓存落在 `<project>/playground/`，未写入 `/tmp` 或工作区根目录；
- [ ] 已完整消费全片口播与关键画面，而非仅凭标题、简介或局部截帧推断；
- [ ] 关键主张已完成一手来源核验，报告中清晰区分“视频原述”与“核验/纠偏”；
- [ ] 已更新 Project 的 `progress.md`、`links.md`，且未把大体积视频文件、用户 cookie 或敏感凭据提交进 Git。
