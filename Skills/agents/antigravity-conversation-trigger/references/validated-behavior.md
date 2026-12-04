# 已验证行为与证据边界

2026-12-04，在用户授权下完成了 Antigravity Sidecar 唤醒接收端（离线与 `ChatEvent` 互通验证）、跨工具外部 CLI 触发（Codex → Antigravity、`ChatEvent` → Antigravity）以及桌面内部管理能力的验证。

## 已验证

1. **官方 Sidecar (`agentapi`) 唤醒接收端与 `ChatEvent` 互通（离线替身验证）**：
   - 使用 `sidecar_wake_server.py` + `wake_desktop_sidecar.py` 与受控 `agentapi` 替身完成 6 项验证：
     - 缺签名 → `HTTP 401`；错签名 → `HTTP 401`；过期时间戳（`-600s`）→ `HTTP 401`；合法报文重放 → `HTTP 409`；
     - 外部客户端（清空全部 `ANTIGRAVITY_*` 环境变量）签名调用 `new` 与 `send` 均返回 `HTTP 200` 并正确触发 `agentapi new-conversation` 与 `agentapi send-message`；
     - 原生 `ChatEvent` 0.3.1 `TriggerEngine` 通过 `target.kind = "webhook"` + `secret_ref = "antigravity-wake"` 成功向本 Sidecar 投递签名事件并收到 `HTTP 200` 持久回执。
   - **待用户手动开启后的实机验收**：按照官方安全边界，脚本不修改 `~/.gemini/config/config.json`；需用户在 Antigravity Automations / Sidecars 面板手动启用 `chatevent-wake` 并选择 `projectId` 后，再用真实 `agentapi` 做实机桌面左侧栏闭环验收。
2. **跨工具外部 CLI 触发（Codex → Antigravity、Hermes → `ChatEvent` → Codex & Antigravity）**：
   - 真实 Codex 会话、隔离 `ChatEvent` 引擎以及真实 Hermes 会话（在剥离全部 `ANTIGRAVITY_*` 环境变量后通过 `chatevent trigger wake`）均成功新建并回读持久化对话：
     - Hermes → `chatevent trigger wake --target-kind codex`（`mode: "app_server"`）成功创建持久化 Codex / ChatGPT 桌面线程并返回 `codex://threads/<id>` 与回复；
     - Hermes → `chatevent trigger wake --target-kind antigravity`（`mode: "cli"`）成功创建持久化 Antigravity CLI 对话并经 `agy conversations list` 独立回读核验通过。
3. **外部 CLI 已知边界**：
   - 实测 `agy --remote-agent --print` 返回 `error: --remote-agent does not support --print yet`。
   - `agy` CLI 会话存储于 `~/.gemini/antigravity-cli`，不自动显示在 Antigravity Desktop App 左侧栏；需要外部工具直接写入桌面左侧栏时应走上述官方 Sidecar (`agentapi`) 路径。

真实本机目录、用户名、项目 ID、测试会话 ID 与运行日志仅保存在来源任务的本地私有目录，绝不写入共享 skill。
