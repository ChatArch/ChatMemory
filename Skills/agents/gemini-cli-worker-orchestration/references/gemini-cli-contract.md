# Gemini CLI 运行契约与证据

观察日期：2026-11-29。公开文档用于工作流依据，Gemini CLI 0.71.1 的帮助与静态实现用于补足版本细节；没有将命令模板标为端到端成功实测。升级后先回读真实帮助和有效配置，尤其是新建/恢复参数、终态格式和配置合并。

## 官方资料各自解决什么问题

| 来源 | 应用于外部 worker 的内容 |
| --- | --- |
| [Headless reference](https://geminicli.com/docs/cli/headless/) | `-p`、stdin、JSON/JSONL 输出和错误分类 |
| [Automate tasks](https://geminicli.com/docs/cli/tutorials/automation/) | 将有界任务嵌入脚本、管道和自动化 |
| [Session management](https://geminicli.com/docs/cli/session-management/) | 项目归属、持久历史、按 ID 恢复 |
| [Configuration](https://geminicli.com/docs/reference/configuration/) | 配置来源、工具、扩展、hooks、认证和上下文 |
| [Policy engine](https://geminicli.com/docs/reference/policy-engine/) | 工具权限判定与非交互拒绝；区别于 OS 沙箱 |
| [Trusted folders](https://geminicli.com/docs/cli/trusted-folders/) | 项目配置、环境和 MCP 的信任条件 |
| [Authentication](https://geminicli.com/docs/get-started/authentication/) | API key、Vertex/ADC、企业认证所需配置；个人权益需与迁移公告对照 |
| [迁移公告](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/) | 个人套餐迁移的明确日期和保留的企业/API 路径 |

这是将官方 headless/session/policy 机制组合成外部 worker 协议的指南，不把父 Agent 的监督规则冒称为 Google 提供的单一外部调度器。

## 0.71.1 的创建、输出与恢复细节

- `--session-id` 创建新 ID；`--resume` 恢复旧 ID。已存在的创建 ID 会被拒绝，不能用它代替 resume；`--session-file` 是另一种输入形式，三者互斥。
- stdin 作为上下文，`-p` 的文本追加其后。该版本 stdin 实现有 8 MiB 上限；父调用器仍应设置适合任务的更小输入预算。
- `json` 的外层对象提供 `response`、`stats`，错误时可有 `error`；模型生成的业务内容不会自动变成经过 schema 验证的 JSON。
- `stream-json` 提供 `init`、`message`、`tool_use`、`tool_result`、`error`、`result` 等事件。模型文字、工具事件和最后的 `result` 分别处理；仅收到 `init` 不代表任务或持久化已成功。
- 认证失败可以在 stderr 输出带 `session_id` 的错误 JSON，即使尚未生成可恢复的聊天文件。预分配/捕获 ID、确认有历史、具有可恢复内容是三个状态；API 失败也可能已有可恢复内容，不能按退出码推断历史不存在。
- 普通 resume 列表过滤不具有可恢复内容或属于 subagent 的记录，而新建 ID 冲突检查只看文件 ID。仅有启动元数据时可能同时遇到“ID 已存在”和“无法 resume”；检查实际副作用后，为安全重试分配新 ID 并关联上次失败，不覆盖旧记录。
- 该版本 stdout `EPIPE` 有退出 0 的路径。消费者若提前关闭管道，不能只凭该退出码判定任务成功；保留原始完整结果并检查终态。

静态核对时定位官方 [v0.71.1 源码](https://github.com/google-gemini/gemini-cli/tree/v0.71.1)，或已安装包中负责 CLI 参数检查、headless 执行、JSON formatter 和 chat recording 的实现。不要用 bundle 文件哈希名作长期接口。

## 权限配置的边界

0.71.1 可使用如下非秘密配置片段限制默认能力，并结合命令行的非空 MCP allowlist 准备纯文本 lane。它是有效配置的目标形状，不是可以忽略上层覆盖、信任状态和上下文的单一隔离开关：

```json
{
  "tools": { "core": [], "discoveryCommand": "" },
  "skills": { "enabled": false },
  "hooksConfig": { "enabled": false }
}
```

- `tools.core: []` 只限制内置工具注册。skills 初始化可能重新注册工具，自定义工具发现还可增加工具；同时关闭 skills 和 discovery command，并核对最终工具来源。
- 该版本在合并后重建 `admin`，用默认管理设置与远端企业配置替换本地层。因此用户/项目设置里的 `admin.mcp.enabled: false` 不是可靠的本地禁用方案，不能照抄此字段就声称 MCP 已关闭。
- `hooksConfig.enabled: false` 禁用 hooks；`-e none` 禁用扩展。二者分别核对，不互相替代。
- 更改上下文文件名并不等于清空默认文件名集合；0.71.1 的 `context.fileName: []` 仍可保留 `GEMINI.md`。有自定义文件名的配置也不能直接称“只加载这个文件”。
- 非空 `--allowed-mcp-server-names` 可限定服务器；选择确认不存在的名字可排除所有现有服务器，需要 MCP 时换成明确列表。空字符串/空列表可能不产生限制，不使用空值表示全部禁用。
- `.geminiignore`、plan、工具 allowlist 和 trusted folders 都不能替代操作系统访问隔离。需要严格文件边界时使用适当的受控执行环境。

不把这些设置直接覆盖到用户全局配置。通过项目已审查的配置/启动器提供，并记录实际配置根和信任状态；隔离 `GEMINI_CLI_HOME` 时须显式处理认证、会话位置与上下文，不能假设原有登录会迁移过去。

## 取消和恢复验收

父调用器使用所属环境的 process manager 监督进程，设置有界总时长。0.71.1 对 SIGINT/SIGTERM/SIGHUP 有取消与退出处理；先给清理机会，再按已有授权清理尚存的子工具。取消后的服务器请求和外部副作用仍需回读，不能假设全部自动回滚。

为后续获准的真实验证分开登记：

1. 版本和参数能解析；凭据来源及有效认证模式可确定。
2. 精确模型返回预期短文本，且有完整成功终态。
3. 在允许目录执行一项无害读取/写入，父调用器验证结果。
4. 第一轮保存随机标记后结束进程；第二轮以同一 ID 和 cwd 续接，仅根据历史返回该标记，避免把答案重复放进追问。
5. 相同 session 的终态、工具结果、实际文件与账单来源分别记录。某项未运行就保留未验证状态。

不要为了完成验证主动领取 credits、充值、更换账号、覆盖登录或把认证错误当成成功。必要凭据/额度缺失时报告该项阻塞，其余静态校验仍可完成。
