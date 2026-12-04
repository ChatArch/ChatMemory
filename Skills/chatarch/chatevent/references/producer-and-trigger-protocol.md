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

## 3. Pluggable Wake Targets (`target_kind` & `target_config`)

- **`hermes` (default)**:
  - Automatically inherits `platform`, `chat_id`, `chat_type`, and `thread_id` from the active session (so `/t` threads stay in `/t`, and main chat stays in main chat).
  - Authenticated via `0600` `~/.chatarch/tokens/ChatEvent/hermes-wake.secret` (`HMAC-SHA256` + `±300s` timestamp + nonce replay cache).
- **`codex`**:
  - `target_config`: `{"cwd": "<workspace>", "sandbox": "workspace-write", "model": "...", "thread_id": "<optional-resume-id>"}`
- **`antigravity`**:
  - `target_config`: `{"cwd": "<workspace>", "conversation_id": "<optional-id>", "timeout_seconds": 120}`
- **`webhook`**:
  - `target_config`: `{"url": "https://...", "secret_ref": "<optional-secret-name>"}`
