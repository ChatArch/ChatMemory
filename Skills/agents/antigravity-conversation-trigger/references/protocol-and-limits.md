# 协议与边界

以下调用面核对于 Antigravity App 2.37.0、Antigravity CLI (`agy`) 1.5.23、官方 Sidecars 文档、`ChatEvent` 0.3.1 与内置 `conversations` skill 规范。版本升级后先核对当前官方文档与 `agy --help`。

## 1. 外部 → 桌面左侧栏：官方 Sidecar (`agentapi`) + `ChatEvent` HMAC 协议

### 1.1 Antigravity 官方 Sidecar 机制

依据官方 [Sidecars 文档](https://antigravity.google/docs/sidecars.md)（Available on: Antigravity App）：

- 发现目录：`~/.gemini/config/sidecars/<sidecar-id>/sidecar.json`
- 启用方式：由用户在 Antigravity 桌面端 Automations / Sidecars 面板手动开启并指定 `projectId`（禁止脚本擅自改写 `~/.gemini/config/config.json` 开启）。
- 官方内置 CLI（自动注入 Sidecar `$PATH`）：
  - `agentapi new-conversation [--model <model>] -- <prompt>`：在已绑定 `projectId` 下创建真实的桌面左侧栏对话。
  - `agentapi send-message <conversation_id> <prompt>`：向已有桌面对话继续发送消息。

### 1.2 回环唤醒鉴权协议（与 `ChatEvent` → Hermes 完全一致）

- **监听地址**：仅绑定 `127.0.0.1:18792`（拒绝非回环地址）。
- **共享密钥**：`$CHATARCH_HOME/tokens/ChatEvent/antigravity-wake.secret`（默认 `~/.chatarch/tokens/ChatEvent/antigravity-wake.secret`，`0600` 常规文件，拒绝符号链接和组/其他用户权限）。
- **端点**：
  - `GET /health`：健康检查（不返回任何密钥）。
  - `POST /v1/chatevent/wake`（及 `/v1/conversations/new`、`/v1/conversations/send`）。
- **强制签名头**：
  - `X-ChatEvent-Timestamp: <unix_epoch_seconds>`
  - `X-ChatEvent-Nonce: <hex_nonce>`
  - `X-ChatEvent-Signature: sha256=<hex(HMAC_SHA256(secret, "{ts}.{nonce}.{raw_body}"))>`
- **Fail-closed 校验顺序**：
  1. 请求体 `> 262144` 字节 → `413 payload_too_large`
  2. 缺失或非法头 → `401`
  3. `abs(now - ts) > 300` → `401 expired_timestamp`
  4. `hmac.compare_digest` 校验失败 → `401 invalid_signature`
  5. `(ts, nonce)` 命中 TTL 重放缓存 → `409 replay_detected`
- **请求体**：
  - 直接触发：`{"action": "new", "prompt": "...", "model": "..."}` 或 `{"action": "send", "conversation_id": "<uuid>", "prompt": "..."}`
  - 兼容 `ChatEvent` `webhook` 载荷：省略 `action` 时，无 `conversation_id` 自动走 `new`，带 `conversation_id` 自动走 `send`。

## 2. 外部 → CLI：`agy` CLI / ACP / `ChatEvent`

| 能力 | 底层命令 / 存储 | 说明 |
| --- | --- | --- |
| 新建对话 | `agy --print "<prompt>" --output-format json --print-timeout <N>s` | 返回 `conversation_id`、`status`（大写 `"SUCCESS"`）、`response`、`num_turns` |
| 继续对话 | `agy --conversation <id> --print "<prompt>" --output-format json` | 自动化必须显式传 `<id>` |
| 列出 / 回读 | `agy conversations list --limit <N> --sort <age\|size>` | 独立持久化核验 |
| 读取聊天记录 | `~/.gemini/<app-data-dir>/brain/<id>/.system_generated/logs/transcript.jsonl` | CLI 默认 `antigravity-cli`；桌面端为 `antigravity` |
| 压缩 / 清理 | `agy conversations compact` / `agy conversations clean` | CLI 无独立 `archive` 字段；默认 `--dry-run` / plan |
| 持久协议 | `agy acp` | stdio JSON-RPC，对标 `codex app-server` |
| 图形界面接管 | `agy --resume <id> --remote-control` | 浏览器端同步查看 CLI 会话 |

已知限制：`agy --remote-agent` 当前不支持 `--print`（返回 `error: --remote-agent does not support --print yet`）。

## 3. 仅限桌面宿主内部：`invoke_subagent` 与 `ConversationService`

- `invoke_subagent` + `send_message`：当前桌面对话内的父子多轮协作。
- `ConversationService`（`http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/<Method>`，需 `x-antigravity-csrf-token: $ANTIGRAVITY_CSRF_TOKEN`）：仅限桌面宿主内部管理侧栏（`CreateConversation`、`GetConversation`、`ListConversations`、`UpdateConversation`（含 `archived`）、`DeleteConversation`），**严禁**外部进程尝试提取 CSRF token 或扫描端口。

## 官方参考

- [Sidecars & `agentapi`](https://antigravity.google/docs/sidecars.md)
- [Headless mode](https://antigravity.google/docs/cli/headless/)
- [CLI reference](https://antigravity.google/docs/cli/reference)
- [ACP](https://antigravity.google/docs/ide/extensions/acp)
- [Remote Control](https://antigravity.google/docs/remote-control/)
