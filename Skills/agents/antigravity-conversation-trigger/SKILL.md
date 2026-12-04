---
name: antigravity-conversation-trigger
description: 在 Google Antigravity 中按场景创建或触发对话：桌面会话内用 invoke_subagent / send_message 创建并续聊子对话，用本地 ConversationService HTTP+JSON 在桌面左侧栏创建绑定项目的独立对话，或在外部进程用 agy CLI / ACP 运行与续接无头任务。包含计划优先的标准库脚本、能力边界与验收步骤。
---

# Antigravity 对话创建与触发

按调用位置与交互需求，在 Antigravity 中把任务路由到正确的对话创建接口，不混用“子对话”“桌面顶层对话”和“外部 CLI 运行时”。

## 先选路径

| 需求 | 优先路径 | 能否续聊 | 归属与工具能力 |
| --- | --- | --- | --- |
| 当前 Antigravity 对话内派发子任务并多轮沟通 | `invoke_subagent` + `send_message` | 是（按 `conversationId` 随时续发） | 带 `parentConversationId`，显示在 Subagents 面板；`self` 类型完整继承当前宿主工具 |
| 在 Antigravity 桌面左侧栏创建独立顶层对话（绑定项目） | 本地 `ConversationService/CreateConversation`（HTTP+JSON） | 仅支持首轮 `prompt` 触发；未文档化对已有顶层对话追加新轮 | 无 `parentConversationId`，原生归属 `projectId` 与桌面侧栏，由桌面宿主直接运行 |
| 从 Antigravity 外部进程/自动化脚本创建并续跑 | `agy --print` / `agy --conversation <id> --print` 或 `agy acp` | 是（显式保存 `conversation_id` 续接） | 走 CLI 运行时与配置，不等同于自动写入本地桌面 App 左侧栏 |

## 使用边界

- 仅解释、安装或验证本 skill 时，不创建真实模型会话；`create_desktop_conversation.py` 默认只输出计划，显式加 `--execute` 才发送写请求。
- 在活跃的 Agent 轮次内派发并回收子任务时，优先使用 `invoke_subagent` 与 `send_message`，不要用 `ConversationService` 代替子代理编排。
- `ConversationService` 依赖桌面宿主自动注入的 `ANTIGRAVITY_LS_ADDRESS` 与 `ANTIGRAVITY_CSRF_TOKEN`；不要把这两个值打印到终端、日志、报告或共享文件中，也不要通过命令行参数传递 token。
- 独立外部进程默认拿不到上述本地环境变量；不要通过扫描端口、读取内部数据库或伪造凭据绕过宿主边界。外部集成应使用 `agy --print`、`agy acp` 或官方 SDK。
- 终端沙箱拦截本地回环端口（如连接拒绝、`"Port ... not allowed for HTTP"` 或 HTTP 403）时，仅针对该条请求在沙箱外重新确认执行。
- 共享 skill 与文档不写入真实本机路径、真实 `projectId`、`conversationId`、token 或内部端口；运行态产物一律放在当前任务目录的 `playground/` 或调用者指定的外部目录。

## 路径一：桌面内子对话（`invoke_subagent` + `send_message`）

1. 按角色调用 `invoke_subagent`（需要完整继承主对话工具时选 `TypeName: "self"`；只读调研用 `"research"`；网页交互用 `"browser"`；需要隔离代码改动时选 `Workspace: "share"` 或 `"branch"`）。
2. 保存返回的 `conversationId`；完成后系统会自动把子对话回传给主对话，不需要轮询。
3. 需要继续同一子对话时，用 `send_message(Recipient=<conversationId>, Message=...)` 续发；不要为同一子任务重复创建第二个子对话。
4. 可用 `[标题](conversation://<conversation-id>)` 在回复中提供桌面端直达链接。

## 路径二：桌面左侧栏独立对话（`ConversationService`）

协议细节见 [协议与边界](references/protocol-and-limits.md)。可用配套标准库脚本先检查计划，再显式执行：

```bash
python3 <skill-dir>/scripts/create_desktop_conversation.py create \
  --title "独立桌面对话测试" \
  --model flash \
  --tag automation \
  --prompt-file <project>/playground/prompt.txt \
  --output-dir <project>/playground/ag-runs/run-01
```

- 默认仅打印 JSON 计划（零网络请求）；已获用户授权时加 `--execute` 才会调用 `CreateConversation`。
- 默认沿用当前环境变量中的 `$ANTIGRAVITY_PROJECT_ID` 绑定项目；若要建无项目归属的对话，显式传 `--no-project`，或用 `--project-id <id>` 指定目标项目。
- 传入 `--prompt-file` 时创建后会立即进入 `RUN_STATE_RUNNING`；加 `--wait` 可按有限超时轮询 `GetConversation` 直到离开运行态。
- 每次 `--execute` 必须使用新的 `--output-dir`，脚本以独占方式写入 `result.json` 防止重复建会话。若请求发出后断线未拿到 ID，脚本会记录 `creationState: "unknown"`，先用 `list` 只读排查，不自动重试。

只读查询示例：

```bash
python3 <skill-dir>/scripts/create_desktop_conversation.py get \
  --conversation-id <conversation-id>

python3 <skill-dir>/scripts/create_desktop_conversation.py list \
  --project-id "$ANTIGRAVITY_PROJECT_ID" --page-size 20
```

## 路径三：外部进程 CLI / ACP

外部程序不在 Antigravity 桌面宿主内部时，先核对 `agy --version`、`agy --help`、`agy models`：

```bash
# 新建并执行一轮（返回 conversation_id）
agy --print "<prompt>" --output-format json --print-timeout 60s

# 按明确 ID 续接（自动化优先传 ID，不盲用 --continue）
agy --conversation <conversation-id> --print "<follow-up>" \
  --output-format json --print-timeout 60s
```

需要长连接协议客户端时使用 `agy acp`（stdio JSON-RPC）；不要将 CLI 会话自动等同于本地桌面 App 左侧栏记录。

## 验收与交付

1. 通过 `GetConversation` 核对实际返回的 `id`、`metadata.projectId`、`metadata.parentConversationId`（子对话有值、顶层对话为空）、`annotations.title` 与 `state.runState`。
2. 确认目标对话实际产生了助手回复，而不只看创建请求 HTTP 200。
3. 交付 `conversationId`、`conversation://<id>` 链接、归属关系、实际运行状态及结果文件路径；避免泄露本机地址和 CSRF token。

真实验证范围与已知边界见 [已验证行为与边界](references/validated-behavior.md)。新增验证优先用离线本地 HTTP 替身测试脚本逻辑，不为 skill 校验反复创建真实模型会话。
