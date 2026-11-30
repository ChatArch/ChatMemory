---
name: gemini-cli-worker-orchestration
description: 从 Hermes、Codex、Claude Code 或脚本调用 Gemini CLI 外部 worker，以 headless 结构化输出、显式会话 ID 和 resume 执行及验收任务；覆盖认证、权限和计费边界。
reference:
  - hermes-external-agent-cli-orchestration: "由 Hermes 调度时复用 terminal/process 监督、工作目录隔离和独立验收"
---

# Gemini CLI Worker Orchestration

把 `gemini` 作为外部执行进程，由调用方提供任务契约、监督进度并验收结果。适用于有界分析、代码任务和可恢复的多轮工作；这是 Gemini CLI，不是 Gemini 桌面应用或 Antigravity CLI（`agy`）。用户指定 Gemini 时保留该选择，认证不可用应说明阻塞，不自动换产品。

命令与版本陷阱见 [Gemini CLI 运行契约](references/gemini-cli-contract.md)。指南依据官方文档及 0.71.1 帮助/静态源码核对；它不代表某台机器已通过模型、工具或 resume 实测。机器路径、真实 session ID、provider、认证来源和结果放在项目记录或本机 skill，密钥留在凭据系统。

## 先确定运行环境

1. 在真正启动 worker 的 shell 核对 `command -v gemini`、`gemini --version`、`gemini --help`。不要把交互式终端的 PATH、环境变量和认证状态推断到父 Agent 的子进程。
2. 明确有效认证类型：Gemini API key、Vertex AI/ADC 或适用的企业 Code Assist。API-key lane 由经过审查的启动器将凭据加载到子进程，确认有效 auth type 与之匹配；缺失或模式冲突时直接失败，不进入交互式登录或改写全局登录状态。
3. 选择当前 provider/项目有权访问的精确模型。模型目录可见、认证有效、文本调用、工具执行和计费扣款各自验收，不互相替代。模型查询命令也可能刷新认证，不能统称离线检查。
4. 固定工作目录和必要规则文件；`GEMINI.md`、项目配置、全局上下文及启动 hooks 均可能影响进程。把必须遵守的 workspace/项目规则显式交给 worker，不假设其他 Agent 的上下文会自动继承。
5. 并行写任务使用独立 worktree；启动前理解已有 Git 改动。初次和恢复均使用同一工作目录、配置根、认证/provider 与权限配置；变更时先说明影响。

## Headless 输入与持久会话

默认使用 `-p`，不需要桌面应用或 PTY。stdin 可以携带任务上下文，`-p` 是追加其后的执行指令。调用器优先使用 argv 数组和 stdin，不把任务文本、文件内容或秘密拼成 shell 命令。

每个任务先登记新 session ID，再启动进程。支持 `--session-id` 的版本可预分配 UUID；较旧版本从结构化输出捕获 CLI 实际 ID，不借用其他产品的创建/恢复参数。

以下为命令形状，需先完成认证、上下文和权限预检，并由父调用器设置总体超时。确认 `__worker_no_mcp__` 不是有效服务器名；需要 MCP 的任务改为经过审查的实际 allowlist。`<run-dir>` 应已存在，文件权限适合保存任务内容。

```bash
cd "<workdir>"
umask 077

# 新任务：先登记 new-session-id、cwd、模型和输出路径
gemini --session-id "<new-session-id>" \
  --model "<verified-model>" --approval-mode plan -e none \
  --allowed-mcp-server-names __worker_no_mcp__ \
  --output-format json -p "完成 stdin 中的任务，按约定报告结果与未完成项。" \
  < "<task-input-file>" > "<run-dir>/first.json" 2> "<run-dir>/first.stderr"

# 同一任务继续：使用原 ID 与相同 cwd，每轮保留独立输出
gemini --resume "<session-id>" \
  --model "<verified-model>" --approval-mode plan -e none \
  --allowed-mcp-server-names __worker_no_mcp__ \
  --output-format json -p "根据 stdin 中的验收反馈继续原任务。" \
  < "<followup-input-file>" > "<run-dir>/followup.json" 2> "<run-dir>/followup.stderr"
```

`--session-id` 用于新建，ID 已存在应使用 `--resume`。它与 `--resume`、`--session-file` 互斥。多 worker 不使用 `--resume latest` 或会变化的列表序号；会话归属于项目根目录，换目录可能找不到历史或在错误位置执行工具。

