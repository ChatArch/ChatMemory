# ChatEvent Producer, Filter, and Multi-Runtime Trigger Reference

## 1. Standard Producer Contract (`CHATEVENT_PRODUCER_PROTOCOL=1`)

Every custom `poll` or `stream` script registered into `ChatEvent` (`~/.chatarch/chatevent/producers/<id>.py`) runs in a scrubbed environment with these injected variables:

- `CHATEVENT_PRODUCER_PROTOCOL="1"`
- `CHATEVENT_PRODUCER_ID="<id>"`
- `CHATEVENT_PRODUCER_SOURCE="producer:<id>"`
- `CHATEVENT_PRODUCER_STATE_DIR` (`0700` private state directory)
- `CHATEVENT_PRODUCER_STATE_FILE` (`.../state.json`)

### Reference Python `poll` Producer Template

```python
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.request

STATE_DIR = Path(os.environ["CHATEVENT_PRODUCER_STATE_DIR"])
STATE_FILE = Path(os.environ["CHATEVENT_PRODUCER_STATE_FILE"])


def save_state(data: dict) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=STATE_DIR, delete=False) as f:
        tmp = Path(f.name)
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_FILE)


def fetch_current_marker() -> dict:
    # Replace with GitHub API / HTTP / local file check (timeout <= 15s, no hardcoded secrets)
    req = urllib.request.Request(
        "https://api.github.com/repos/OmniCAS/integer-factorization-lab/commits/main",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "chatevent-producer"},
    )
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    sha = body["sha"]
    msg = (body.get("commit", {}).get("message") or "").splitlines()[0]
    return {"sha": sha, "title": msg, "url": body.get("html_url")}


def main() -> None:
    current = fetch_current_marker()
    previous = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.is_file() else None
    save_state(current)

    # Silent baseline on first run or when unchanged -> 0 events, 0 LLM tokens
    if previous is None or previous.get("sha") == current["sha"]:
        print("[SILENT]")
        return

    print(
        json.dumps(
            {
                "kind": "github.branch.updated",
                "id": current["sha"],
                "summary": f"main 更新至 {current['sha'][:8]}：{current['title']}",
                "url": current.get("url"),
                "payload": {"previous_sha": previous.get("sha"), "current": current},
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
```

## 2. Composable Event Filter Syntax (`filter`)

When subscribing to existing `ChatEvent` events (without a custom Producer script), pass `source`, `kind`, `view_id`, or composable `filter` JSON:

```json
{
  "all": [
    {"field": "source", "op": "eq", "value": "github"},
    {"field": "kind", "op": "in", "value": ["pull_request.closed", "push.created"]},
    {"not": {"field": "actor.role", "op": "eq", "value": "bot"}}
  ]
}
```

Supported operators: `eq`, `neq`, `in`, `contains`, `prefix`, `exists`.

## 3. Pluggable Cross-Framework Wake Targets (`target_kind` & `target_config`)

- **`hermes` (default inside Hermes)**:
  - Automatically inherits `platform`, `chat_id`, `chat_type`, and `thread_id` from the active session (so `/t` threads stay in `/t`, and main chat stays in main chat).
  - Authenticated via `0600` `~/.chatarch/tokens/ChatEvent/hermes-wake.secret` (`HMAC-SHA256` + `±300s` timestamp + nonce replay cache).
  - Explicit CLI config: `{"platform": "feishu", "chat_id": "oc_...", "thread_id": "omt_..."}`
- **`codex`**:
  - `mode: "app_server"` (recommended for persistent ChatGPT / Codex Desktop threads): `{"mode": "app_server", "cwd": "<workspace>", "title": "<title>", "model": "<model-id>", "effort": "low|medium|high|...", "sandbox": "read-only|workspace-write", "approval_policy": "never", "thread_id": "<optional-resume-id>"}` → returns `thread_id`, `url: codex://threads/<id>`, `reply`.
  - `mode: "exec"` (default): `{"cwd": "<workspace>", "sandbox": "workspace-write", "model": "...", "thread_id": "<optional-resume-id>"}`
- **`antigravity`**:
  - `mode: "desktop_sidecar"` (Antigravity Desktop sidebar via official Sidecar `agentapi`, HMAC-SHA256 authenticated with `~/.chatarch/tokens/ChatEvent/antigravity-wake.secret`): `{"mode": "desktop_sidecar", "wake_url": "http://127.0.0.1:18792/v1/chatevent/wake", "secret_ref": "antigravity-wake", "conversation_id": "<optional-send-id>", "model": "<optional>"}`
  - `mode: "cli"` (default, zero Sidecar dependency): `{"mode": "cli", "cwd": "<workspace>", "model": "<model-id>", "effort": "<optional>", "sandbox": true, "conversation_id": "<optional-resume-id>", "timeout_seconds": 120}`
- **`claude`** (Claude Code headless turn):
  - `target_config`: `{"cwd": "<workspace>", "permission_mode": "acceptEdits", "resume_id": "<optional-session-id>", "session_id": "<optional-new-uuid>", "model": "..."}`
- **`gemini`** (Gemini CLI headless turn):
  - `target_config`: `{"cwd": "<workspace>", "approval_mode": "plan", "resume_id": "<optional-session-id>", "model": "..."}`
- **`webhook`** (LangGraph, OpenAI-compatible agent service, or custom bot):
  - `target_config`: `{"url": "https://...", "secret_ref": "<optional-secret-name>"}`
- **`command`** (sanitized local bridge receiving JSON on `stdin`):
  - `target_config`: `{"argv": ["/path/to/handler", "--flag"], "cwd": "<optional-dir>"}`

## 4. Universal CLI Registration & Lifecycle (`chatevent trigger`)

Any agent runtime (outside or inside Hermes) can manage triggers directly via `chatevent`:

```bash
# Register a script-backed watch (starts in pending_approval)
chatevent trigger register my-watch \
  --name "Monitor upstream release" \
  --producer-mode poll \
  --script-file ./producer.py \
  --script-summary "Check latest tag every 10 minutes" \
  --interval 600 \
  --target-kind claude \
  --target-json '{"cwd":"/path/to/workspace","permission_mode":"plan"}' \
  --instructions "Analyze release breaking changes and write a note."

# Dry-run once without mutating cursors or firing targets, then approve SHA256
chatevent trigger test my-watch
chatevent trigger approve my-watch

# Inspect status and durable delivery receipts
chatevent trigger list
chatevent trigger deliveries my-watch
```
