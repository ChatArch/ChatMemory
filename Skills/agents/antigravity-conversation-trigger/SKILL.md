---
name: antigravity-conversation-trigger
description: 从外部进程或跨生态工具（Hermes、Codex、ChatEvent、cron、脚本）可复现地创建、续聊、读取与管理 Google Antigravity 对话：支持两条官方外部路径——(1) 通过官方 Antigravity Sidecar (`agentapi`) + ChatEvent HMAC-SHA256 回环接收端在 Antigravity 桌面左侧栏新建与续聊；(2) 通过 `agy` CLI / ACP 运行与管理独立 CLI 会话；同时区隔宿主内子对话与 `ConversationService`。
---

# Antigravity 对话外部触发与生命周期管理

根据目标对话是否需要**直接出现在 Antigravity 桌面 App 左侧栏**，选择对应的官方外部路径：

- **需要外部工具（Hermes、Codex、`ChatEvent`、脚本）直接在 Antigravity 桌面左侧栏新建并续聊** → **路径一：官方 Sidecar (`agentapi`) + `ChatEvent` HMAC-SHA256 回环唤醒**（`scripts/wake_desktop_sidecar.py`）。与 Hermes `127.0.0.1:18791/v1/chatevent/wake` 完全对称。
- **需要零 Sidecar 依赖的无头外部执行与续聊** → **路径二：`scripts/trigger_agy_task.py`（`agy` CLI / `agy acp`）**，落盘在 CLI 会话库（`~/.gemini/antigravity-cli`），可用 `agy --remote-control` 图形化接管。
- **已在 Antigravity 桌面会话内部** → 父子协作走 `invoke_subagent` + `send_message`；侧栏管理（归档/标注/删除）走 `scripts/create_desktop_conversation.py`。

## 全生命周期能力覆盖

| 操作 | 外部 → 桌面左侧栏 (`wake_desktop_sidecar.py` + 官方 Sidecar `agentapi`) | 外部 → CLI (`trigger_agy_task.py` / `agy`) | 桌面宿主内部 (`create_desktop_conversation.py`) |
| --- | --- | --- | --- |
| 新建对话 | `new`（`agentapi new-conversation`） | `create`（`agy --print --output-format json`） | `create`（`CreateConversation`） |
| 继续对话 | `send --conversation-id <id>`（`agentapi send-message`） | `resume --conversation-id <id>` | 子对话用 `send_message` |
| 列表与状态 | 读 `~/.gemini/antigravity/brain/` 或桌面宿主 `list`/`get` | `list` / `verify`（`agy conversations list`） | `list` / `get`（含 `runState`） |
| 读取聊天记录 | `trigger_agy_task.py read --app-data-dir antigravity --conversation-id <id>` | `read --conversation-id <id>` | `read --conversation-id <id>` |
| 归档 / 压缩 | 由桌面宿主 `update --archived true\|false` | CLI 无 archive 标记；用 `compact` 压缩 | `update --archived true\|false` |
| 清理 / 删除 | 由桌面宿主 `delete`（优先归档） | `clean`（默认 `--dry-run` / plan） | `delete`（默认 plan，优先归档） |
| `ChatEvent` 直接接入 | **`target.kind = "webhook"`** + `url: http://127.0.0.1:18792/v1/chatevent/wake` + `secret_ref: antigravity-wake` | **`target.kind = "antigravity"`** | 仅宿主内 |

## 路径一：外部 → Antigravity 桌面左侧栏（官方 Sidecar + `agentapi`）

Antigravity App 官方支持 Sidecar（`~/.gemini/config/sidecars/<id>/sidecar.json`），并在 Sidecar 运行环境中自动注入 `agentapi` CLI（`agentapi new-conversation` 与 `agentapi send-message`）。

### 1. 安装本地 Sidecar（一次配置，绝不自动篡改 `config.json`）

```bash
python3 <skill-dir>/scripts/wake_desktop_sidecar.py install-sidecar --execute
```

