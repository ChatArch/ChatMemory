---
name: antigravity-conversation-trigger
description: 从外部进程或自动化系统（如 Codex、ChatEvent、cron、脚本）可复现地创建、续聊、读取与管理 Google Antigravity 对话（基于 `agy` CLI / ACP），并清晰区隔 Antigravity 桌面宿主内部的子对话（`invoke_subagent` / `send_message`）与本地 `ConversationService` 侧栏管理（含归档、标注、读取与删除）。
---

# Antigravity 对话外部触发与生命周期管理

按调用方是否在 Antigravity 桌面宿主内部，严格区分**外部可复现路径**与**桌面宿主内部路径**：

- **你在 Antigravity 外部（Codex、ChatEvent、cron、任意脚本）**：**一律使用 `scripts/trigger_agy_task.py`（底层 `agy` CLI）或 `agy acp`**。不要尝试调用依赖桌面宿主环境变量的 `create_desktop_conversation.py`。
- **你已经在 Antigravity 桌面会话内部**：
  - 派发子任务并多轮沟通 → `invoke_subagent` + `send_message`。
  - 直接管理桌面左侧栏顶层对话（新建、查询、读聊天记录、重命名、归档、置顶、星标、标签、删除）→ `scripts/create_desktop_conversation.py`。

## 全生命周期能力覆盖

| 操作 | 外部常规路径 (`trigger_agy_task.py` / `agy` CLI) | 桌面宿主内部 (`create_desktop_conversation.py`) | 桌面内子对话 (`invoke_subagent`) |
| --- | --- | --- | --- |
| 新建对话 | `create`（`agy --print --output-format json`） | `create`（`CreateConversation`） | `invoke_subagent` |
| 继续对话 | `resume --conversation-id <id>` | 未文档化对已有顶层对话追加新轮 | `send_message` |
| 列表与状态 | `list` / `verify`（`agy conversations list`） | `list` / `get`（含 `runState`） | `manage_subagents` / `get` |
| 读取聊天记录 | `read --conversation-id <id>`（读 `transcript.jsonl`） | `read --conversation-id <id>` | 读子对话 `transcript.jsonl` |
| 归档 / 取消归档 | CLI 无独立 archive 标记；可用 `compact` 压缩空闲会话 | `update --archived true\|false` | 同桌面标注 |
| 重命名 / 置顶 / 星标 / 标签 | CLI 无侧栏标注字段 | `update --title/--pinned/--starred/--tag/--group-id` | 同桌面标注 |
| 清理 / 删除 | `clean`（`agy conversations clean`，不可逆） | `delete`（不可逆，优先用归档） | — |

## 关键事实与安全边界

1. **存储分离**：`agy` CLI（`~/.gemini/antigravity-cli`）与本地 Antigravity Desktop App 左侧栏（`~/.gemini/antigravity`）使用不同的数据目录。外部调用 `trigger_agy_task.py` 成功后，会话落盘在 CLI 会话库中（可用 `list` / `read` / `agy --resume <id>` 查看，或配合 `agy --remote-control` 在浏览器图形界面接管），**不会**自动出现在本地 Desktop App 左侧栏。
2. **默认计划模式**：所有写操作（`create`、`resume`、`compact`、`clean`、`update`、`delete`）默认只打印 JSON 计划，必须显式传 `--execute` 才实际修改状态。
3. **防重复与隐私卫生**：
   - `create` / `resume` 执行时要求全新的 `--output-dir`（位于当前任务的 `playground/` 下，禁止写入 skill 目录），以独占 `result.json` 防止重复创建。
   - 共享 skill 与仓库提交严禁包含真实绝对路径、本机用户名、真实 `conversationId`/`projectId`、token 或内部端口；运行态产物仅保留在本地项目目录。
   - `trigger_agy_task.py` 会主动剥离所有 `ANTIGRAVITY_*` / `CODEX_*` 桌面环境变量，确保在任何环境执行都能真实复现外部调用。

## 路径一：外部可复现触发与管理（常规默认：`scripts/trigger_agy_task.py`）

先确认本机 `agy --version` 与可用模型：

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py models
```

### 1. 创建新对话（先看计划，获授权后加 `--execute`）

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py create \
  --cwd <workspace> \
  --model <model-id-from-agy-models> \
  --sandbox \
  --prompt-file <project>/playground/prompt-1.txt \
  --output-dir <project>/playground/agy-runs/run-01
```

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

### 3. 列表、回读校验与读取聊天记录（Read Chat）

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py list --limit 20 --sort age
python3 <skill-dir>/scripts/trigger_agy_task.py verify --conversation-id <conversation-id>
python3 <skill-dir>/scripts/trigger_agy_task.py read --conversation-id <conversation-id> --messages-only --tail 20
```

### 4. 压缩与清理（默认只出计划，加 `--execute` 才执行）

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py compact --conversation-id <conversation-id>
python3 <skill-dir>/scripts/trigger_agy_task.py clean --conversation-id <conversation-id>
```

### 5. 接入 `ChatEvent` 通用事件触发中枢

需要由外部事件（文件变化、GitHub/社区更新、Webhook、自定义 Producer）或其他工具统一触发 Antigravity 时，优先通过 `ChatEvent`（状态归口 `~/.chatarch/chatevent/`，密钥归口 `~/.chatarch/tokens/ChatEvent/`）注册 `target.kind = "antigravity"`：

- `ChatEvent` 守护进程统一托管游标、去重、冷却限流、Producer SHA256 审批门控和 `<untrusted_event_data>` 提示注入隔离。
- 命中事件后底层调用同一外部 `agy --print` / `--conversation <id>` 协议，并落盘交付回执，使 Hermes、Codex、Antigravity、Claude Code、Gemini CLI 复用同一事件触发入口。

## 路径二：仅限 Antigravity 桌面宿主内部

只有在**已经处于 Antigravity 桌面会话内部**时才使用：

- **父子多轮协作**：`invoke_subagent` + `send_message`（`TypeName: "self"` 继承完整桌面工具）。
- **桌面左侧栏管理**（`scripts/create_desktop_conversation.py`）：
  - `create --title "..." --model flash --prompt-file ... --output-dir ... --wait --execute`
  - `list` / `get --conversation-id <id>` / `read --conversation-id <id> --messages-only`
  - `update --conversation-id <id> --archived true --execute`（归档；也可设 `--title`、`--pinned`、`--starred`、`--tag`、`--group-id`）
  - `delete --conversation-id <id> --execute`（永久删除；默认优先用 `update --archived true`）

协议细节与限制见 [协议与边界](references/protocol-and-limits.md)；真实验证范围见 [已验证行为与边界](references/validated-behavior.md)。
