# 已验证行为与证据边界

2026-12-04，在用户明确授权后，在 Antigravity App 2.37.0（本机 `agy` 1.5.23）环境下完成了两类桌面端真实对话创建验证，并对照只读 CLI 核查记录了边界。

## 已验证

1. **桌面内子对话（`invoke_subagent`）**：
   - 使用 `TypeName: "self"` 启动轻量问候子对话，返回独立 `conversationId` 与 transcript 日志路径。
   - 子对话执行完成后自动通过 `send_message` 将回复回传给主对话。
   - `GetConversation` 回读确认：`metadata.parentConversationId` 与 `metadata.rootConversationId` 指向父对话，`metadata.projectId` 继承当前项目，`state.runState` 转为 `RUN_STATE_IDLE`。
2. **脚本创建独立桌面对话（`ConversationService/CreateConversation`）**：
   - 使用运行环境中桌面宿主注入的 `ANTIGRAVITY_LS_ADDRESS`、`ANTIGRAVITY_CSRF_TOKEN`、`ANTIGRAVITY_PROJECT_ID`，通过纯标准库 Python HTTP+JSON 脚本调用 `CreateConversation`（指定 `projectId`、`title`、`model: "flash"`、`tags` 与首轮 `prompt`）。
   - 创建响应立即返回新 `conversation.id`、匹配的 `projectId`、`rootConversationId == id`（无 `parentConversationId`），以及 `state.runState: "RUN_STATE_RUNNING"`。
   - 随后通过 `GetConversation` 回读确认状态转为 `RUN_STATE_IDLE`，且本地 transcript 记录了完整的用户输入与模型问候回复。
3. **外部 CLI 只读面（`agy` 1.5.23）**：
   - `--version`、`--help`、`models`、`acp --help` 均正常返回，确认支持 `--print`、`--conversation`、`--model`、`--effort`、`--mode`、`--sandbox`、`--project`、`--output-format` 与 `--print-timeout`。

## 已观察到的边界

- `ConversationService` 依赖运行中桌面宿主注入的本地地址与 CSRF token；独立外部进程默认不具备这些变量，不能当作公开免鉴权外部 HTTP API。
- 内置 `conversations` 规范未文档化向已有顶层对话追加下一轮消息的接口；多轮协作在桌面会话内走 `invoke_subagent` + `send_message`，外部进程走 `agy --conversation <id> --print`。
- `agy --print` / `agy acp` 属于 CLI 运行时，未验证其新建会话自动出现在本地桌面 App 左侧栏；官方 `/resume` 文档明确 App→CLI 为克隆导入。

真实本机路径、项目 ID、测试对话 ID 与 transcript 记录保存在来源项目的私有记录中，不复制到共享 skill。复用的是决策边界、协议契约与验证方法，不把历史测试结果当成新机器当前状态。
