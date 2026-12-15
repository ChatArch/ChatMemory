# 需要保留原生会话时

## 来源端

仅为选定的会话运行。先核对 `chatcodex --tree` 和 `chatcodex export --help`。已知 0.1.3 默认使用 legacy，迁移时显式指定 cct。若 cct 未在 PATH 中，用已验证的二进制绝对路径设置 `CHATCODEX_CCT_BIN`。找不到时先说明限制，不静默改格式。

用 `SRC` 指向源 Codex 数据目录，`ID` 为完整会话 UUID，`BUNDLE` 为私有目录下未占用的 `.codexbundle` 文件名。尚不知道 ID 且用户要求盘点时才执行 `chatcodex local --codex-home "$SRC" -I`。输出可能含私人标题和路径，只展示用户需要的字段。

```sh
umask 077
chatcodex export "$ID" --codex-home "$SRC" --engine cct -o "$BUNDLE" -I
chatcodex inspect "$BUNDLE" -I
```

检查原始历史是否有跳过、父链是否完整、是否另需项目文件和附件。拒绝导出时不要自动放开秘密检测。不得复制登录凭据或整套用户目录。归档和索引都应留在用户选定的私有位置。

## 可选的私有快照库

只在用户明确选择了会话和可信目的地时上传。使用已有 ChatEnv profile。以快照 ID 核对传输结果，同一会话可保留多版。检索时不要回显不相关的历史。

```sh
chatcodex upload "$BUNDLE" --profile "$PROFILE" -I
chatcodex list --profile "$PROFILE" --query "$QUERY" -I
chatcodex download "$SNAPSHOT" --profile "$PROFILE" -o "$NEW_BUNDLE" -I
chatcodex inspect "$NEW_BUNDLE" -I
```

## 目标端

把 `BUNDLE` 指向已核验的本地包，`DEST` 指向明确的目标 Codex 数据目录。先在隔离目录预检，再针对实际目标预览一次。

```sh
chatcodex import "$BUNDLE" --engine cct --codex-home "$DEST" -I
```

- `dry_run=true` 表示计划。相同包跳过，出现冲突、覆盖、跳过或目录不匹配时先查明原因。独立会话可按需加 `--map "$OLD=$NEW"`。含继承历史的 fork 必须原样保留依赖及字节位置，不改 UUID、父历史或路径。
- 用户明确要求恢复到具体目标后，关闭目标客户端并保留可回退备份，按审核过的参数追加 `--apply`。多包逐个预览再处理，目标状态可能已变化。
- 核对目标账号、项目绑定、实际工作目录、重新打开后的历史首尾与条数。发现线程或登记成功不能证明历史完整。只在用户要求实际续聊时发送消息，验证过程不创建多余会话。
