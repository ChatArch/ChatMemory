# 用可灵个人 CLI 按拍次出片

把本页和 [批处理脚本](../scripts/kling_batch.py) 放在一起使用。脚本使用 Python 3.10+ 和 POSIX 文件锁。依赖官方 `kling`、FFmpeg、ffprobe、带 `kling collect` 的 ChatVideo。调用前确认工具在同一执行环境中。脚本只组织可灵 4.5 Preview 文生视频或首帧、首尾帧图生视频。其他模式先看官方命令或 MCP 的当前声明。用户指定的项目分组、会员权益或其他参数如无法等价表达，先说明具体差异，不静默换账号、服务、模式或计费方式。

## 开工与授权

- 先查当前项目的工作目录、下载记录和待核对请求。有回执直接续收。有成片先复核。网页作品号、素材号或文件名不能当作生成命令返回的 `generationId`。
- 先看 `kling --version`、`kling image_to_video --help`、`chatvideo --tree`。账号和模型核对可用下方 `--check`。如果 CLI 确实未登录，核准目标账号与地区后用 `kling login` 做一次官方授权。重新登录可能清除已有会话。不要复制网页 Cookie 或在报告里粘贴登录链接、原始身份、临时下载地址。同一任务只走一个投递入口。
- 首次可对照官网的账号、单条报价、分辨率、时长和下载权益。工具没有报价字段时不能从历史扣点推算当前价格。预检只查可用额度与模型参数，不能保证整批都在预算内。按用户已批准的拍次和预算安排小批次，核对各批实际消耗。未授权生成时止于预检。

## 每个拍次一条记录

在当前制作项目下保存 `takes.json`。键是稳定的拍次名，值里的文件路径相对该 JSON。下面用两个拍次示意，文件名可替换。

```json
{
  "s01a": {"first": "frames/01.png", "prompt": "prompts/01.txt", "seconds": 4, "resolution": "480p"},
  "s02a": {"first": "frames/02.png", "last": "frames/02-end.png", "prompt": "prompts/02.txt", "seconds": 3, "resolution": "480p"}
}
```

时长必填。脚本显式传模型、整数秒数、分辨率和一条输出。省略分辨率按样片 480p 处理。1080p 会产生不同费用，升级原样片先核对可灵返回的 `canUpscaleFinal` 与 `source_work`，避免从头生成。无图时按文生视频处理。素材由官方命令读取本地文件并自动上传，无须先传公共图床。提示词每拍一个 UTF-8 文件。在线核验前先阅读输入，确认文件内容、版权、授权范围和首尾帧顺序。

## 批处理

在制作项目目录执行。把 `VIDEO_SKILL` 设为本技能实际目录，`WORK` 固定指向同一批的私有目录。不要用改目录的方式重试。

```sh
BATCH="$VIDEO_SKILL/scripts/kling_batch.py"
WORK="playground/kling/part-a"
python3 -B "$BATCH" takes.json --work "$WORK"
python3 -B "$BATCH" takes.json --work "$WORK" --check
```

第一条只检查本地计划、素材与摘要。第二条在线只读，核对已授权账号、首尾帧槽位、秒数、分辨率和输出数量。核对账号、授权及本次单价后，把检查返回的账号短标签放入 `ACCOUNT_TAG`。它用于防止误用其他账号，不能代替授权。需要先看第一镜时仅指定那一镜。

```sh
python3 -B "$BATCH" takes.json --work "$WORK" --account-tag "$ACCOUNT_TAG" --submit s01a s02a --poll 900
```

- 只有 `--submit` 会计费。每镜发送前落本地记录，收到任务号后立刻写回再发下一镜。可省略 `--poll`，先投递全部选中项后去做配音或其他独立工作。指定 0 会立即收一轮。正数限制各轮之间的等待窗口，正在执行的查询与下载可能另耗时。每轮只查仍在等待的项。
- 下载由 `chatvideo kling collect` 完成。默认要求官方无水印权益，允许普通版本时显式加 `--allow-standard`。不使用去标工具。原片与校验回执在 `takes/<拍次>/`，收片结果在 `collection.json`。技术校验后还要逐镜看表演、接点和画面标识，回听声音。
- 超时、断网或部分失败后只续收。此命令仅用已登记的任务号，原图或提示词挪走也能执行。

```sh
python3 -B "$BATCH" takes.json --work "$WORK" --collect --poll 900
```

## 处理异常

`requests.json` 记录输入摘要、状态与回执，`shots.json` 是可直接交给 ChatVideo 的镜号映射。返回异常但明确已提交且附带任务号时保留该 ID，按原任务查询。结果不明的拍次标为 `uncertain`，禁止继续投递。若从官方回执核实了原 ID，可用下述命令离线补录，再续收。未核实就保留待查状态，不尝试换名字重发。已确认需要重拍才用新拍次名。保留原始图、提示词、回执与已下载结果。

```sh
python3 -B "$BATCH" takes.json --work "$WORK" --import-id s01a "$GENERATION_ID"
```

跨入口交接时，只有 `shots.json` 也能用 `chatvideo kling collect --manifest shots.json --out takes --poll 0 --no-watermark`。没有可核实任务号的历史网页回片按真实来源和摘要归档，不用重新生成。
