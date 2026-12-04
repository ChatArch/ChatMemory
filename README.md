# ChatMemory

ChatMemory is a private ChatArch knowledge-memory repository.

It must remain private by default because it may contain personal workspace conventions, collaboration context, and important knowledge-memory assets.

It is intentionally a **pure Git repository**, not a Python package and not a PyPI distribution. The repository exists to keep important workspace knowledge, reusable skills, and collaboration conventions synchronized across multiple machines.

## Purpose

Use this repository to maintain durable knowledge-memory assets, including:

- stable shared skills that are safe to synchronize across machines;
- ChatArch-specific operational skills;
- collaboration-document conventions that should be available in every enabled workspace;
- workspace maintenance rules and important conventions that should move with the private ChatArch workspace setup.

## Non-goals

- Do not publish this repository to PyPI.
- Do not add Python package scaffolding unless the project direction changes explicitly.
- Do not use `setup.py`, `pyproject.toml`, `src/`, `tests/`, wheel, or sdist artifacts as part of the default repository shape.
- Do not track Playground-local PRD Task skills here; those belong under the local workspace path `Skills/prd-task`.

## Skill groups

ChatMemory may contain multiple skill groups, but `ChatTool setup workspace` should only link an explicit shared allowlist.

Default shared groups:

```text
Skills/agents
Skills/common
Skills/chatarch
```

Group semantics:

- `chatarch/`: stable ChatArch-specific repository, release, governance, and package workflows.
- `common/`: stable skills intended to be available on every enabled workspace/machine, but not specific to ChatArch.
- `agents/`: shared agent-created or agent-learned skills that emerge while agents work through PRD, project, archive, and review processes. This group is intentionally lightweight until usage patterns stabilize.
- `local/`: optional machine-local skill templates. This group is tracked only so a new machine can copy and adapt a local workflow quickly; it is **not** default-linked and should not be treated as portable shared policy.

Local workspace-only active skills belong under `<WORKSPACE_ROOT>/skills/local`. They are machine-specific or private to the current workspace and are not linked from ChatMemory by default. If a local workflow is useful as a future-machine template, it may be tracked under `Skills/local/` with clear copy-and-adapt boundaries.

Do not place machine-specific, account-specific, or sensitive local-only skills in default-linked groups. Keep those in `Skills/local/`, a non-default group, or the source project until a sharing policy is clear.

### Public-safety rule for shared skills

Treat every shared skill under `Skills/chatarch/`, `Skills/common/`, and `Skills/agents/` as if it may become visible outside the current machine. These files must not contain real Feishu/Lark document URLs, wiki URLs, tenant-specific links, user open IDs, chat IDs, message IDs, app IDs, access tokens, account names, machine paths that reveal private infrastructure, or other private identifiers. Use placeholders such as `<LOCAL_FEISHU_MAIN_DOC_URL>` in shared skills and put the real value in `<WORKSPACE_ROOT>/skills/local/` or machine memory.

## Workspace plugin model

ChatMemory is intended to be an optional install candidate in the workspace setup flow, similar to existing optional workspace modules such as ChatTool / ChatBlog.

Candidate behavior:

1. Default selection: **no / unchecked**.
2. If selected and missing locally, clone the private repository into:

   ```text
   <WORKSPACE_ROOT>/core/ChatMemory
   ```

3. If already present, update it with a safe fetch + fast-forward when clean; skip update if local changes exist.
4. Link only the default shared groups into the workspace:

   ```text
   <WORKSPACE_ROOT>/skills/agents   -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/agents
   <WORKSPACE_ROOT>/skills/common   -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/common
   <WORKSPACE_ROOT>/skills/chatarch -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/chatarch
   ```

   Also create `<WORKSPACE_ROOT>/skills/local/` as a local non-shared directory when missing. Do not link it.

5. Do not copy `SKILL.zh.md` variants into the candidate set. Each candidate skill should expose one standard `SKILL.md`.
6. Do not link all of `ChatMemory/Skills` by default.

## Current layout

```text
ChatMemory/
├── README.md
├── LICENSE
└── Skills/
│   ├── agents/
│   │   ├── README.md
│   │   ├── codex-app-server-task-trigger/
│   │   └── indonesia-product-classification-workbook/
│   ├── chatarch/
│   │   ├── chatarch-org-pr-status/
│   │   ├── chatenv-provider-workflow/
│   │   ├── chatgh-pr-and-ci-workflow/
│   │   ├── chatgh-repo-token-setup/
│   │   ├── chatnet-ecnu-default-visitor/
│   │   ├── chattool-capability-extraction/
│   │   ├── module-archive-hardening/
│   │   ├── public-repo-and-default-branch-protection/
│   │   └── python-package-release-with-chattool-pypi/
│   ├── common/
│   │   ├── feishu-collaboration-documents/
│   │   ├── hermes-environment-notes/
│   │   ├── hermes-lark-cli-binding/
│   │   ├── hermes-slash-command-development/
│   │   └── workspace-maintenance/
│   └── local/
│       ├── README.md
│       └── chatmemory-local-branch-loop/
│           └── SKILL.md
```

