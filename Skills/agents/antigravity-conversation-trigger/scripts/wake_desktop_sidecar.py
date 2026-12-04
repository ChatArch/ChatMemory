#!/usr/bin/env python3
"""External signed client for the Antigravity ChatEvent Wake Sidecar.

Runs from ANY external caller (Hermes, Codex, ChatEvent, cron, or shell) with
zero ANTIGRAVITY_* desktop environment variables. Signs requests with the exact
ChatEvent HMAC-SHA256 + timestamp + nonce protocol using
`$CHATARCH_HOME/tokens/ChatEvent/antigravity-wake.secret` (0600).

Subcommands:
  - health          : check whether the local Sidecar receiver is online
  - new             : plan or create a new Antigravity Desktop conversation
  - send            : plan or send a follow-up message to an existing Desktop conversation
  - install-sidecar : plan or install `~/.gemini/config/sidecars/chatevent-wake/`
                      (never edits `config.json`; user enables it in Antigravity UI)
"""

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import time
import urllib.error
import urllib.request


DEFAULT_URL = "http://127.0.0.1:18792"
DEFAULT_SECRET_REF = "antigravity-wake"
MAX_PROMPT_BYTES = 200 * 1024
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def chatarch_home_path():
    raw = os.environ.get("CHATARCH_HOME", "").strip()
    return Path(raw).expanduser() if raw else (Path.home() / ".chatarch")


def secret_file_path(secret_ref=DEFAULT_SECRET_REF):
    clean = re.sub(r"[^a-z0-9_-]+", "-", secret_ref.strip().lower()).strip("-_")
    if not clean:
        raise RuntimeError("invalid --secret-ref")
    return chatarch_home_path() / "tokens" / "ChatEvent" / f"{clean}.secret"


def ensure_private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise RuntimeError("token directory must not be a symlink")
    if os.name == "posix" and (info.st_mode & 0o077):
        path.chmod(0o700)


def load_secret(path, *, create=False):
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise RuntimeError("wake secret must be a regular non-symlink file")
        if os.name == "posix":
            if info.st_uid != os.getuid():
                raise RuntimeError("wake secret not owned by current user")
            if info.st_mode & 0o077:
                raise RuntimeError("wake secret must have 0600 permissions")
        value = path.read_text(encoding="utf-8").strip()
        if len(value) < 32:
            raise RuntimeError("wake secret shorter than 32 chars")
        return value
    if not create:
        raise RuntimeError(
            "Wake secret not found. Run `install-sidecar --execute` and enable "
            "the Sidecar in Antigravity Automations Dashboard first."
        )
    ensure_private_dir(path.parent.parent)
    ensure_private_dir(path.parent)
    token = secrets.token_hex(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        return load_secret(path, create=False)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    return token


def sign_body(secret, raw_body):
    ts = int(time.time())
    nonce = secrets.token_hex(16)
    signing_input = f"{ts}.{nonce}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    return {
        "X-ChatEvent-Timestamp": str(ts),
        "X-ChatEvent-Nonce": nonce,
        "X-ChatEvent-Signature": f"sha256={digest}",
    }


def load_prompt(args):
    if args.prompt_file:
        stat_info = args.prompt_file.stat()
        if stat_info.st_size > MAX_PROMPT_BYTES:
            raise RuntimeError("--prompt-file exceeds 200 KB limit")
        text = args.prompt_file.read_text(encoding="utf-8").strip()
    elif args.prompt:
        text = args.prompt.strip()
    else:
        raise RuntimeError("Provide --prompt or --prompt-file")
    if not text:
        raise RuntimeError("Prompt must be non-empty")
    return text


def _urlopen_direct(req, timeout):
    # Bypass system/env HTTP proxies for loopback requests.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, timeout=timeout)


def post_signed(base_url, endpoint, payload, secret_ref, timeout):
    sec_path = secret_file_path(secret_ref)
    secret = load_secret(sec_path, create=False)
    raw_body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        **sign_body(secret, raw_body),
    }
    url = base_url.rstrip("/") + endpoint
    req = urllib.request.Request(url, data=raw_body, headers=headers, method="POST")
    try:
        with _urlopen_direct(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read(4096).decode("utf-8", errors="replace").strip()
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"ok": False, "error": body}
        return exc.code, parsed
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Cannot reach Antigravity Wake Sidecar at {url}: {exc.reason}. "
            "Ensure the sidecar is installed and enabled in Antigravity Automations Dashboard."
        ) from None


