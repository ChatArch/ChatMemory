# 协议与边界

以下调用面核对于 Antigravity App 2.37.0、Antigravity CLI (`agy`) 1.5.23 与内置 `conversations` skill 文档。版本升级后先核对当前内置文档与 `agy --help`，不凭旧记忆猜字段。

## 1. 本地 `ConversationService`（Connect HTTP+JSON）

运行中的 Antigravity 桌面 Language Server 暴露本地 `product.v1.ConversationService`：

```text
POST http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/<Method>
```

必需请求头：

- `Content-Type: application/json`
- `Connect-Protocol-Version: 1`
- `x-antigravity-csrf-token: $ANTIGRAVITY_CSRF_TOKEN`

桌面宿主自动注入的常用环境变量：

- `ANTIGRAVITY_LS_ADDRESS`：`host:port`（不含 scheme）
- `ANTIGRAVITY_CSRF_TOKEN`：本地请求鉴权 token（严禁输出到日志或产物）
- `ANTIGRAVITY_CONVERSATION_ID`：当前调用会话 ID
- `ANTIGRAVITY_PROJECT_ID`：当前会话所属桌面项目 ID（若有）

### 方法摘要

| 方法 | 作用 | 关键请求字段 | 备注 |
| --- | --- | --- | --- |
| `CreateConversation` | 创建独立桌面对话并可选发送首轮 prompt | `projectId`, `environmentId`, `title`, `tags`, `model`, `prompt` | `prompt` 为 `[{"text": "..."}]`；省略则创建空闲对话；`environmentId` 依赖 `projectId`；`model` 默认 `"flash"`，支持 `"flash_lite"` / `"flash"` / `"pro"` 或具体模型 ID |
| `ListConversations` | 列出本地交互式对话 | `pageSize`, `pageToken`, `projectId`, `parentConversationId`, `tags`, `includeArchived` | 默认隐藏已归档与 Agent 启动的子对话；`parentConversationId: ""` 仅列顶层对话 |
| `GetConversation` | 读取元数据、用户标注与运行态 | `conversationId` | 返回 `metadata`、`annotations` 与 `state`（`summary`、`runState`、`updateTime`） |
| `UpdateConversation` | 局部更新用户可编辑标注 | `conversationId`, `annotations` | 支持 `title`、`archived`、`pinned`、`starred`、`tags`、`conversationGroupId` |
| `DeleteConversation` | 永久删除对话及全部内容 | `conversationId` | 不可逆；若需保留记录请改用 `UpdateConversation` 设置 `archived: true` |

`state.runState` 枚举：`RUN_STATE_IDLE`、`RUN_STATE_RUNNING`、`RUN_STATE_CANCELLING`。

### 边界说明

- **不自动推断 `projectId`**：调用 `CreateConversation` 时服务端不会默认继承当前会话项目；需要归属当前项目时必须显式传 `$ANTIGRAVITY_PROJECT_ID`。
- **不提供文档化的多轮追加接口**：内置 `conversations` 文档仅涵盖创建（带可选首轮 `prompt`）、读取、列表、标注更新和删除。需要多轮双向协作时，桌面会话内应使用 `invoke_subagent` + `send_message`；外部自动化应使用 `agy --conversation <id> --print`。
- **与 `invoke_subagent` 的区别**：
  - `invoke_subagent` 创建的对话在 `GetConversation` 中带有 `metadata.parentConversationId`（指向父对话），不直接混入默认顶层列表。
  - `CreateConversation` 创建的对话无 `parentConversationId`，`metadata.rootConversationId == id`，直接出现在桌面左侧栏。

## 2. 外部进程入口（`agy` CLI / ACP / SDK）

| 路径 | 入口 | 适用场景 | 边界 |
| --- | --- | --- | --- |
| Headless CLI | `agy --print` / `agy --conversation <id> --print` | 外部脚本新建并按明确 ID 续跑 | 支持 `--model`、`--effort`、`--mode`、`--sandbox`、`--project`、`--output-format json`、`--print-timeout`；不自动等同于本地 App 左侧栏同一会话 |
| ACP Server | `agy acp` | 外部应用通过 stdio JSON-RPC 持久集成 | 复用 CLI 登录、工具与设置，不是桌面 App 侧栏控制 API |
| Python SDK | `google.antigravity` | 自建独立 Python agent runtime | 走独立 API key / Vertex 身份，不等同于桌面订阅会话 |
| Remote Control | 官方远控界面 | 浏览器图形化查看活跃 CLI 会话 | 交互连接随 CLI 退出关闭，不等同于本地桌面 App 列表归属 |

## 3. 安全与幂等规则

- 写操作（`create`、`update`）默认走 plan 模式，仅在显式授权加 `--execute` 时发请求。
- `CreateConversation` 发出前落盘 `creationState: "requesting"`；若请求发出后连接中断或超时且未收到 ID，状态标为 `"unknown"`，先以 `ListConversations` 按时间/项目/标签只读定位，绝不自动重发以免创建重复对话。
- 任何日志、JSON 产物和汇报文本均不得包含 `ANTIGRAVITY_CSRF_TOKEN` 或 `ANTIGRAVITY_LS_ADDRESS` 的明文值。

## 官方与内置参考

- 内置 `conversations` skill（Antigravity 本地 `ConversationService` 规范）
- [Headless mode](https://antigravity.google/docs/cli/headless/)
- [CLI reference](https://antigravity.google/docs/cli/reference)
- [ACP](https://antigravity.google/docs/ide/extensions/acp)
- [Resume / Import](https://antigravity.google/docs/cli/commands/resume)
- [Remote Control](https://antigravity.google/docs/remote-control/)
