---
name: antigravity-conversation-trigger
description: 从外部进程或自动化系统（如 Codex、ChatEvent、cron、脚本）可复现地创建并续接 Google Antigravity 对话（基于 `agy --print` / `--conversation <id>` 或 `agy acp`），并区分 Antigravity 桌面宿主内部的子对话（`invoke_subagent` / `send_message`）与本地 `ConversationService` 侧栏接口。
---

# Antigravity 对话外部触发与能力边界

按调用方是否在 Antigravity 桌面宿主内部，严格区分**外部可复现路径**与**桌面宿主内部路径**。

- **你在 Antigravity 外部（Codex、ChatEvent daemon、cron、任意终端脚本）**：**一律使用路径一（`scripts/trigger_agy_task.py` / `agy --print` / `agy acp`）**。不要尝试调用依赖桌面宿主环境变量的 `create_desktop_conversation.py`。
- **你已经在 Antigravity 桌面会话内部**：
  - 派发子任务并多轮沟通 → `invoke_subagent` + `send_message`。
  - 需要直接在当前桌面左侧栏新建顶层独立对话 → `scripts/create_desktop_conversation.py`（`ConversationService`）。

## 路径总览

| 调用方位置 | 正确入口 | 能否新建 | 能否续聊 | 外部可复现 | 存储与界面说明 |
| --- | --- | --- | --- | --- | --- |
| **外部进程（推荐常规模式）** | `scripts/trigger_agy_task.py`（封装 `agy --print` / `--conversation <id>`）或 `agy acp` | 是 | **是**（显式 `--conversation-id`） | **是**（零宿主环境变量依赖） | 存于 CLI 会话库，可用 `agy conversations list` 独立回读；需图形界面接管时配合 `agy --remote-control` |
| **ChatEvent 事件中枢触发** | `ChatEvent` `target.kind = "antigravity"` | 是 | **是**（配置 `conversation_id`） | **是**（托管在 `~/.chatarch/chatevent/`） | 底层即调用 `agy --print` / `--conversation <id>`，与 Hermes（HMAC-SHA256 唤醒）、Codex 共用同一事件中枢 |
| **Antigravity 桌面会话内部** | `invoke_subagent` + `send_message` | 是（子对话） | **是** | 否（仅宿主内） | 带 `parentConversationId`，显示在 Subagents 面板，`self` 完整继承宿主工具 |
| **Antigravity 桌面会话内部** | `scripts/create_desktop_conversation.py`（`ConversationService`） | 是（顶层对话） | 否（仅首轮 `prompt`） | **否**（强依赖桌面宿主注入的 LS 地址与 CSRF token） | 直接归属本地桌面 App `projectId` 与左侧栏 |

## 关键事实与边界

1. **为什么外部不能直接写本地桌面 App 左侧栏**：
   - Antigravity CLI（`agy --print` / `agy acp`）与本地桌面 App 使用不同的会话数据目录，且桌面端 `ConversationService` 仅向桌面 App 内部子进程注入 `ANTIGRAVITY_LS_ADDRESS` 与 `ANTIGRAVITY_CSRF_TOKEN`。
   - **不要**让外部调用方去扫描本地端口、读取内部数据库或伪造 CSRF token；从外部调用 Antigravity 时，`agy --print` / `--conversation <id>`（以及 `agy acp`）就是官方常规模式。
2. **默认计划模式**：`trigger_agy_task.py` 与 `create_desktop_conversation.py` 写操作默认仅输出 JSON 计划，必须显式加 `--execute` 才真实执行。仅解释、安装或校验 skill 时不创建真实模型会话。
3. **防重复与密钥卫生**：每次 `--execute` 必须使用新的 `--output-dir`（位于任务 `playground/` 下，禁止写入 skill 目录）；脚本以独占方式落盘 `result.json` 并在请求发出后断线时保留 `creationState: "unknown"`，不自动重试。绝不打印或落盘任何 token 或宿主地址。

## 路径一：外部可复现触发（常规默认：`scripts/trigger_agy_task.py`）

先确认本机 `agy --version` 与可用模型：

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py models
```

### 1. 创建新对话（先看计划，确认后加 `--execute`）

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py create \
  --cwd <workspace> \
  --model <model-id-from-agy-models> \
  --sandbox \
  --prompt-file <project>/playground/prompt-1.txt \
  --output-dir <project>/playground/agy-runs/run-01
```

加 `--execute` 后，脚本会主动剥离所有 `ANTIGRAVITY_*` / `CODEX_*` 桌面环境变量，以纯外部进程方式调用 `agy --print --output-format json`，解析 `conversation_id` 与助手回复，再通过 `agy conversations list` 做独立持久化回读。

### 2. 继续已有对话（按明确 `conversationId`）

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py resume \
  --conversation-id <conversation-id> \
  --cwd <workspace> \
  --model <model-id-from-agy-models> \
  --sandbox \
  --prompt-file <project>/playground/prompt-2.txt \
  --output-dir <project>/playground/agy-runs/run-02 \
  --execute
```

### 3. 只读回读校验

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py verify \
  --conversation-id <conversation-id>
```

### 4. 接入 `ChatEvent` 事件触发生态

需要由外部事件（文件变化、GitHub/社区更新、Webhook、自定义 Producer）自动触发 Antigravity 时，直接通过 `ChatEvent`（状态归口 `~/.chatarch/chatevent/`）注册 `target.kind = "antigravity"`（可选绑定 `cwd`、`conversation_id`、`timeout_seconds`）。`ChatEvent` 后台守护进程会在事件命中后直接以相同外部协议触发 `agy --print` 并落盘交付回执，无需人工驻守或桌面宿主环境。

## 路径二：仅限 Antigravity 桌面宿主内部

只有在**已经处于 Antigravity 桌面会话内部**时才使用以下两种方式：

- **父子多轮协作**：直接调用 `invoke_subagent`（完整工具继承用 `TypeName: "self"`，隔离修改用 `Workspace: "share"` / `"branch"`），拿到 `conversationId` 后用 `send_message` 续聊。
- **在桌面左侧栏创建顶层独立对话**：使用 `scripts/create_desktop_conversation.py create --title "..." --model flash --prompt-file ... --output-dir ...`（加 `--execute` 执行，`--wait` 轮询至 `RUN_STATE_IDLE`；默认继承 `$ANTIGRAVITY_PROJECT_ID`）。外部进程运行该脚本会直接报错提示改用 `trigger_agy_task.py`。

详细协议参数与对比见 [协议与边界](references/protocol-and-limits.md)；已验证范围与证据边界见 [已验证行为与边界](references/validated-behavior.md)。
