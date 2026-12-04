# 协议与差异

以下调用面经 Codex CLI 0.171.0 的实际导出 schema 核对。版本升级后先检查真实帮助；需要时用 `codex app-server generate-json-schema --experimental --out <project>/playground/protocol-schema` 导出当前契约，不以旧示例猜字段。

## 连接与参数

启动 `codex app-server --listen stdio://`，通过标准输入输出交换逐行 JSON-RPC 消息。此协议不带 `jsonrpc` 字段。每个连接先发送 `initialize`，收到成功响应后发送 `initialized` 通知；实验字段需 `capabilities.experimentalApi=true`。

| 设置 | `thread/start` | `turn/start` |
| --- | --- | --- |
| 模型 | `model` | `model` |
| 推理强度 | `config.model_reasoning_effort`；无顶层 `effort` | `effort` |
| 目录 | `cwd`、可选 `runtimeWorkspaceRoots` | `cwd` |
| 沙箱 | `sandbox` 字符串 | `sandboxPolicy` 对象 |
| 命名权限 | 实验字段 `permissions` | 实验字段 `permissions` |
| 审批策略 | `approvalPolicy` | `approvalPolicy` |

`permissions` 与对应 `sandbox` / `sandboxPolicy` 互斥。用 `permissionProfile/list` 携带项目 `cwd`，读取返回 profile 的 `id` 和 `allowed`，而非自己拼权限名称。模型查询也应处理分页，并读取 `supportedReasoningEfforts`。

创建流程：`model/list` → `thread/start` → 保存 thread ID 和实际配置 → `thread/name/set` → `turn/start` → 等待对应 `turn/completed`。`thread/name/set` 和消息通知可能交错；按请求 ID、thread ID、turn ID 匹配结果。

只读持久化验收：在新的 App Server 进程中调用 `thread/read`、`thread/turns/list` 和 `thread/items/list`，按游标取需要的页。不要用重新投递模型输入来代替历史读取。

## 桌面、项目与工具

- 官方 deep link `codex://threads/<thread-id>` 打开已有本地对话。`codex://threads/new?prompt=...&path=...` 只打开并预填输入框，不自动发送。
- `threadSource` 是客户端提供的 analytics 分类，不是 `thread/list.sourceKinds`；不要用 `--thread-source cli` 冒充侧栏显示开关。
- 独立 App Server 可能不认识桌面保存的项目 ID。目录、项目注册、侧栏可见性分别验收。
- `dynamicTools` 可以保存定义，但执行仍要客户端处理 `item/tool/call`。同一模型、历史、目录和权限不能证明客户端执行器相同。
- 已加载线程的附着可复用现有 runtime；新建或冷恢复采用当前客户端扩展。完整桌面能力必须由实际宿主与工具验收证明。

## 资源与失败

只启动属于本次调用的短时进程，设有限超时，完成后正常关闭 stdin 并等待退出；必要时只终止自己创建的进程组。不要停止现有桌面服务、共享 daemon 或其他会话。

创建成功后尽早记录 ID。断线或超时后先从该 ID 读回状态，避免重复建会话或重复外部操作。桌面打开失败不改变已创建线程的事实，应保留其 ID 和链接。

如果创建请求已经发出但没有拿到 ID，缺少本地 ID 不证明服务端未创建。先用运行时间、目录和日志进行只读定位；不能消歧时保留“创建状态未知”，不自动重发 `thread/start`。已有 ID 且执行已完成时直接交付结果，尚在运行时读取或等待，不自动重投任务。

## 官方来源

- [App Server 协议](https://learn.chatgpt.com/docs/app-server)
- [CLI 命令](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- [桌面 deep links](https://learn.chatgpt.com/docs/reference/commands#deep-links)
- [配置参考](https://learn.chatgpt.com/docs/config-file/config-reference)
