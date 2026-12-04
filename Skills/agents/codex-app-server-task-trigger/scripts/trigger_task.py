#!/usr/bin/env python3
"""Plan or explicitly run one persistent task through Codex App Server stdio.

Uses the existing Codex login. Does not borrow desktop IPC or implement client
tools, human approvals, or automatic retries. Each execution needs a fresh output
directory. A second process verifies saved history after the creator has exited.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import select
import signal
import subprocess
import sys
import threading
import time


MAX_LINE = 4 * 1024 * 1024
MAX_LOG = 2 * 1024 * 1024
MAX_HISTORY = 16 * 1024 * 1024
MAX_PAGES = 100
STRIPPED_ENV = (
    "CODEX_APP_TOOLS_PIPE_PATH", "CODEX_THREAD_ID", "CODEX_TURN_ID",
    "CODEX_SESSION_ID", "CODEX_PARENT_THREAD_ID", "CODEX_CALL_ID",
    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class Rpc:
    """One owned process group, bounded protocol reader, and shared deadline."""

    def __init__(self, args, output, label, deadline):
        self.args, self.output, self.label = args, output, label
        self.deadline, self.proc = deadline, None
        self.messages = queue.Queue(maxsize=512)
        self.reader_error, self.counter, self.closed = None, 0, False
        self.done, self.items, self.rejected = {}, {}, []
        self.received_bytes, self.log_truncated = 0, False
        self.threads, self.log, self.cleanup_errors = [], None, []

    def start(self):
        self.log = (self.output / (self.label + ".stderr.log")).open("xb")
        env = os.environ.copy()
        for key in STRIPPED_ENV:
            env.pop(key, None)
        self.proc = subprocess.Popen(
            [self.args.codex, "app-server", "--listen", "stdio://"],
            cwd=self.args.cwd, env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", start_new_session=True,
        )
        os.set_blocking(self.proc.stdin.fileno(), False)
        for target in (self._read, self._stderr):
            worker = threading.Thread(target=target, daemon=True)
            self.threads.append(worker)
            worker.start()
        self.call("initialize", {
            "clientInfo": {"name": "external_task_trigger", "version": "1.0.0"},
            "capabilities": {"experimentalApi": True},
        })
        self.send({"method": "initialized", "params": {}})

    def _read(self):
        try:
            while True:
                line = self.proc.stdout.readline(MAX_LINE + 1)
                if not line:
                    break
                if len(line) > MAX_LINE:
                    raise RuntimeError("App Server protocol line exceeded size limit")
                message = json.loads(line)
                if not isinstance(message, dict):
                    raise RuntimeError("App Server returned a non-object message")
                self.messages.put(message, timeout=2)
        except Exception as exc:
            self.reader_error = str(exc)
        finally:
            try:
                self.messages.put(None, timeout=1)
            except queue.Full:
                pass

    def _stderr(self):
        written = 0
        try:
            while True:
                chunk = self.proc.stderr.read(4096)
                if not chunk:
                    break
                data = chunk.encode("utf-8", errors="replace")
                kept = data[:max(0, MAX_LOG - written)]
                self.log.write(kept)
                written += len(kept)
                self.log_truncated |= len(kept) != len(data)
        except Exception as exc:
            self.reader_error = self.reader_error or "stderr reader: " + str(exc)

    def send(self, message):
        data = memoryview((json.dumps(message, ensure_ascii=False) + "\n").encode())
        fd = self.proc.stdin.fileno()
        while data:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
                raise TimeoutError("Timed out writing to App Server")
            try:
                data = data[os.write(fd, data):]
            except BlockingIOError:
                continue

    def receive(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Task trigger deadline exceeded")
        if self.reader_error:
            raise RuntimeError(self.reader_error)
        try:
            message = self.messages.get(timeout=remaining)
        except queue.Empty as exc:
            raise TimeoutError("Timed out waiting for App Server") from exc
        if message is None:
            raise RuntimeError(self.reader_error or "App Server closed its output")
        self.received_bytes += len(json.dumps(message))
        if self.received_bytes > MAX_HISTORY:
            raise RuntimeError("Protocol traffic exceeded bounded capture limit")
        method, params = message.get("method"), message.get("params", {})
        if method and "id" in message:
            self.rejected.append({"method": method, "id": message["id"]})
            self.send({"id": message["id"], "error": {
                "code": -32601,
                "message": "This external client does not implement tools or human approvals; use a desktop host for these capabilities",
            }})
        elif method == "turn/completed":
            self.done[params["turn"]["id"]] = params["turn"]
        elif method == "item/completed":
            item = params.get("item", {})
            if item.get("type") == "agentMessage":
                self.items[(params.get("turnId"), item.get("id"))] = item
        return message

    def call(self, method, params):
        self.counter += 1
        request_id = self.counter
        self.send({"id": request_id, "method": method, "params": params})
        while True:
            message = self.receive()
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message["result"]

    def pages(self, method, params):
        cursor, seen = None, set()
        for _ in range(MAX_PAGES):
            page = self.call(method, {**params, "cursor": cursor, "limit": 100})
            yield from page["data"]
            cursor = page.get("nextCursor")
            if not cursor:
                return
            if cursor in seen:
                raise RuntimeError(f"{method}: repeated pagination cursor")
            seen.add(cursor)
        raise RuntimeError(f"{method}: pagination limit exceeded")

    def close(self):
        if self.closed:
            return self.cleanup_errors
        self.closed = True
        if self.proc:
            try:
                self.proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            # start_new_session makes this group exclusive to this Rpc instance.
            for sig, wait in ((signal.SIGTERM, 2), (signal.SIGKILL, 2)):
                try:
                    os.killpg(self.proc.pid, sig)
                except ProcessLookupError:
                    break
                except OSError as exc:
                    self.cleanup_errors.append(str(exc))
                    break
                try:
                    self.proc.wait(timeout=wait)
                except subprocess.TimeoutExpired:
                    continue
                time.sleep(0.05)
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.cleanup_errors.append("Owned App Server did not exit")
            for worker in self.threads:
                worker.join(timeout=1)
            for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
                if stream and not stream.closed:
                    stream.close()
        if self.log:
            self.log.close()
        return self.cleanup_errors


def reply_text(items):
    messages = [i for i in items if i.get("type") == "agentMessage"]
    final = [i for i in messages if i.get("phase") == "final_answer"]
    return "\n".join(i.get("text", "") for i in (final or messages)).strip()


def verify_effective(created, args):
    expected = {"model": args.model, "reasoningEffort": args.effort,
                "cwd": str(args.cwd), "approvalPolicy": args.approval_policy}
    for key, value in expected.items():
        if created.get(key) != value:
            raise RuntimeError(f"Effective {key} differs from requested value")
    if created.get("runtimeWorkspaceRoots") != [str(args.cwd)]:
        raise RuntimeError("Effective workspace roots differ from request")
    if args.permissions:
        if (created.get("activePermissionProfile") or {}).get("id") != args.permissions:
            raise RuntimeError("Effective permissions profile differs from request")
    else:
        kind = {"read-only": "readOnly", "workspace-write": "workspaceWrite",
                "danger-full-access": "dangerFullAccess"}[args.sandbox]
        if created.get("sandbox", {}).get("type") != kind:
            raise RuntimeError("Effective sandbox differs from request")
    if args.project_id and created["thread"].get("projectId") != args.project_id:
        raise RuntimeError("Effective project assignment differs from request")


def readback(rpc, summary, args, prompt):
    thread_id, turn_id = summary["threadId"], summary["turnId"]
    thread = rpc.call("thread/read", {"threadId": thread_id})["thread"]
    if (thread.get("id") != thread_id or thread.get("name") != args.title
            or thread.get("cwd") != str(args.cwd) or thread.get("ephemeral") is not False):
        raise RuntimeError("Independent thread metadata verification failed")
    if args.project_id and thread.get("projectId") != args.project_id:
        raise RuntimeError("Independent project assignment verification failed")
    turn = next((t for t in rpc.pages("thread/turns/list", {
        "threadId": thread_id, "sortDirection": "asc", "itemsView": "notLoaded",
    }) if t["id"] == turn_id), None)
    if not turn or turn.get("status") != "completed":
        raise RuntimeError("Independent readback did not find the completed root turn")
    entries = list(rpc.pages("thread/items/list", {
        "threadId": thread_id, "turnId": turn_id, "sortDirection": "asc",
    }))
    if any(e.get("outputDeferred") for e in entries):
        raise RuntimeError("Readback contains deferred output; cannot verify completely")
    items = [e["item"] for e in entries if e["turnId"] == turn_id]
    inputs = ["\n".join(c.get("text", "") for c in i.get("content", [])
                        if c.get("type") == "text")
              for i in items if i.get("type") == "userMessage"]
    reply = reply_text(items)
    if prompt not in inputs or not reply or reply != summary["reply"]:
        raise RuntimeError("Independent input or assistant reply verification failed")
    return {"verified": True, "id": thread_id, "name": thread["name"],
            "cwd": thread["cwd"], "projectId": thread.get("projectId"),
            "turnId": turn_id, "turnStatus": turn["status"], "reply": reply}


def execute(args, prompt, plan):
    args.output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    result_path = args.output_dir / "result.json"
    summary = {**plan, "status": "starting", "threadId": None, "stage": "initialize",
               "creationState": "not-requested"}
    # Refuse reuse, including concurrent invocations and failed earlier attempts.
    with result_path.open("x", encoding="utf-8") as stream:
        stream.write(dump(summary))
    os.chmod(result_path, 0o600)

    def checkpoint():
        temporary = args.output_dir / "result.json.tmp"
        with temporary.open("w", encoding="utf-8") as stream:
            stream.write(dump(summary))
        os.chmod(temporary, 0o600)
        os.replace(temporary, result_path)

    deadline, clients, exit_code = time.monotonic() + args.timeout, [], 0
    try:
        creator = Rpc(args, args.output_dir, "creator", deadline)
        clients.append(creator)
        creator.start()
        model = next((m for m in creator.pages("model/list", {})
                      if m.get("model") == args.model), None)
        if not model or args.effort not in {
                e["reasoningEffort"] for e in model.get("supportedReasoningEfforts", [])}:
            raise RuntimeError("Account catalog does not advertise requested model / effort")
        if args.permissions:
            profile = next((p for p in creator.pages("permissionProfile/list", {
                "cwd": str(args.cwd),
            }) if p["id"] == args.permissions), None)
            if not profile or not profile.get("allowed"):
                raise RuntimeError("Requested permission profile is absent or disallowed")
        params = {"cwd": str(args.cwd), "runtimeWorkspaceRoots": [str(args.cwd)],
                  "model": args.model, "config": {"model_reasoning_effort": args.effort},
                  "approvalPolicy": args.approval_policy, "ephemeral": False}
        params["permissions" if args.permissions else "sandbox"] = args.permissions or args.sandbox
        if args.project_id:
            params["projectId"] = args.project_id
        summary["stage"] = "thread/start"
        summary["creationState"] = "requesting"
        checkpoint()
        created = creator.call("thread/start", params)
        summary.update({"threadId": created["thread"]["id"], "status": "created",
                        "creationState": "created"})
        summary["url"] = "codex://threads/" + summary["threadId"]
        summary["effective"] = {k: created.get(k) for k in (
            "model", "reasoningEffort", "cwd", "approvalPolicy", "sandbox",
            "activePermissionProfile", "runtimeWorkspaceRoots",
        )}
        checkpoint()  # Save identity before validation or any further operation.
        verify_effective(created, args)
        creator.call("thread/name/set", {"threadId": summary["threadId"], "name": args.title})
        summary["stage"] = "turn/start"
        started = creator.call("turn/start", {
            "threadId": summary["threadId"], "model": args.model, "effort": args.effort,
            "input": [{"type": "text", "text": prompt}],
        })
        summary["turnId"] = started["turn"]["id"]
        checkpoint()
        while summary["turnId"] not in creator.done:
            creator.receive()
        turn = creator.done[summary["turnId"]]
        summary["taskStatus"] = turn["status"]
        if turn["status"] != "completed":
            raise RuntimeError(f"Root turn ended as {turn['status']}: {turn.get('error')}")
        messages = [item for (tid, _), item in creator.items.items()
                    if tid == summary["turnId"]]
        summary["reply"] = reply_text(messages or turn.get("items", []))
        if not summary["reply"]:
            raise RuntimeError("Root turn returned no complete assistant message")
        checkpoint()
        if creator.close():
            raise RuntimeError("Creator cleanup failed")
        summary["stage"] = "independent-readback"
        verifier = Rpc(args, args.output_dir, "verifier", deadline)
        clients.append(verifier)
        verifier.start()
        summary["readback"] = readback(verifier, summary, args, prompt)
        if verifier.close():
            raise RuntimeError("Verifier cleanup failed")
        summary["desktopOpen"] = "not-requested"
        if args.open:
            summary["stage"] = "desktop-open"
            if sys.platform != "darwin":
                raise RuntimeError("--open currently supports macOS; use the returned URL manually")
            subprocess.run(["open", summary["url"]], check=True,
                           timeout=max(0.1, min(10, deadline - time.monotonic())))
            summary["desktopOpen"] = "requested-not-visually-verified"
        summary.update({"status": "completed", "stage": "done"})
    except (Exception, KeyboardInterrupt) as exc:
        exit_code = 130 if isinstance(exc, KeyboardInterrupt) else 1
        summary.update({"status": "failed", "error": str(exc) or type(exc).__name__})
        if summary["creationState"] == "requesting" and not summary.get("threadId"):
            summary["creationState"] = "unknown"
    finally:
        for client in reversed(clients):
            try:
                errors = client.close()
            except Exception as exc:
                errors = [str(exc)]
            if errors:
                summary.setdefault("cleanupErrors", []).extend(errors)
                summary["status"], exit_code = "failed", 1
        summary["clientRequestsRejected"] = [r for c in clients for r in c.rejected]
        summary["stderrTruncated"] = any(c.log_truncated for c in clients)
        summary["resultFile"] = str(result_path)
        checkpoint()
    print(dump(summary), end="")
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cwd", required=True, type=Path, help="Existing absolute workspace directory")
    parser.add_argument("--model", required=True, help="Exact model/list model ID")
    parser.add_argument("--effort", required=True, help="Reasoning effort advertised by that model")
    parser.add_argument("--title", required=True)
    parser.add_argument("--prompt-file", required=True, type=Path, help="UTF-8 task input")
    parser.add_argument("--output-dir", required=True, type=Path, help="Fresh result directory outside the skill")
    permissions = parser.add_mutually_exclusive_group()
    permissions.add_argument("--sandbox", choices=("read-only", "workspace-write", "danger-full-access"), help="Default: read-only")
    permissions.add_argument("--permissions", help="Allowed named permission profile ID")
    parser.add_argument("--approval-policy", choices=("never", "on-request"), default="never", help="Default: never; this helper never approves client requests")
    parser.add_argument("--project-id", help="Optional server project ID; failure is not retried without it")
    parser.add_argument("--codex", default="codex", help="Codex executable or path")
    parser.add_argument("--timeout", type=float, default=180, help="Overall protocol deadline in seconds (default: 180)")
    parser.add_argument("--open", action="store_true", help="Request macOS desktop deep-link opening after verification")
    parser.add_argument("--execute", action="store_true", help="Create a real persistent thread; otherwise only print a plan")
    args = parser.parse_args()
    if not args.cwd.is_absolute() or not args.cwd.is_dir():
        parser.error("--cwd must be an existing absolute directory")
    args.cwd, args.output_dir = args.cwd.resolve(), args.output_dir.resolve()
    if inside(args.output_dir, Path(__file__).resolve().parents[1]):
        parser.error("--output-dir must be outside the installed skill directory")
    if not 0 < args.timeout <= 3600:
        parser.error("--timeout must be greater than zero and at most 3600")
    if not all(v.strip() for v in (args.model, args.effort, args.title)):
        parser.error("model, effort, and title must be nonempty")
    args.sandbox = args.sandbox or (None if args.permissions else "read-only")
    try:
        if args.prompt_file.stat().st_size > MAX_LINE:
            parser.error("--prompt-file exceeds the bounded input size")
        prompt = args.prompt_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    if not prompt.strip():
        parser.error("--prompt-file is empty")
    plan = {"mode": "execute" if args.execute else "plan", "model": args.model,
            "effort": args.effort, "cwd": str(args.cwd), "title": args.title,
            "sandbox": args.sandbox, "permissions": args.permissions,
            "approvalPolicy": args.approval_policy, "projectId": args.project_id,
            "promptFile": str(args.prompt_file.resolve()),
            "promptSha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "outputDir": str(args.output_dir), "timeoutSeconds": args.timeout,
            "openDesktop": args.open, "codex": args.codex,
            "clientToolHandler": False, "automaticRetries": False}
    if not args.execute:
        print(dump(plan), end="")
        return 0
    if os.name != "posix":
        parser.error("Execution currently requires POSIX process-group support")
    def terminate(*_):
        raise KeyboardInterrupt("Termination requested")
    signal.signal(signal.SIGTERM, terminate)
    try:
        return execute(args, prompt, plan)
    except Exception as exc:
        print(dump({"status": "failed-before-start", "error": str(exc),
                    "outputDir": str(args.output_dir)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
