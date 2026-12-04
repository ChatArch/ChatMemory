# 已验证行为与证据边界

2026-12-04，在用户明确授权后，在 Antigravity CLI (`agy`) 1.5.23、Antigravity App 2.37.0、Codex CLI 0.171.0 及 `ChatEvent` 0.3.1 环境下完成了多路径真实闭环与离线脚本验证。

## 已验证

1. **跨工具外部触发（Codex → Antigravity）与独立脚本外部触发**：
   - 在剥离全部 `ANTIGRAVITY_*` 桌面宿主环境变量的外部环境以及实际 Codex 会话中，调用 `scripts/trigger_agy_task.py create --execute` 与 `resume --execute`：
     - 首轮返回持久化 `conversation_id`、`status: "SUCCESS"` 与真实中文回复；
     - 第二轮复用同一 `conversation_id` 返回 `num_turns: 2` 与续聊回复；
     - 独立调用 `agy conversations list` 回读确认持久化落盘；
     - 通过 `read --messages-only` 成功解析 `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl` 中的全部用户与助手消息。
2. **`ChatEvent` 真实事件 → Antigravity 端到端唤醒**：
   - 在隔离 `CHATARCH_HOME` 且剥离 `ANTIGRAVITY_*` 环境变量下，通过 `ChatEvent` 注册 `target.kind = "antigravity"`、写入事件并执行 `TriggerEngine.tick_once()`，真实创建 Antigravity CLI 对话、收到回复并落盘交付回执（`status: "succeeded"`）。
3. **外部触发 ChatGPT / Codex 对话**：
   - 在剥离 `ANTIGRAVITY_*` 环境变量的外部环境下，通过 `codex-app-server-task-trigger/scripts/trigger_task.py --execute` 成功创建持久化 Codex thread、获得回复并完成独立只读 App Server 回读校验。
4. **Antigravity 桌面宿主内部能力（仅宿主内可用，非外部接口）**：
   - `invoke_subagent`（`TypeName: "self"`）+ `send_message` 可创建带 `parentConversationId` 的子对话并自动回传。
   - `scripts/create_desktop_conversation.py create --wait --execute` 可通过本地 `ConversationService` 在桌面左侧栏创建绑定当前 `projectId` 的顶层独立对话并自动轮询至 `RUN_STATE_IDLE`；`read`、`update`（含 `--archived`）、`delete` 均已覆盖。

## 已观察到的边界

- `agy` CLI（`~/.gemini/antigravity-cli`）与本地 Antigravity Desktop App 左侧栏（`~/.gemini/antigravity`）存储隔离：从 Codex 或 `ChatEvent` 外部触发的对话会写入 CLI 会话库（可用 `list`/`read`/`agy --resume <id>`/`agy --remote-control` 查看），**不会**自动出现在本地 Desktop App 左侧栏。
- 桌面 `ConversationService` 强依赖宿主注入的 `ANTIGRAVITY_LS_ADDRESS` 与 `ANTIGRAVITY_CSRF_TOKEN`，不可由外部进程直接调用。
- `agy` CLI 提供 `compact` 与 `clean`，没有独立的 `archive` 字段；归档能力仅存在于桌面 `ConversationService` 的 `UpdateConversation(archived=true)`。

真实本机目录、用户名、项目 ID、测试会话 ID 与运行日志仅保存在来源任务的本地私有记录中，绝不写入共享 skill 或同步到 GitHub 仓库。
