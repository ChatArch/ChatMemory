---
name: chatcodex-conversations
description: 配置 T3 Code 的 Codex 会话隔离和多账号，排查 ChatGPT 桌面端占用写入权、接回无法续聊的旧对话。跨设备接续 ChatGPT、Codex 或 T3 Code 会话，排查 T3 Connect 配对和换号，导入项目历史，或用 ChatCodex 导出、去重和恢复会话。不用于发起新任务。
---

# 跨设备同步与备份对话

先确认对话来自哪个应用。只问能否同步时解释能力即可，不扫描私人历史。日常换设备接着聊，优先使用官方功能，无需先导出。

## 配置 T3 Code 或接回被占用的对话

按本技能配置时，让 T3 Code 与 ChatGPT 桌面端的 Codex 分开保存本地会话。给所有 T3 Codex 入口显式指定同一个 **T3 专用** `homePath`，包括默认、备用和新增账号。`shadowHomePath` 只分开登录，仍会共用会话和写入锁。保留 T3 Connect 手机接续。

安装、加账号、升级后复查、遇到「在另一个客户端打开」或对话只在一边新增时，读 [T3 会话隔离与原窗口接续](references/t3-isolation.md)。先核对最后完成的回复，避免重复执行。不要用换账号、新开对话、隐藏列表或清空上下文替代隔离。

## 换设备接着聊

- **普通 ChatGPT 聊天**。用同一账号进入同一工作区，[历史会自动同步](https://help.openai.com/en/articles/8980299-how-can-i-view-my-conversation-history-in-the-ios-app)。[桌面 Codex 另有自己的历史](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex)。
- **手机或另一台电脑接续 T3 Code**。原主机保持唤醒和 T3 运行，在「设置 → 共享与访问」开启 T3 Connect。客户端用同一 T3 账号登录，在「设置 → 环境」选择原主机。各主机保留各自的历史。配置、配对、换号后仍看不到主机，或要验证远程会话的 Computer Use 时，读 [T3 Connect 配对与排查](references/t3-connect.md)。先分清桌面登录和主机绑定。
- **把已有 Codex 对话带进 T3 Code**。在「设置」选对来源环境，打开「项目 → 导入项目及其会话」，确认范围后再导入。只导入最近 30 天活跃的会话，每条最多 200 条可见消息，省略工具活动和附件。已导过的会话会跳过，后续两端的更新不会因此保持一致。[官方导入规则](https://t3.codes/docs/welcome-page#projects-and-conversation-import)
- **继续使用原生 Codex**。用 [Remote](https://learn.chatgpt.com/docs/remote-connections) 连接原主机，直接接着聊。
- **把一条会话连同代码移到另一台主机**。先核对目标和未提交的改动。Codex 用 [Handoff](https://learn.chatgpt.com/docs/remote-connections#hand-off-a-chat-between-hosts)，两端需保存同一 Git 项目和子目录，交接会中断当前回复。T3 Code 用会话菜单「在另一台机器上继续」，要求会话空闲，迁移后源副本只读。

## 导出或合并历史

- **只要一份可读记录**。在已打开的 Codex CLI 会话中等当前轮结束，输入 `/export`，或用 `/export session.md` 保存到新的私有文件。要打开旧会话，用 `codex resume <thread-id>`，无需发送新消息。斜杠命令在 CLI 会话内输入。Markdown 供阅读或作为新对话上下文，不能恢复原生线程。[官方说明](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- **ChatGPT 账号存档**。用「设置 → 数据控制 → 导出数据」。[账号导出](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data)的 ZIP 可在本地查阅，不能直接导入成 T3 原生线程。只取选定的对话作为上下文，勿把整包当成本机 Codex 备份或直接发给模型。
- **批量管理或恢复**。用下方脚本合并目录清单。需要可恢复包、私有快照库或写入目标时再读[迁移说明](references/transfer.md)。

## 多设备清单

把每个来源的导出文件放在各自的私有目录。只选用户指定的文件或目录，避免项目根目录、真实会话库和云盘同步目录。以此 Skill 所在目录为工作目录。

```sh
python3 scripts/catalog.py --source A "$DIR_A" --source B "$DIR_B"
```

默认只报数量。要保存合并索引，追加 `--output "$NEW_INDEX_JSON"`，用新文件名。脚本只看每个目录第一层的 `.md` 和 `.codexbundle`。原文件保留在各设备备份中。索引包含文件名、设备标签、摘要和可用的线程 ID，按私有数据保管。

- Markdown 按文件字节去重，不从标题猜会话 ID。CCT 包由 `chatcodex inspect` 离线校验，按主线程和整组历史摘要分组。同一内容的各来源都保留。
- `unique_contents` 包含 Markdown，不能当成线程数。对 `review_threads` 中的每个 ID，查看索引 `groups[ID]`，按版本列出来源 `device` 和文件 `file`。
- 清单只合并索引。不同线程可逐包预览和恢复。同一线程先保留各版，不按时间覆盖、不拼接消息、不合并运行中的 SQLite。分别核对原生可见、历史读全和实际续聊，只报告验证过的阶段。