## Current shared skills

### `common/feishu-collaboration-documents`

Shared Feishu collaboration-document workflow. Concrete workspace links and group conventions belong in local skills, not this shared skill.

### `common/hermes-environment-notes`

Hermes tool-session environment notes for interpreter, virtualenv, CLI config namespace, and package upload pitfalls.

### `common/hermes-lark-cli-binding`

Install Lark CLI, bind it to the same Feishu/Lark app used by Hermes Agent on a machine, and query group bot IDs without blind mention tests.

### `common/hermes-slash-command-development`

Hermes slash-command development and update handoff conventions that should be available in enabled workspaces.

### `common/workspace-maintenance`

Workspace maintenance, development-process, update, and handoff conventions shared across enabled workspaces.

### `agents/`

Shared agent-created or agent-learned skills formed during PRD/project/archive/review work. This group is intentionally light on policy for now.

### `agents/indonesia-product-classification-workbook`

Image-backed, auditable Excel classification for Indonesia-bound cargo. Captures the validated business-rule priority, nine-label schema, structured image review, WPS `DISPIMG` preservation, and final artifact verification workflow.

### `agents/codex-app-server-task-trigger`

[External Codex task creation](Skills/agents/codex-app-server-task-trigger/SKILL.md) through App Server JSON-RPC, with configurable model, reasoning, workspace and permissions, durable thread IDs, independent history verification, and desktop deep links. Includes a bounded standard-library helper and separates task execution from desktop project membership and full desktop tool availability.

### `agents/antigravity-conversation-trigger`

[External Antigravity conversation trigger and lifecycle management](Skills/agents/antigravity-conversation-trigger/SKILL.md) across two external paths—an official Antigravity Desktop Sidecar (`sidecar_wake_server.py` + `wake_desktop_sidecar.py` using `agentapi` and ChatEvent-compatible HMAC-SHA256 loopback auth so Hermes, Codex, and `ChatEvent` can create and continue Desktop sidebar conversations) and `scripts/trigger_agy_task.py` (`agy` CLI `create`, `resume`, `list`, `read`, `compact`, `clean`)—plus host-only desktop `ConversationService` (`archive`, annotations, `delete`).

### `chatarch/chatarch-org-pr-status`

Quick ChatGH-based organization status workflow for finding which ChatArch repositories currently have open pull requests. Includes a reusable script that scans `chatgh repo list` and expands repositories with `open_prs > 0` using `chatgh pr list`.

### `chatarch/chatgh-pr-and-ci-workflow`

ChatGH-based PR readiness, CI triage, repository inventory, protection readback, and token-capability workflows for ChatArch repositories. Includes reusable scripts for PR readiness and repository inventory/protection snapshots.

### `chatarch/chatnet-ecnu-default-visitor`

Use for ECNU campus login and default/visitor profiles. Verify direct egress and credentials safely.

### `chatarch/chattool-capability-extraction`

Split a useful ChatTool interface into a standalone ChatArch package with explicit ownership, safety, parent-reconnection, and release boundaries.

### `chatarch/public-repo-and-default-branch-protection`

ChatArch repository visibility and default-branch protection workflow.

### `chatarch/python-package-release-with-chattool-pypi`

ChatArch Python package creation, release, and PyPI verification workflow.

## Current local templates

### `local/chatmemory-local-branch-loop`

Machine-local ChatMemory PR/merge/reset loop template. It is tracked so a new machine can copy and adapt the local branch/path policy, but it is not a default linked shared skill.

### `local/feishu-collaboration-local-conventions`

Template for machine- or tenant-specific Feishu collaboration document URLs, chat conventions, and app-scoped bot ID mappings. Copy and fill locally; do not treat it as portable shared policy.

## Local workspace link convention

A workspace that enables ChatMemory should link shared groups from this repository instead of copying individual skill directories:

```text
<WORKSPACE_ROOT>/skills/common   -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/common
<WORKSPACE_ROOT>/skills/chatarch -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/chatarch
<WORKSPACE_ROOT>/skills/agents   -> <WORKSPACE_ROOT>/core/ChatMemory/Skills/agents
```

The workspace may also have a local non-shared directory:

```text
<WORKSPACE_ROOT>/skills/local
```

Existing standalone local links may be migrated to the grouped layout when convenient.
