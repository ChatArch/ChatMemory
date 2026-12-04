---
name: codex-app-server-task-trigger
description: 用外部脚本通过本机 Codex App Server 创建持久化任务，指定模型、推理强度、权限和目录，并独立回读结果、按需打开桌面对话。适用于应用或自动化触发本机 Codex；不代替云端 Workspace Agents，也不保证完整桌面工具继承。
---

# Codex 外部任务触发

把外部输入交给本机 Codex 执行，并交付可续接的真实 thread ID。使用现有 Codex 登录，通过专用、限时的 stdio App Server 进程执行；不需要内部 `create_thread` 工具或桌面点击。

## 使用边界

- 用户要求真实创建时直接在已授权范围运行，不再重复询问。仅解释、安装或验证 skill 时，不顺带创建模型会话；helper 默认只输出计划，`--execute` 才创建。
- 显式确认目标主机和目录。`cwd` 与 `runtimeWorkspaceRoots` 指执行范围，不自动代表桌面项目归属。App 保存的 project ID 未必被独立 App Server 识别；若明确传入后被拒绝，报告失败，不静默换项目。
- 模型与推理强度从实际 `model/list` 验证，不根据显示名猜 ID，不静默降级。权限拆成沙箱/命名 profile 与审批策略；`never` 表示不向人请求批准，不表示解除沙箱。完整访问只用于用户已明确授权的任务。
- 独立客户端不自动继承桌面 IPC、动态工具、浏览器或电脑控制。该 helper 不实现交互式审批或客户端工具执行；遇到此类请求记录并拒绝，改用有相应宿主支持的执行方式。不要复制内部 pipe、伪造桌面身份或绕过客户端限制。

## 运行

先核对当前 `codex --version`、`codex app-server --help`；协议发生变化或需要命名权限 profile 时读 [协议与差异](references/protocol-and-limits.md)。使用已安装的 CLI，不为此安装或升级整套环境。

把任务写入当前任务目录的 prompt 文件，输出目录也放在当前任务的 `playground/` 或调用者指定的位置。不要把运行态结果、日志、凭据或真实机器事实写入共享 skill 安装目录。

```bash
python3 <skill-dir>/scripts/trigger_task.py \
  --cwd <workspace> \
  --model <available-model-id> --effort <supported-effort> \
  --title "外部任务测试" \
  --prompt-file <project>/playground/prompt.txt \
  --output-dir <project>/playground/task-runs \
  --sandbox read-only --approval-policy never
```

这条命令只展示计划。已获用户创建授权时加 `--execute`；需要在桌面打开时加 `--open`。用户指定完整文件系统权限时显式使用 `--sandbox danger-full-access`，不要把它设成所有任务的默认值。命名权限 profile 用 `--permissions <profile-id>`，与 `--sandbox` 互斥；可用性先由 `permissionProfile/list` 校验。

helper 的职责是创建一次、保存 ID、执行一轮、关闭专用进程，再从独立进程验证持久化。它不因模型失败、超时、验证失败或桌面打开失败自动创建第二条。失败后先读 `result.json` 中的 `threadId`、阶段和错误，再按已保存 ID 检查或恢复。

`thread/start` 已发出但还没有拿到 ID 时，创建状态可能未知，不能直接换输出目录重跑。先按该次运行的时间、目录和日志用只读查询定位；无法消歧就报告状态未知。已有 ID 时先读：已完成则交付，仍运行则读取或等待，不把“恢复”自动理解成再次投递同一输入。

## 验收与交付

1. 检查服务返回的实际 model、reasoningEffort、cwd、审批策略和沙箱/profile，不能只复述请求参数。
2. 检查对应 root turn 为 `completed`，并取得真实助手输出。进程退出成功、session 空闲或消息排队成功都不足以证明任务完成。
3. 原创建进程结束后，用独立进程读回线程、轮次和条目，核对输入、标题、目录、完成状态与回复。
4. 如需桌面展示，使用 `codex://threads/<thread-id>`。报告“已请求打开”与“界面已看见”时区分证据；不能读取目标应用时如实说明，不换一种 UI 自动化绕过限制。
5. 交付线程 ID、可用链接、实际配置、回复、结果文件和资源清理状态。若任务有文件或外部副作用，另核对实际产物；打招呼成功不证明完整工具能力相同。

[已验证行为与证据边界](references/validated-behavior.md) 记录此流程的真实验证范围。新增验证优先用离线协议替身检查进程清理、参数与持久化；不为 skill 验证反复创建真实会话。
