# 协议与边界

以下调用面核对于 Antigravity CLI (`agy`) 1.5.23、Antigravity App 2.37.0、`ChatEvent` 触发引擎以及内置 `conversations` skill 规范。版本升级后先核对 `agy --help`、`agy models` 与当前文档，不猜字段。

## 1. 外部可复现路径（常规默认：`agy` CLI / ACP / `ChatEvent`）

任何外部进程（Codex、`ChatEvent` 守护进程、cron、普通终端）均可通过本机 `agy` 登录态直接触发，**不依赖**任何 `ANTIGRAVITY_*` 桌面宿主环境变量。

### 1.1 `agy --print` 与 `--conversation <id>`

- **新建一轮**：
  ```bash
  agy --print "<prompt>" --output-format json --print-timeout 120s
  ```
- **按明确 ID 续聊**（自动化禁止盲用 `--continue`）：
  ```bash
  agy --conversation <conversation-id> --print "<follow-up>" \
    --output-format json --print-timeout 120s
  ```
- **常用参数**：
  - `--model <id>`：必须来自 `agy models` 的真实 ID（如 `gemini-4-hydrogen-low`、`gemini-4-neon-high`）
  - `--effort <low|medium|high|xhigh|max>`：推理强度（受所选模型支持范围约束）
  - `--mode <accept-edits|auto|plan>`：执行模式
  - `--sandbox`：启用终端沙箱
  - `--dangerously-skip-permissions`：自动放行工具权限（仅限用户明确授权任务）
  - `--project <id-or-name>`：已存在的 CLI 项目 ID 或名称
  - `--print-timeout <duration>`：单轮超时限制
- **独立回读验证**：执行完成后用 `agy conversations list` 核对 `conversation_id` 已持久化落盘。
- **图形界面接管**：外部触发的 CLI 会话存储于 CLI 数据目录（与本地 Desktop App 左侧栏存储分离）；若需要图形界面实时查看/接管，使用官方 `agy --remote-control` / `agy remote-control start`。

### 1.2 `agy acp`（长连接协议客户端）

`agy acp` 提供 stdio JSON-RPC 的 Agent Client Protocol 服务，架构上对标 `codex app-server --listen stdio://`，复用 `agy` 登录态、工具与配置，适合需要持久协议连接的外部集成。

### 1.3 `ChatEvent` 生态联动

`ChatEvent`（状态归口 `~/.chatarch/chatevent/`，密钥归口 `~/.chatarch/tokens/ChatEvent/`）通过可插拔 Wake Targets 统一打通多平台触发：

| `target.kind` | 底层触发协议 | 鉴权与边界 |
| --- | --- | --- |
| `antigravity` | `agy --print --output-format json`（支持 `conversation_id` 续接） | 复用本机 `agy` 登录，外部可复现，交付回执落盘至 `deliveries/` |
| `codex` | 本机 Codex CLI / App Server（`codex exec` 或 `codex-app-server-task-trigger`） | 复用本机 Codex 登录，线程与桌面端共享本地存储 |
| `hermes` | `POST http://127.0.0.1:18791/v1/chatevent/wake` | 强制 `HMAC-SHA256` + `±300s` 时间窗 + Nonce 防重放 + `trigger_id` 激活状态绑定 |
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
| `UpdateConversation` / `DeleteConversation` | 更新标题/归档/置顶/标签或删除 | 写操作 |

## 3. 安全与幂等规则

- 外部触发脚本 `trigger_agy_task.py` 会主动剥离所有 `ANTIGRAVITY_*` / `CODEX_*` 桌面环境变量，确保在任何环境测试都能真实复现外部调用。
- 写命令默认仅打印计划，`--execute` 才实际执行，且拒绝复用已有 `result.json` 目录；请求发出后异常中断则记录 `creationState: "unknown"`，不自动重发。
- 任何输出、日志或共享文件严禁包含 `ANTIGRAVITY_CSRF_TOKEN`、`ANTIGRAVITY_LS_ADDRESS` 或其他凭据。

## 官方参考

- [Headless mode](https://antigravity.google/docs/cli/headless/)
- [CLI reference](https://antigravity.google/docs/cli/reference)
- [ACP](https://antigravity.google/docs/ide/extensions/acp)
- [Resume / Import](https://antigravity.google/docs/cli/commands/resume)
- [Remote Control](https://antigravity.google/docs/remote-control/)