登记至少包含：任务/worker ID、CLI 版本、cwd/worktree、session ID、请求及实际模型（若输出提供）、非秘密认证/provider 标识、配置根、权限模式、prompt/输出路径、最近终态与已验证副作用。把已分配 ID、历史已落盘、具有可恢复内容分开记录；错误 JSON 也可能带 ID。找不到时先核对配置根与目录。若启动空记录使原 ID 既不能新建又不能普通 resume，先核对实际副作用，确认可安全重试后分配新 ID，并关联原失败记录，不悄悄重做任务。

## 权限与上下文

| 任务 | 运行约定 |
| --- | --- |
| 仅分析显式输入 | 使用经过核对的纯文本配置，禁用内置工具、MCP、扩展和 hooks；同时审查自动上下文 |
| 读取仓库/调研 | `--approval-mode plan` 配合所需读取工具及已审查 policy；仍可能读取文件或使用外部工具 |
| 修改代码 | 独立 worktree，按范围配置编辑、shell 与网络权限；需要自动编辑时可使用 `auto_edit`，工具执行仍遵循有效 policy/沙箱 |

- `plan` 不等于禁用所有工具；`--allowed-tools` 是免确认放行列表，不是禁用开关。
- `-e none` 只禁扩展，不会顺带禁 MCP、hooks 或 `GEMINI.md`。不要使用 `--yolo` 解决非交互工具被拒问题。
- 0.71.1 的限制性配置包括 `tools.core: []`、`skills.enabled: false`、`hooksConfig.enabled: false`，还要关闭继承的工具 discovery command 并限制 MCP。不能用本地 `admin.mcp.enabled: false` 保证禁用 MCP。按 [运行契约](references/gemini-cli-contract.md#权限配置的边界) 确认合并与生效条件，不把这些设置当成通用沙箱。
- `context.fileName: []` 在 0.71.1 不能保证清空上下文。空 cwd 也不能排除全局/上层指令；需要严格输入边界时使用经过核验的隔离环境，显式准备认证和上下文，而非临时更换配置根后继续使用旧会话。
- 严格“只处理显式文本、不读取任何既有仓库/全局上下文”的任务，先准备有文件可见性证据的受控运行环境，再按[配置参考](https://geminicli.com/docs/reference/configuration/)核对有效设置。本指南的命令示例不单独提供该隔离环境；若启动器、可见目录和上下文来源尚未核验，停在准备阶段，不能启动默认示例后宣称满足输入隔离。
- 非交互运行不能等待人工确认。工具权限不足时返回阻塞信息，由父 Agent 在已有授权范围内调整配置，再以同一 ID 继续；不自动扩大权限。

## 输出、取消和验收

一次任务用 `--output-format json`；需要过程观察时用 `stream-json`，按 JSONL 增量解析，并持续读取 stdout/stderr，限制输入和日志大小。保持两个输出通道分离，认证失败等错误也可能以 JSON 写到 stderr。

- JSON：检查进程退出码、完整解析、`error` 和预期 `response`/产物；`response` 是模型文本，业务 JSON/schema 要另验。
- stream-json：记录 `init` 的会话标识和工具事件，必须观察到终态 `result` 且 `status=success`；检查此前错误和失败的工具结果。流被截断或只收到部分文本不能算成功。
- 父进程设置 deadline、重试预算和输出上限。CLI 没有可通用套用的 `--timeout` 参数；由所属 process manager 取消，给进程及子工具短暂清理时间，确认已退出后再接管同一 session。
- 超时、断线或取消后先查实际 diff、文件、PR/发布等副作用。恢复 prompt 带上观察结果，避免重复执行；认证/权限/额度错误应分类处理，不盲目重试。
- `exit 0`、会话 ID 或 worker 的 PASS 自述都不足以验收。代码任务由父 Agent 回读 diff、产物和适用测试；最后保存终态、session ID、用量（若提供）及验收结论。

## 认证和 Credits

Google 2026-05-19 的[迁移公告](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)明确，个人 Free / Google AI Pro / Ultra 的 Gemini CLI 请求入口于 2026-06-18 转往 Antigravity；企业及付费 API 路径继续支持。部分 CLI 认证文档仍保留旧个人登录说明，不能据此承诺个人订阅可调用 Gemini CLI。

Gemini API 项目、企业许可证、Google AI 产品订阅和额外 AI credits 分别记录。API 的 tier/限额及计费按其[官方 Billing](https://ai.google.dev/gemini-api/docs/billing)和实际项目账单核对；不要将 Gemini App / Antigravity 可用的 credits 余额推断为 API-key 额度，也不要把响应中的 token usage 当成已确认的扣款金额。

验收分开记录：CLI 启动、认证、最小文本响应、无害工具操作、同一会话恢复、账单来源。未授权消费时只做帮助/配置/源码检查；有 key 缺失的证据应报告认证未就绪，不能写成模型请求成功。