该命令会：
1. 在 `~/.gemini/config/sidecars/chatevent-wake/` 写入 `sidecar.json` 与 `wake_server.py`（仅监听回环 `127.0.0.1:18792`）；
2. 在 `~/.chatarch/tokens/ChatEvent/antigravity-wake.secret` 原子创建 `0600` 权限的 256-bit HMAC 密钥；
3. **不会修改 `~/.gemini/config/config.json`**——由用户在 Antigravity 桌面端的 **Automations / Sidecars** 面板中手动开启 **ChatEvent Wake Receiver** 并绑定目标 `projectId`。

### 2. 任意外部工具（Hermes / Codex / 脚本）触发新建与续聊

```bash
# 检查 Sidecar 在线状态
python3 <skill-dir>/scripts/wake_desktop_sidecar.py health

# 新建桌面左侧栏对话（默认 plan，加 --execute 才发签名请求）
python3 <skill-dir>/scripts/wake_desktop_sidecar.py new \
  --prompt-file <project>/playground/prompt-1.txt --execute

# 向已有桌面对话续发消息
python3 <skill-dir>/scripts/wake_desktop_sidecar.py send \
  --conversation-id <conversation-id> \
  --prompt-file <project>/playground/prompt-2.txt --execute
```

### 3. `ChatEvent` 通用事件中枢直接联动

`ChatEvent` 的 `webhook` 目标原生使用与本 Sidecar **字节级一致**的 `HMAC-SHA256` + `X-ChatEvent-Timestamp`（`±300s`）+ `X-ChatEvent-Nonce` 防重放签名协议。任何工具（Hermes、Codex、GitHub/社区 Producer、定时脚本）只需向 `ChatEvent` 发射事件，配置如下 Target 即可直接唤醒 Antigravity 桌面左侧栏对话：

```json
{
  "kind": "webhook",
  "config": {
    "url": "http://127.0.0.1:18792/v1/chatevent/wake",
    "secret_ref": "antigravity-wake",
    "timeout_seconds": 30
  }
}
```

## 路径二：外部 → Antigravity CLI（无头独立执行：`scripts/trigger_agy_task.py`）

不依赖桌面 App 运行或 Sidecar 启用，直接复用本机 `agy` 登录态（主动剥离全部 `ANTIGRAVITY_*` / `CODEX_*` 桌面环境变量）：

```bash
python3 <skill-dir>/scripts/trigger_agy_task.py models
python3 <skill-dir>/scripts/trigger_agy_task.py create \
  --cwd <workspace> --model <model-id> --sandbox \
  --prompt-file <project>/playground/prompt-1.txt \
  --output-dir <project>/playground/agy-runs/run-01 --execute
python3 <skill-dir>/scripts/trigger_agy_task.py resume \
  --conversation-id <conversation-id> --cwd <workspace> --model <model-id> --sandbox \
  --prompt-file <project>/playground/prompt-2.txt \
  --output-dir <project>/playground/agy-runs/run-02 --execute
python3 <skill-dir>/scripts/trigger_agy_task.py list --limit 20 --sort age
python3 <skill-dir>/scripts/trigger_agy_task.py read --conversation-id <conversation-id> --messages-only
```

注意：`agy --remote-agent` 当前不支持 `--print`；CLI 会话存放在 `~/.gemini/antigravity-cli`，不自动出现在桌面左侧栏。

## 路径三：仅限 Antigravity 桌面宿主内部

- **父子多轮协作**：`invoke_subagent` + `send_message`。
- **桌面侧栏管理**：`scripts/create_desktop_conversation.py`（`create` / `get` / `list` / `read` / `update --archived true|false` / `delete`）。

## 安全与隐私红线

- **绝不绕过宿主鉴权**：严禁外部扫描未公开端口、窃取或导出 `ANTIGRAVITY_CSRF_TOKEN`，也严禁脚本自行修改 `~/.gemini/config/config.json` 强行开启 Sidecar。
- **默认 plan 模式**：所有写操作默认只输出计划，显式 `--execute` 才执行。
- **共享仓库零隐私泄露**：严禁把真实本机绝对路径、个人用户名、真实 UUID/项目 ID 或密钥写入共享 skill 或推送到 GitHub。

详见 [协议与边界](references/protocol-and-limits.md) 与 [已验证行为与边界](references/validated-behavior.md)。