def handle_health(args):
    url = args.url.rstrip("/") + "/health"
    req = urllib.request.Request(url, method="GET")
    try:
        with _urlopen_direct(req, timeout=args.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print(dump({"httpStatus": resp.status, **data}), end="")
            return 0 if data.get("ok") else 1
    except urllib.error.URLError as exc:
        print(dump({"ok": False, "error": f"unreachable: {exc.reason}"}), end="")
        return 1


def handle_new(args):
    prompt = load_prompt(args)
    payload = {"action": "new", "prompt": prompt}
    if args.model:
        payload["model"] = args.model
    plan = {
        "action": "new",
        "mode": "execute" if args.execute else "plan",
        "url": args.url.rstrip("/") + "/v1/chatevent/wake",
        "secretRef": args.secret_ref,
        "model": args.model,
        "promptSha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0
    code, result = post_signed(args.url, "/v1/chatevent/wake", payload, args.secret_ref, args.timeout)
    print(dump({"httpStatus": code, **result}), end="")
    return 0 if (200 <= code < 300 and result.get("ok")) else 1


def handle_send(args):
    cid = args.conversation_id.strip()
    if not UUID_RE.match(cid):
        raise RuntimeError("--conversation-id must be a valid UUID")
    prompt = load_prompt(args)
    payload = {"action": "send", "conversation_id": cid, "prompt": prompt}
    plan = {
        "action": "send",
        "mode": "execute" if args.execute else "plan",
        "url": args.url.rstrip("/") + "/v1/chatevent/wake",
        "secretRef": args.secret_ref,
        "conversationId": cid,
        "promptSha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0
    code, result = post_signed(args.url, "/v1/chatevent/wake", payload, args.secret_ref, args.timeout)
    print(dump({"httpStatus": code, **result}), end="")
    return 0 if (200 <= code < 300 and result.get("ok")) else 1


def handle_install_sidecar(args):
    sidecar_id = args.sidecar_id.strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", sidecar_id):
        raise RuntimeError("--sidecar-id must match [a-z0-9][a-z0-9_-]*")
    sidecar_dir = Path.home() / ".gemini" / "config" / "sidecars" / sidecar_id
    server_src = Path(__file__).resolve().parent / "sidecar_wake_server.py"
    server_dst = sidecar_dir / "wake_server.py"
    manifest_dst = sidecar_dir / "sidecar.json"
    sec_path = secret_file_path(args.secret_ref)

    env_map = {
        "CHATEVENT_WAKE_PORT": str(args.port),
        "CHATEVENT_WAKE_SECRET_REF": args.secret_ref,
    }
    manifest = {
        "display_name": args.display_name,
        "description": (
            f"Authenticated loopback wake receiver (127.0.0.1:{args.port}) bridging "
            "ChatEvent, Hermes, Codex, and external scripts to Antigravity Desktop via official agentapi."
        ),
        "command": "python3",
        "args": [str(server_dst)],
        "env": env_map,
        "restart_policy": "always",
    }
    plan = {
        "action": "install-sidecar",
        "mode": "execute" if args.execute else "plan",
        "sidecarId": sidecar_id,
        "displayName": args.display_name,
        "port": args.port,
        "secretRef": args.secret_ref,
        "modifiesConfigJson": False,
        "nextStep": "Enable the sidecar and choose its projectId in Antigravity Automations Dashboard (sidecar://dashboard).",
    }
    if not args.execute:
        print(dump(plan), end="")
        return 0

    sidecar_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.copyfile(server_src, server_dst)
    os.chmod(server_dst, 0o700)
    manifest_dst.write_text(dump(manifest), encoding="utf-8")
    os.chmod(manifest_dst, 0o600)
    load_secret(sec_path, create=True)
    print(dump({
        **plan,
        "status": "installed",
        "secretProvisioned": True,
    }), end="")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_health = subparsers.add_parser("health", help="Check Sidecar wake receiver health")
    p_health.add_argument("--url", default=DEFAULT_URL)
    p_health.add_argument("--timeout", type=float, default=5.0)
    p_health.set_defaults(func=handle_health)

    p_new = subparsers.add_parser("new", help="Plan or create a new Antigravity Desktop conversation via Sidecar")
    p_new.add_argument("--prompt", help="Inline prompt text")
    p_new.add_argument("--prompt-file", type=Path, help="UTF-8 prompt file")
    p_new.add_argument("--model", help="Optional model passed to `agentapi new-conversation --model`")
    p_new.add_argument("--url", default=DEFAULT_URL)
    p_new.add_argument("--secret-ref", default=DEFAULT_SECRET_REF)
    p_new.add_argument("--timeout", type=float, default=60.0)
    p_new.add_argument("--execute", action="store_true")
    p_new.set_defaults(func=handle_new)

    p_send = subparsers.add_parser("send", help="Plan or send a follow-up message to an Antigravity Desktop conversation")
    p_send.add_argument("--conversation-id", required=True)
    p_send.add_argument("--prompt", help="Inline prompt text")
    p_send.add_argument("--prompt-file", type=Path, help="UTF-8 prompt file")
    p_send.add_argument("--url", default=DEFAULT_URL)
    p_send.add_argument("--secret-ref", default=DEFAULT_SECRET_REF)
    p_send.add_argument("--timeout", type=float, default=60.0)
    p_send.add_argument("--execute", action="store_true")
    p_send.set_defaults(func=handle_send)

    p_inst = subparsers.add_parser("install-sidecar", help="Install sidecar.json + wake_server.py and provision 0600 HMAC secret")
    p_inst.add_argument("--sidecar-id", default="chatevent-wake")
    p_inst.add_argument("--display-name", default="ChatEvent Wake Receiver")
    p_inst.add_argument("--port", type=int, default=18792)
    p_inst.add_argument("--secret-ref", default=DEFAULT_SECRET_REF)
    p_inst.add_argument("--execute", action="store_true")
    p_inst.set_defaults(func=handle_install_sidecar)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(dump({"ok": False, "error": str(exc)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
