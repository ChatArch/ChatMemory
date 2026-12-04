#!/usr/bin/env python3
"""Plan or execute external, reusable Antigravity tasks via `agy` CLI.

Runs cleanly from ANY external caller (Codex, ChatEvent, cron, or shell) without
requiring Antigravity Desktop host variables. Strips ANTIGRAVITY_* host env vars
so in-app tests faithfully reproduce external execution.

Write subcommands (`create`, `resume`) print a zero-subprocess plan by default
and require `--execute` to invoke `agy`.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


MAX_PROMPT_BYTES = 1 * 1024 * 1024
MAX_OUTPUT_CHARS = 4 * 1024 * 1024
STRIPPED_ENV = (
    "ANTIGRAVITY_LS_ADDRESS",
    "ANTIGRAVITY_CSRF_TOKEN",
    "ANTIGRAVITY_CONVERSATION_ID",
    "ANTIGRAVITY_PROJECT_ID",
    "CODEX_APP_TOOLS_PIPE_PATH",
    "CODEX_THREAD_ID",
    "CODEX_TURN_ID",
    "CODEX_SESSION_ID",
    "CODEX_PARENT_THREAD_ID",
    "CODEX_CALL_ID",
    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def external_env():
    env = os.environ.copy()
    for key in STRIPPED_ENV:
        env.pop(key, None)
    return env


def resolve_agy_bin(requested):
    if requested != "agy":
        return requested
    found = shutil.which("agy")
    if found:
        return found
    fallback = Path.home() / ".local/bin/agy"
    if fallback.is_file():
        return str(fallback)
    return "agy"


def atomic_write_json(path, data):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(dump(data))
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def load_prompt(prompt_file):
    stat = prompt_file.stat()
    if stat.st_size > MAX_PROMPT_BYTES:
        raise RuntimeError("--prompt-file exceeds bounded input size")
    text = prompt_file.read_text(encoding="utf-8")
    if not text.strip():
        raise RuntimeError("--prompt-file is empty")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_conversations_list(output):
    items = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 6)
        if parts and UUID_RE.match(parts[0]):
            items.append({
                "id": parts[0],
                "raw": line,
            })
    return items


def readback_conversation(agy_bin, conversation_id, timeout):
    proc = subprocess.run(
        [agy_bin, "conversations", "list"],
        env=external_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=min(30.0, max(5.0, timeout)),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"agy conversations list failed (code={proc.returncode}): {proc.stderr.strip()[:400]}")
    items = parse_conversations_list(proc.stdout)
    match = next((item for item in items if item["id"] == conversation_id), None)
    return {
        "verified": match is not None,
        "conversationId": conversation_id,
        "matchedEntry": match["raw"] if match else None,
        "totalSavedCliConversations": len(items),
    }


def extract_json_payload(stdout_text):
    text = stdout_text.strip()
    if not text:
        raise RuntimeError("agy produced empty stdout")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Fallback: scan trailing JSON object line if extra diagnostics preceded it.
    for line in reversed(text.splitlines()):
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    raise RuntimeError(f"Unable to parse JSON from agy stdout: {text[-400:]}")


def build_agy_argv(args, agy_bin, prompt_text, conversation_id=None):
    argv = [agy_bin]
    if conversation_id:
        argv.extend(["--conversation", conversation_id])
    if args.model:
        argv.extend(["--model", args.model])
    if args.effort:
        argv.extend(["--effort", args.effort])
    if args.mode:
        argv.extend(["--mode", args.mode])
    if args.project:
        argv.extend(["--project", args.project])
    if args.sandbox:
        argv.append("--sandbox")
    if args.dangerously_skip_permissions:
        argv.append("--dangerously-skip-permissions")
    if args.disable_slash_commands:
        argv.append("--disable-slash-commands")
    argv.extend([
        "--print",
        prompt_text,
        "--output-format",
        "json",
        "--print-timeout",
        f"{int(args.timeout)}s",
    ])
    return argv


def run_turn(args, *, action, conversation_id=None):
    skill_root = Path(__file__).resolve().parents[1]
    cwd = args.cwd.resolve()
    if not cwd.is_dir():
        raise RuntimeError("--cwd must be an existing directory")
    output_dir = args.output_dir.resolve() if args.output_dir else None
    if output_dir and inside(output_dir, skill_root):
        raise RuntimeError("--output-dir must be outside the installed skill directory")

    prompt_text, prompt_sha256 = load_prompt(args.prompt_file)
    agy_bin = resolve_agy_bin(args.agy)

    plan = {
        "action": action,
        "mode": "execute" if args.execute else "plan",
        "transport": "agy-cli-print-json",
        "externalReproducible": True,
        "desktopHostEnvStripped": True,
        "agy": agy_bin,
        "cwd": str(cwd),
        "conversationId": conversation_id,
        "model": args.model,
        "effort": args.effort,
        "agentMode": args.mode,
        "project": args.project,
        "sandbox": bool(args.sandbox),
        "dangerouslySkipPermissions": bool(args.dangerously_skip_permissions),
        "disableSlashCommands": bool(args.disable_slash_commands),
        "promptFile": str(args.prompt_file.resolve()),
        "promptSha256": prompt_sha256,
        "timeoutSeconds": int(args.timeout),
        "outputDir": str(output_dir) if output_dir else None,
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
        "creationState": "not-requested" if action == "create" else "resuming",
    }
    with result_path.open("x", encoding="utf-8") as stream:
        stream.write(dump(summary))
    os.chmod(result_path, 0o600)

    exit_code = 0
    started_at = time.monotonic()
    try:
        argv = build_agy_argv(args, agy_bin, prompt_text, conversation_id=conversation_id)
        summary["stage"] = "agy-print"
        if action == "create":
            summary["creationState"] = "requesting"
        atomic_write_json(result_path, summary)

        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=external_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=float(args.timeout) + 20.0,
        )
        stdout_kept = (proc.stdout or "")[:MAX_OUTPUT_CHARS]
        stderr_kept = (proc.stderr or "")[:65536]
        (output_dir / "agy.stdout.log").write_text(stdout_kept, encoding="utf-8")
        (output_dir / "agy.stderr.log").write_text(stderr_kept, encoding="utf-8")
        os.chmod(output_dir / "agy.stdout.log", 0o600)
        os.chmod(output_dir / "agy.stderr.log", 0o600)

        summary["returncode"] = proc.returncode
        summary["elapsedSeconds"] = round(time.monotonic() - started_at, 3)

        if proc.returncode != 0:
            raise RuntimeError(
                f"agy exited with code {proc.returncode}: {(stderr_kept or stdout_kept).strip()[-400:]}"
            )

        parsed = extract_json_payload(stdout_kept)
        resolved_id = parsed.get("conversation_id") or parsed.get("conversationId") or conversation_id
        if not resolved_id:
            raise RuntimeError("agy JSON output missing conversation_id")
        if conversation_id and resolved_id != conversation_id:
            raise RuntimeError(f"Resumed conversation_id mismatch: expected {conversation_id}, got {resolved_id}")

        reply = parsed.get("response") or parsed.get("result") or parsed.get("output") or ""
        if not isinstance(reply, str):
            reply = json.dumps(reply, ensure_ascii=False)
        reply = reply.strip()

        summary.update({
            "conversationId": resolved_id,
            "creationState": "created" if action == "create" else "resumed",
            "cliStatus": parsed.get("status"),
            "reply": reply,
            "rawJson": parsed,
        })
        raw_status = parsed.get("status")
        if raw_status is not None and str(raw_status).strip().lower() not in ("completed", "success", "ok", "idle"):
            raise RuntimeError(f"agy returned non-completed status: {raw_status}")
        if not reply:
            raise RuntimeError("agy returned an empty assistant reply")
        atomic_write_json(result_path, summary)

        summary["stage"] = "independent-readback"
        summary["readback"] = readback_conversation(agy_bin, resolved_id, args.timeout)
        if not summary["readback"]["verified"]:
            raise RuntimeError(f"Independent agy conversations list did not find {resolved_id}")

        summary.update({"status": "completed", "stage": "done"})
    except (Exception, KeyboardInterrupt) as exc:
        exit_code = 130 if isinstance(exc, KeyboardInterrupt) else 1
        summary.update({"status": "failed", "error": str(exc) or type(exc).__name__})
        if action == "create" and summary["creationState"] == "requesting" and not summary.get("conversationId"):
            summary["creationState"] = "unknown"
    finally:
        summary["resultFile"] = str(result_path)
        atomic_write_json(result_path, summary)

    print(dump(summary), end="")
    return exit_code


def handle_create(args):
    return run_turn(args, action="create", conversation_id=None)


def handle_resume(args):
    cid = args.conversation_id.strip()
    if not cid:
        raise RuntimeError("--conversation-id must be non-empty")
    return run_turn(args, action="resume", conversation_id=cid)


def handle_verify(args):
    agy_bin = resolve_agy_bin(args.agy)
    result = readback_conversation(agy_bin, args.conversation_id.strip(), args.timeout)
    print(dump(result), end="")
    return 0 if result["verified"] else 1


def handle_models(args):
    agy_bin = resolve_agy_bin(args.agy)
    proc = subprocess.run(
        [agy_bin, "models"],
        env=external_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=args.timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"agy models failed (code={proc.returncode}): {proc.stderr.strip()[:400]}")
    models = []
    for line in proc.stdout.splitlines():
        if "\t" in line:
            model_id, label = line.split("\t", 1)
            models.append({"id": model_id.strip(), "label": label.strip()})
    print(dump({"agy": agy_bin, "count": len(models), "models": models}), end="")
    return 0


def add_common_turn_args(parser):
    parser.add_argument("--cwd", required=True, type=Path, help="Existing workspace directory")
    parser.add_argument("--prompt-file", required=True, type=Path, help="UTF-8 prompt file")
    parser.add_argument("--output-dir", type=Path, help="Fresh output directory outside skill (required with --execute)")
    parser.add_argument("--model", help="Exact model ID from `agy models`")
    parser.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), help="Reasoning effort")
    parser.add_argument("--mode", choices=("accept-edits", "auto", "plan"), help="Execution mode")
    parser.add_argument("--project", help="Existing Antigravity CLI project ID or name")
    parser.add_argument("--sandbox", action="store_true", help="Enable terminal sandbox")
    parser.add_argument("--dangerously-skip-permissions", action="store_true", help="Auto-approve tool permissions")
    parser.add_argument("--disable-slash-commands", action="store_true", help="Disable slash command expansion")
    parser.add_argument("--timeout", type=int, default=120, help="Print timeout in seconds (default: 120)")
    parser.add_argument("--agy", default="agy", help="agy executable or path")
    parser.add_argument("--execute", action="store_true", help="Run agy; otherwise only print a plan")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_create = subparsers.add_parser("create", help="Plan or create a persistent external Antigravity CLI conversation")
    add_common_turn_args(p_create)
    p_create.set_defaults(func=handle_create)

    p_resume = subparsers.add_parser("resume", help="Plan or continue an existing external Antigravity CLI conversation")
    p_resume.add_argument("--conversation-id", required=True, help="Existing conversation_id from a prior create")
    add_common_turn_args(p_resume)
    p_resume.set_defaults(func=handle_resume)

    p_verify = subparsers.add_parser("verify", help="Read-only check via `agy conversations list`")
    p_verify.add_argument("--conversation-id", required=True)
    p_verify.add_argument("--agy", default="agy")
    p_verify.add_argument("--timeout", type=int, default=30)
    p_verify.set_defaults(func=handle_verify)

    p_models = subparsers.add_parser("models", help="List available models via `agy models`")
    p_models.add_argument("--agy", default="agy")
    p_models.add_argument("--timeout", type=int, default=30)
    p_models.set_defaults(func=handle_models)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if hasattr(args, "timeout") and not 1 <= args.timeout <= 3600:
        parser.error("--timeout must be between 1 and 3600")
    try:
        return args.func(args)
    except Exception as exc:
        print(dump({"status": "error", "error": str(exc)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
