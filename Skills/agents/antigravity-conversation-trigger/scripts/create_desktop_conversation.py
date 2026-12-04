#!/usr/bin/env python3
"""Plan or execute Antigravity desktop ConversationService calls safely.

HOST-INTERNAL ONLY: requires ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN
injected by the running Antigravity Desktop App. For external callers (Codex,
ChatEvent, cron, or scripts), use `trigger_agy_task.py` (`agy` CLI) instead.

Covers desktop conversation lifecycle:
  - create / get / list / read / update (title, archive, pin, star, tags, group) / delete

Write subcommands (`create`, `update`, `delete`) print a zero-network plan by
default and require `--execute`. Secret env values are never printed or saved.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request


MAX_PROMPT_BYTES = 1 * 1024 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_TRANSCRIPT_BYTES = 8 * 1024 * 1024
SERVICE_PREFIX = "/product.v1.ConversationService/"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_uuid(value, flag_name="--conversation-id"):
    cid = (value or "").strip()
    if not UUID_RE.match(cid):
        raise RuntimeError(f"{flag_name} must be a valid UUID")
    return cid


def env_status():
    return {
        "lsAddressSet": bool(os.environ.get("ANTIGRAVITY_LS_ADDRESS")),
        "csrfTokenSet": bool(os.environ.get("ANTIGRAVITY_CSRF_TOKEN")),
        "conversationIdSet": bool(os.environ.get("ANTIGRAVITY_CONVERSATION_ID")),
        "projectIdSet": bool(os.environ.get("ANTIGRAVITY_PROJECT_ID")),
    }


def require_connection_env():
    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not ls_addr or not csrf:
        raise RuntimeError(
            "Missing ANTIGRAVITY_LS_ADDRESS or ANTIGRAVITY_CSRF_TOKEN; "
            "ConversationService is only available inside an Antigravity Desktop host "
            "environment. For external processes, use `trigger_agy_task.py` (`agy --print` / `agy acp`)."
        )
    if "://" in ls_addr or "/" in ls_addr:
        raise RuntimeError("ANTIGRAVITY_LS_ADDRESS must be host:port without scheme or path")
    return ls_addr, csrf


def call_service(method, payload, timeout):
    ls_addr, csrf = require_connection_env()
    url = f"http://{ls_addr}{SERVICE_PREFIX}{method}"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
        method="POST",
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise RuntimeError(f"{method}: response exceeded {MAX_RESPONSE_BYTES} bytes")
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(4096).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{method}: HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method}: connection error: {exc.reason}") from None


def parse_bool_str(value):
    lowered = value.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    raise argparse.ArgumentTypeError("expected 'true' or 'false'")


def atomic_write_json(path, data):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(dump(data))
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def handle_create(args):
    skill_root = Path(__file__).resolve().parents[1]
    project_id = None
    if not args.no_project:
        project_id = args.project_id or os.environ.get("ANTIGRAVITY_PROJECT_ID") or None
    if args.environment_id and not project_id:
        raise RuntimeError("--environment-id requires a projectId (via --project-id or ANTIGRAVITY_PROJECT_ID)")

    prompt_text = None
    prompt_sha256 = None
    prompt_file_resolved = None
    if args.prompt_file:
        stat = args.prompt_file.stat()
        if stat.st_size > MAX_PROMPT_BYTES:
            raise RuntimeError("--prompt-file exceeds bounded input size")
        prompt_text = args.prompt_file.read_text(encoding="utf-8")
        if not prompt_text.strip():
            raise RuntimeError("--prompt-file is empty")
        prompt_sha256 = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        prompt_file_resolved = str(args.prompt_file.resolve())

    payload = {"model": args.model}
    if project_id:
        payload["projectId"] = project_id
    if args.environment_id:
        payload["environmentId"] = args.environment_id
    if args.title:
        payload["title"] = args.title
    if args.tag:
        payload["tags"] = list(args.tag)
    if prompt_text is not None:
        payload["prompt"] = [{"text": prompt_text}]

    output_dir = args.output_dir.resolve() if args.output_dir else None
    if output_dir and inside(output_dir, skill_root):
        raise RuntimeError("--output-dir must be outside the installed skill directory")

    plan = {
        "action": "create",
        "mode": "execute" if args.execute else "plan",
        "method": "CreateConversation",
        "model": args.model,
        "title": args.title,
        "tags": list(args.tag or []),
        "hasProjectId": bool(project_id),
        "hasEnvironmentId": bool(args.environment_id),
        "hasPrompt": prompt_text is not None,
        "promptFile": prompt_file_resolved,
        "promptSha256": prompt_sha256,
        "waitForIdle": bool(args.wait),
        "timeoutSeconds": args.timeout,
        "outputDir": str(output_dir) if output_dir else None,
        "env": env_status(),
        "automaticRetries": False,
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0

    if not output_dir:
        raise RuntimeError("--output-dir is required when --execute is set")

    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    result_path = output_dir / "result.json"
    summary = {
        **plan,
        "status": "starting",
        "stage": "preflight",
        "creationState": "not-requested",
        "conversationId": None,
    }
    with result_path.open("x", encoding="utf-8") as stream:
        stream.write(dump(summary))
    os.chmod(result_path, 0o600)

    deadline = time.monotonic() + args.timeout
    exit_code = 0
    try:
        require_connection_env()
        summary["stage"] = "CreateConversation"
        summary["creationState"] = "requesting"
        atomic_write_json(result_path, summary)

        remaining = max(1.0, deadline - time.monotonic())
        created = call_service("CreateConversation", payload, timeout=remaining)
        conv = created.get("conversation", created)
        conv_id = conv.get("id")
        if not conv_id:
            raise RuntimeError("CreateConversation response missing conversation.id")

        summary.update({
            "status": "created",
            "creationState": "created",
            "conversationId": conv_id,
            "conversationUrl": f"conversation://{conv_id}",
            "conversation": conv,
        })
        atomic_write_json(result_path, summary)

        summary["stage"] = "readback"
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for conversation readback / completion")
            readback = call_service(
                "GetConversation",
                {"conversationId": conv_id},
                timeout=max(1.0, min(30.0, remaining)),
            )
            summary["readback"] = readback
            run_state = (readback.get("state") or {}).get("runState")
            summary["runState"] = run_state
            atomic_write_json(result_path, summary)
            if not args.wait or run_state != "RUN_STATE_RUNNING":
                break
            sleep_for = min(args.poll_interval, max(0.0, deadline - time.monotonic()))
            if sleep_for <= 0:
                raise TimeoutError("Timed out while waiting for conversation to leave RUN_STATE_RUNNING")
            time.sleep(sleep_for)

        summary.update({"status": "completed", "stage": "done"})
    except (Exception, KeyboardInterrupt) as exc:
        exit_code = 130 if isinstance(exc, KeyboardInterrupt) else 1
        summary.update({"status": "failed", "error": str(exc) or type(exc).__name__})
        if summary["creationState"] == "requesting" and not summary.get("conversationId"):
            summary["creationState"] = "unknown"
    finally:
        summary["resultFile"] = str(result_path)
        atomic_write_json(result_path, summary)

    print(dump(summary), end="")
    return exit_code


def handle_get(args):
    conv_id = args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
    if not conv_id:
        raise RuntimeError("Provide --conversation-id or run inside an Antigravity session with ANTIGRAVITY_CONVERSATION_ID")
    result = call_service("GetConversation", {"conversationId": conv_id}, timeout=args.timeout)
    print(dump(result), end="")
    return 0


def handle_list(args):
    payload = {"pageSize": args.page_size, "includeArchived": bool(args.include_archived)}
    if args.project_id is not None:
        payload["projectId"] = args.project_id
    if args.parent_conversation_id is not None:
        payload["parentConversationId"] = args.parent_conversation_id
    if args.tag:
        payload["tags"] = list(args.tag)
    if args.page_token:
        payload["pageToken"] = args.page_token
    result = call_service("ListConversations", payload, timeout=args.timeout)
    print(dump(result), end="")
    return 0


def handle_read(args):
    cid = validate_uuid(args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID"))
    filename = "transcript_full.jsonl" if args.full else "transcript.jsonl"
    base = Path.home() / ".gemini" / "antigravity" / "brain"
    path = (base / cid / ".system_generated" / "logs" / filename).resolve()
    if not inside(path, base.resolve()):
        raise RuntimeError("Transcript path escaped expected storage root")
    if not path.is_file():
        raise RuntimeError(f"Desktop transcript not found for conversation {cid}")
    if path.stat().st_size > MAX_TRANSCRIPT_BYTES:
        raise RuntimeError("Transcript exceeds bounded read limit")
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        source = item.get("source")
        step_type = item.get("type")
        if args.messages_only:
            if step_type not in ("USER_INPUT", "PLANNER_RESPONSE"):
                continue
            if step_type == "PLANNER_RESPONSE" and not item.get("content"):
                continue
        elif not args.include_system and source == "SYSTEM":
            continue
        content = item.get("content")
        if isinstance(content, str):
            if step_type == "USER_INPUT":
                m = USER_REQ_RE.search(content)
                content = m.group(1).strip() if m else content.strip()
            else:
                content = content.strip()
        entries.append({
            "stepIndex": item.get("step_index"),
            "source": source,
            "type": step_type,
            "status": item.get("status"),
            "createdAt": item.get("created_at"),
            "content": content,
        })
    total = len(entries)
    if args.tail and args.tail > 0:
        entries = entries[-args.tail:]
    print(dump({
        "conversationId": cid,
        "full": bool(args.full),
        "totalMatchedSteps": total,
        "returnedSteps": len(entries),
        "steps": entries,
    }), end="")
    return 0


def handle_update(args):
    annotations = {}
    if args.title is not None:
        annotations["title"] = args.title
    if args.archived is not None:
        annotations["archived"] = args.archived
    if args.pinned is not None:
        annotations["pinned"] = args.pinned
    if args.starred is not None:
        annotations["starred"] = args.starred
    if args.tag:
        annotations["tags"] = list(args.tag)
    if args.group_id is not None:
        annotations["conversationGroupId"] = args.group_id
    if not annotations:
        raise RuntimeError("Specify at least one annotation field to update")

    payload = {"conversationId": args.conversation_id, "annotations": annotations}
    plan = {
        "action": "update",
        "mode": "execute" if args.execute else "plan",
        "method": "UpdateConversation",
        "payload": payload,
        "env": env_status(),
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0
    result = call_service("UpdateConversation", payload, timeout=args.timeout)
    print(dump(result), end="")
    return 0


def handle_delete(args):
    payload = {"conversationId": args.conversation_id}
    plan = {
        "action": "delete",
        "mode": "execute" if args.execute else "plan",
        "method": "DeleteConversation",
        "warning": "Permanent irreversible deletion. Prefer `update --archived true` to hide while keeping history.",
        "payload": payload,
        "env": env_status(),
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0
    result = call_service("DeleteConversation", payload, timeout=args.timeout)
    print(dump(result), end="")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_create = subparsers.add_parser("create", help="Plan or create a desktop conversation")
    p_create.add_argument("--title", help="User-visible conversation title")
    p_create.add_argument("--model", default="flash", help="Model tier alias (flash_lite, flash, pro) or model ID")
    p_create.add_argument("--prompt-file", type=Path, help="Optional UTF-8 initial prompt file")
    p_create.add_argument("--tag", action="append", help="Repeatable client tag recorded in metadata.tags")
    p_create.add_argument("--project-id", help="Project ID (defaults to ANTIGRAVITY_PROJECT_ID unless --no-project)")
    p_create.add_argument("--no-project", action="store_true", help="Do not attach projectId even if ANTIGRAVITY_PROJECT_ID is set")
    p_create.add_argument("--environment-id", help="Execution environment within projectId")
    p_create.add_argument("--output-dir", type=Path, help="Fresh output directory outside the skill (required with --execute)")
    p_create.add_argument("--wait", action="store_true", help="Poll GetConversation until state leaves RUN_STATE_RUNNING")
    p_create.add_argument("--poll-interval", type=float, default=1.0, help="Seconds between GetConversation polls (default: 1.0)")
    p_create.add_argument("--timeout", type=float, default=120.0, help="Overall timeout in seconds (default: 120)")
    p_create.add_argument("--execute", action="store_true", help="Send CreateConversation; otherwise only print a plan")
    p_create.set_defaults(func=handle_create)

    p_get = subparsers.add_parser("get", help="Read metadata and runState of one conversation")
    p_get.add_argument("--conversation-id", help="Conversation ID (defaults to ANTIGRAVITY_CONVERSATION_ID)")
    p_get.add_argument("--timeout", type=float, default=30.0)
    p_get.set_defaults(func=handle_get)

    p_list = subparsers.add_parser("list", help="List local desktop conversations")
    p_list.add_argument("--project-id", help="Filter by projectId")
    p_list.add_argument("--parent-conversation-id", help="Filter by parentConversationId (use '' for top-level only)")
    p_list.add_argument("--tag", action="append", help="Repeatable required tag filter")
    p_list.add_argument("--include-archived", action="store_true")
    p_list.add_argument("--page-size", type=int, default=20)
    p_list.add_argument("--page-token")
    p_list.add_argument("--timeout", type=float, default=30.0)
    p_list.set_defaults(func=handle_list)

    p_read = subparsers.add_parser("read", help="Read desktop conversation transcript (`transcript.jsonl`)")
    p_read.add_argument("--conversation-id", help="Conversation UUID (defaults to ANTIGRAVITY_CONVERSATION_ID)")
    p_read.add_argument("--messages-only", action="store_true", help="Only return user inputs and assistant responses")
    p_read.add_argument("--include-system", action="store_true", help="Include SYSTEM messages")
    p_read.add_argument("--full", action="store_true", help="Read transcript_full.jsonl")
    p_read.add_argument("--tail", type=int, default=50, help="Return last N matching steps (0 for all, default: 50)")
    p_read.set_defaults(func=handle_read)

    p_update = subparsers.add_parser("update", help="Plan or update user annotations (title, archive, pin, star, tags, group)")
    p_update.add_argument("--conversation-id", required=True)
    p_update.add_argument("--title")
    p_update.add_argument("--archived", type=parse_bool_str)
    p_update.add_argument("--pinned", type=parse_bool_str)
    p_update.add_argument("--starred", type=parse_bool_str)
    p_update.add_argument("--tag", action="append")
    p_update.add_argument("--group-id")
    p_update.add_argument("--timeout", type=float, default=30.0)
    p_update.add_argument("--execute", action="store_true", help="Send UpdateConversation; otherwise only print a plan")
    p_update.set_defaults(func=handle_update)

    p_delete = subparsers.add_parser("delete", help="Plan or permanently delete a desktop conversation")
    p_delete.add_argument("--conversation-id", required=True)
    p_delete.add_argument("--timeout", type=float, default=30.0)
    p_delete.add_argument("--execute", action="store_true", help="Send DeleteConversation; otherwise only print a plan")
    p_delete.set_defaults(func=handle_delete)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if hasattr(args, "timeout") and not 0 < args.timeout <= 3600:
        parser.error("--timeout must be greater than zero and at most 3600")
    if hasattr(args, "poll_interval") and not 0.1 <= args.poll_interval <= 60:
        parser.error("--poll-interval must be between 0.1 and 60")
    if hasattr(args, "page_size") and not 1 <= args.page_size <= 100:
        parser.error("--page-size must be between 1 and 100")
    if hasattr(args, "tail") and args.tail < 0:
        parser.error("--tail must be >= 0")
    try:
        return args.func(args)
    except Exception as exc:
        print(dump({"status": "error", "error": str(exc)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
