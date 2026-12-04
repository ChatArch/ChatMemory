# 协议与边界

以下调用面核对于 Antigravity CLI (`agy`) 1.5.23、Antigravity App 2.37.0、`ChatEvent` 0.3.1 触发引擎以及内置 `conversations` skill 规范。版本升级后先核对 `agy --help`、`agy conversations --help`、`agy models` 与当前文档，不猜字段。

## 1. 外部可复现路径（常规默认：`agy` CLI / ACP / `ChatEvent`）

任何外部进程（Codex、`ChatEvent` 守护进程、cron、普通终端）均可通过本机 `agy` 登录态直接触发，**不依赖**任何 `ANTIGRAVITY_*` 桌面宿主环境变量。

### 1.1 `agy` CLI 生命周期命令

| 能力 | 底层命令 / 存储 | 说明 |
| --- | --- | --- |
| 新建对话 | `agy --print "<prompt>" --output-format json --print-timeout <N>s` | 返回 `conversation_id`、`status`（大写 `"SUCCESS"`）、`response`、`num_turns`、`usage` |
| 继续对话 | `agy --conversation <id> --print "<prompt>" --output-format json` | 自动化必须显式传 `<id>`，不盲用 `--continue` |
| 列出对话 | `agy conversations list --limit <N> --sort <age\|size>` | 独立回读核验持久化 |
| 读取聊天记录 | `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl` | 逐行 JSONL（`step_index`、`source`、`type`、`content`、`created_at`）；长内容可查 `transcript_full.jsonl` |
| 压缩空闲会话 | `agy conversations compact [--undo\|--delete-backups] --yes [id...]` | 保留备份，支持恢复；无独立 `archive` 标志位 |
| 删除 / 清理 | `agy conversations clean [--older-than ...\|--min-size ...\|--keep-recent N] --yes [id...]` | 永久删除，默认先 `--dry-run` / plan |
| 图形界面接管 | `agy --resume <id> --remote-control` / `agy remote-control start` | 浏览器端 Antigravity 图形界面与 CLI 会话双向同步 |

常用执行参数：`--model <id>`（来自 `agy models`）、`--effort <low|medium|high|xhigh|max>`、`--mode <accept-edits|auto|plan>`、`--sandbox`、`--dangerously-skip-permissions`（仅限明确授权）、`--project <id-or-name>`、`--print-timeout <duration>`。

### 1.2 `agy acp`（长连接协议客户端）

`agy acp` 提供 stdio JSON-RPC 的 Agent Client Protocol 服务，架构上对标 `codex app-server --listen stdio://`，复用 `agy` 登录态、工具与配置，适合需要持久协议连接的外部集成。

### 1.3 `ChatEvent` 统一触发中枢（生态接入）

`ChatEvent`（状态归口 `~/.chatarch/chatevent/`，密钥归口 `~/.chatarch/tokens/ChatEvent/`）以可插拔 Wake Targets 打通多平台外部唤醒：

| `target.kind` | 底层触发协议 | 鉴权与保护机制 |
| --- | --- | --- |
| `antigravity` | `agy [--conversation <id>] --print <prompt> --output-format json` | 复用本机 `agy` 登录；由 Producer SHA256 审批门控 + `<untrusted_event_data>` 隔离边界保护 |
| `codex` | 本机 Codex CLI / App Server | 复用本机 Codex 登录，线程与桌面端共享本地存储 |
| `hermes` | `POST http://127.0.0.1:18791/v1/chatevent/wake` | 强制 `HMAC-SHA256` + `±300s` 时间窗 + Nonce 防重放 + `trigger_id` 激活状态绑定 |
| `claude` / `gemini` | `claude -p --bare --output-format json` / `gemini --output-format json -p` | 无头 JSON CLI + 独立回执落盘 |
| `webhook` / `command` | 签名 HTTP 回调 / 固定参数子进程 | `webhook` 支持 `HMAC-SHA256`；`command` 仅传白名单最小环境 |

## 2. 仅限 Antigravity 桌面宿主内部的路径

以下两类接口**不能从外部进程直接复现**，仅在当前已运行于 Antigravity 桌面会话内部时使用：

### 2.1 父子对话（`invoke_subagent` + `send_message`）

- 创建带 `metadata.parentConversationId` 的子对话，支持按 `conversationId` 多轮续发；`TypeName: "self"` 完整继承桌面宿主工具。

### 2.2 本地 `ConversationService`（Connect HTTP+JSON）

运行中的桌面 Language Server 向**内部子进程**注入 `ANTIGRAVITY_LS_ADDRESS`、`ANTIGRAVITY_CSRF_TOKEN`、`ANTIGRAVITY_CONVERSATION_ID`、`ANTIGRAVITY_PROJECT_ID`，暴露：

```text
POST http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/<Method>
```

必需请求头：`Content-Type: application/json`、`Connect-Protocol-Version: 1`、`x-antigravity-csrf-token: $ANTIGRAVITY_CSRF_TOKEN`。

| 方法 | 作用 | 边界 |
| --- | --- | --- |
| `CreateConversation` | 在桌面左侧栏创建顶层独立对话（可选 `projectId`、`title`、`model`、`tags`、`prompt`） | 需显式传 `$ANTIGRAVITY_PROJECT_ID`；仅支持首轮 `prompt`，未文档化对已有顶层对话追加新轮 |
| `GetConversation` / `ListConversations` | 查询元数据、标注与 `state.runState` | 只读查询 |
| `UpdateConversation` | 修改 `title`、`archived`、`pinned`、`starred`、`tags`、`conversationGroupId` | 归档优先于删除 |
| `DeleteConversation` | 永久删除对话及全部内容 | 不可逆 |

桌面对话历史 transcript 位于 `~/.gemini/antigravity/brain/<id>/.system_generated/logs/transcript.jsonl`。

## 3. 安全、隐私与幂等规则

- 外部触发脚本 `trigger_agy_task.py` 主动剥离 `ANTIGRAVITY_*` / `CODEX_*` 桌面环境变量，并严格校验 `conversationId` 为 UUID，防止路径穿越。
- 所有写命令默认仅打印计划，`--execute` 才实际执行；`create` 拒绝复用已有 `result.json` 目录，断线未拿到 ID 时记录 `creationState: "unknown"` 且不自动重发。
- 共享仓库与输出严禁包含真实绝对路径（含用户名）、真实会话/项目 ID、`ANTIGRAVITY_CSRF_TOKEN` 或 `ANTIGRAVITY_LS_ADDRESS`。

## 官方参考

- [Headless mode](https://antigravity.google/docs/cli/headless/)
- [CLI reference](https://antigravity.google/docs/cli/reference)
- [ACP](https://antigravity.google/docs/ide/extensions/acp)
- [Resume / Import](https://antigravity.google/docs/cli/commands/resume)
- [Remote Control](https://antigravity.google/docs/remote-control/)
