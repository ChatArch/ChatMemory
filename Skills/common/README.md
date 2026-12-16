# Common Skills

跨项目通用共享 skills。这里放不绑定单一 ChatArch package、但会被多个项目/机器人/工作区反复使用的流程。

## Skills

### Hermes / agent platform

- `hermes-platform-development/` — Hermes 作为智能体载体的平台开发、配置、gateway、Feishu 卡片、SSH Mode 等总入口与关联。
- `hermes-slash-command-development/` — Hermes slash/gateway command、Feishu thread/card、`/ssh` command 开发流程。
- `hermes-ssh-target-configuration/` — Hermes SSH target registry、bindings、known_hosts 与安全配置。
- `hermes-terminal-env-profile/` — Hermes terminal tool 子进程环境 profile 配置与隔离。
- `hermes-environment-notes/` — Hermes 会话内运行 workspace 工具的环境注意事项。
- [`hermes-external-agent-cli-orchestration/`](hermes-external-agent-cli-orchestration/SKILL.md) — Hermes 调用 Codex、Cursor、Claude Code、OpenCode、Gemini 等外部 CLI 的进程监督、持久会话恢复与独立验收总入口。
- [`cursor-agent-worker-orchestration/`](cursor-agent-worker-orchestration/SKILL.md) — Cursor Agent 的 create-chat / resume、运行登记与监督细节。
- `hermes-lark-cli-binding/` — Lark CLI 与 Hermes Feishu/Lark app 绑定。

### Feishu / Lark collaboration

- `feishu-collaboration-documents/` — Feishu 协作文档和人机协作主文档流程。
- `feishu-document-writing/` — 飞书分析报告的信息设计、截图/图表、来源引用与发布后质量验证。
- `feishu-inline-image-delivery/` — Hermes 正常会话路径里发送/验证 Feishu inline image。
- `lark-cli-permission-authorization/` — lark-cli 权限申请、授权和 completion 流程。

### Research / exploration

- `technical-exploration-workflow/` — 技术、产品、仓库与生态调研的静态优先流程：广泛发现、候选认知卡片、证据台账、矩阵过滤、shortlist 和独立 runtime gate。
- [`bilibili-video-analysis/`](bilibili-video-analysis/SKILL.md) — B 站（Bilibili）视频直接拉取与深度分析流程：优先用 `yt-dlp`/`uvx` 获取视频、元数据与弹幕，结合多模态读取或音帧拆解提取完整口播与画面，并进行一手来源核验与规范归档。

### CLI / tool interface

- `huggingface-hub/` — 公开模型/数据集的 ChatHFD 镜像、aria2 并发、预检与续传；旧入口核对、认证工具边界及发布态验收。

- `cli-tree-contract/` — 设计或 review CLI 时要求真实注册命令树、leaf 目的、side effect 和输出边界。

### Game migration

- `swf-to-native-web/` — 从 SWF 提取原素材、ActionScript 和时间轴，迁移原生 HTML/Canvas/JavaScript，并验证原版画面、规则、逐对象音效、触摸与独立包。

### Workspace

- `workspace-task-kickoff/` — 稍复杂的调研、报告、设计、实现和外部交付在实质工作前创建规范 Project。
- `workspace-maintenance/` — outer workspace 结构维护、Project/Discussion item 生命周期、Archive 路由、`.trash` 安全缓冲、文件移动与协议对齐。
- `workspace-structure-alignment/` — 将旧机器/旧 workspace 对齐到最新 `chatup workspace` 模板、ChatMemory shared skill 布局、Project/Discussion item 协议和项目 Markdown 规范。
- `local-public-service-entry-pattern/` — 共享模板：新增本机服务时只配 local nginx，public 入口由既有自动机制接入，避免逐服务 DNS/证书漂移。
