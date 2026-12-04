# 已验证行为与证据边界

2026-12-04，在用户明确授权后，在 Antigravity CLI (`agy`) 1.5.23、Antigravity App 2.37.0、Codex CLI 0.171.0 及 `ChatEvent` 触发引擎环境下完成了外部可复现触发与桌面内部触发的对照验证。

## 已验证

1. **外部可复现 Antigravity 新建与续聊（`scripts/trigger_agy_task.py`）**：
   - 在显式剥离全部 `ANTIGRAVITY_*` 桌面宿主环境变量的纯外部环境下，通过 `trigger_agy_task.py create --execute` 调用 `agy --print --output-format json --sandbox`：
     - 成功返回持久化 `conversation_id`、`status: "SUCCESS"` 与真实中文回复。
   - 随后在同样剥离桌面环境变量的纯外部环境下，通过 `trigger_agy_task.py resume --conversation-id <id> --execute` 续发第二轮：
     - 成功复用同一 `conversation_id`、返回第二轮回复，并通过独立子进程 `agy conversations list` 回读确认该会话已持久化落盘。
2. **外部可复现 ChatGPT / Codex 触发（`codex-app-server-task-trigger`）**：
   - 在剥离 `ANTIGRAVITY_*` 环境变量的纯外部环境下，调用 `codex-app-server-task-trigger/scripts/trigger_task.py --execute`（`read-only` / `never`），成功创建持久化 Codex thread、获得真实回复，并由独立只读 App Server 进程回读验证通过。
3. **与 `ChatEvent` 通用事件触发生态对齐**：
   - `ChatEvent`（`~/.chatarch/chatevent/`）内置 `target.kind = "antigravity"` 适配器，底层同样通过 `agy --print --output-format json` 与 `--conversation <id>` 外部触发，无需桌面宿主环境变量，与 Hermes（HMAC-SHA256 + Nonce 入站唤醒）及 Codex 共用同一事件触发中枢。
4. **Antigravity 桌面宿主内部能力（仅宿主内可用，非外部接口）**：
   - 桌面会话内 `invoke_subagent`（`TypeName: "self"`）+ `send_message` 可创建带 `parentConversationId` 的子对话并自动回传结果。
   - 桌面会话内 `scripts/create_desktop_conversation.py` 可调用本地 `ConversationService/CreateConversation` 在桌面左侧栏创建绑定当前 `projectId` 的顶层独立对话，并通过 `GetConversation` 回读确认从 `RUN_STATE_RUNNING` 转为 `RUN_STATE_IDLE`。

## 已观察到的边界

- `agy` CLI（`--print` / `--conversation` / `acp`）与本地 Antigravity Desktop App 左侧栏使用不同的会话存储目录；外部调用 `agy` 不会自动写入本地 Desktop App 左侧栏。若需图形界面查看/接管外部触发的 CLI 会话，应使用官方 `agy --remote-control` / `agy remote-control`。
- 桌面 `ConversationService` 强依赖宿主注入的 `ANTIGRAVITY_LS_ADDRESS` 与 `ANTIGRAVITY_CSRF_TOKEN`，**不可**由 Codex、`ChatEvent` 守护进程或普通外部脚本直接调用。
- `agy --print --output-format json` 返回的 `status` 字段为大写 `"SUCCESS"`，脚本按大小写不敏感匹配。

真实本机路径、项目 ID、测试对话/线程 ID 与运行日志仅保存在来源任务的私有目录中，不复制到共享 skill。
