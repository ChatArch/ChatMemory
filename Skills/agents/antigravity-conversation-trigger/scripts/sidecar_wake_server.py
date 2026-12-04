#!/usr/bin/env python3
"""Antigravity Sidecar: authenticated loopback wake receiver for external tools.

Designed to run as an official Antigravity Desktop Sidecar
(`~/.gemini/config/sidecars/chatevent-wake/sidecar.json`), where Antigravity
automatically places `agentapi` on `$PATH`.

Bridges external callers (Hermes, Codex, ChatEvent, scripts) into Antigravity
Desktop conversations via `agentapi new-conversation` and `agentapi send-message`.

Security contract (byte-for-byte compatible with ChatEvent wake signing):
  - Loopback-only bind (`127.0.0.1`, default port `18792`).
  - Shared 256-bit secret in `$CHATARCH_HOME/tokens/ChatEvent/antigravity-wake.secret`
    (defaults to `~/.chatarch/tokens/ChatEvent/antigravity-wake.secret`, mode 0600,
    symlinks and group/world permissions rejected).
  - Fail-closed HMAC-SHA256 over `"{timestamp}.{nonce}.{raw_body}"` with
    `±300s` clock skew check, bounded TTL nonce replay cache (HTTP 409),
    and 256 KB body size limit (HTTP 413).
"""

from collections import OrderedDict
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18792
DEFAULT_SECRET_REF = "antigravity-wake"
MAX_BODY_BYTES = 262_144
MAX_SKEW_SECONDS = 300
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
FULL_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def chatarch_home_path():
    raw = os.environ.get("CHATARCH_HOME", "").strip()
    return Path(raw).expanduser() if raw else (Path.home() / ".chatarch")


def secret_file_path(secret_ref=DEFAULT_SECRET_REF):
    clean = re.sub(r"[^a-z0-9_-]+", "-", secret_ref.strip().lower()).strip("-_")
    if not clean:
        raise ValueError("invalid secret_ref")
    return chatarch_home_path() / "tokens" / "ChatEvent" / f"{clean}.secret"


def ensure_private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("token directory must not be a symlink")
    if os.name == "posix":
        if info.st_uid != os.getuid():
            raise ValueError("token directory not owned by current user")
        if info.st_mode & 0o077:
            path.chmod(0o700)


def load_or_create_secret(path, *, create=True):
    ensure_private_dir(path.parent.parent)
    ensure_private_dir(path.parent)
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError("wake secret must be a regular non-symlink file")
        if os.name == "posix":
            if info.st_uid != os.getuid():
                raise ValueError("wake secret not owned by current user")
            if info.st_mode & 0o077:
                raise ValueError("wake secret must have 0600 permissions")
        value = path.read_text(encoding="utf-8").strip()
        if len(value) < 32:
            raise ValueError("wake secret shorter than 32 chars")
        return value
    if not create:
        raise FileNotFoundError("wake secret not configured")
    token = secrets.token_hex(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        return load_or_create_secret(path, create=False)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    return token


class NonceReplayCache:
    def __init__(self, ttl_seconds=600, max_entries=4096):
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.max_entries = max(128, int(max_entries))
        self._lock = threading.Lock()
        self._seen = OrderedDict()

    def check_and_store(self, key, now=None):
        ts = time.time() if now is None else float(now)
        cutoff = ts - self.ttl_seconds
        with self._lock:
            while self._seen:
                oldest_key, oldest_ts = next(iter(self._seen.items()))
                if oldest_ts < cutoff:
                    self._seen.popitem(last=False)
                else:
                    break
            if key in self._seen:
                return False
            self._seen[key] = ts
            while len(self._seen) > self.max_entries:
                self._seen.popitem(last=False)
            return True


def verify_hmac_request(secret, raw_body, headers, replay_cache):
    if len(raw_body) > MAX_BODY_BYTES:
        return False, 413, "payload_too_large"
    lower = {str(k).lower(): str(v).strip() for k, v in headers.items()}
    ts_raw = lower.get("x-chatevent-timestamp", "")
    nonce = lower.get("x-chatevent-nonce", "")
    sig_header = lower.get("x-chatevent-signature", "")
    if not ts_raw or not nonce or not sig_header:
        return False, 401, "missing_signature_headers"
    if not re.fullmatch(r"[0-9]{9,12}", ts_raw):
        return False, 401, "invalid_timestamp"
    if not re.fullmatch(r"[A-Za-z0-9._-]{8,128}", nonce):
        return False, 401, "invalid_nonce"
    ts_val = int(ts_raw)
    now = time.time()
    if abs(now - ts_val) > MAX_SKEW_SECONDS:
        return False, 401, "expired_timestamp"
    if not sig_header.startswith("sha256="):
        return False, 401, "invalid_signature_format"
    provided = sig_header[7:]
    signing_input = f"{ts_val}.{nonce}.".encode("utf-8") + raw_body
    expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided, expected):
        return False, 401, "invalid_signature"
    if not replay_cache.check_and_store(f"{ts_val}:{nonce}", now=now):
        return False, 409, "replay_detected"
    return True, 200, "ok"


def invoke_agentapi(action, prompt, *, conversation_id=None, model=None, timeout=60):
    agentapi_bin = os.environ.get("ANTIGRAVITY_AGENTAPI_BIN") or shutil.which("agentapi") or "agentapi"
    if action == "new":
        argv = [agentapi_bin, "new-conversation"]
        if model:
            argv.extend(["--model", str(model)])
        argv.extend(["--", prompt])
    elif action == "send":
        cid = (conversation_id or "").strip()
        if not FULL_UUID_RE.match(cid):
            return 400, {"ok": False, "error": "invalid_conversation_id"}
        safe_prompt = f" {prompt}" if prompt.startswith("-") else prompt
        argv = [agentapi_bin, "send-message", cid, safe_prompt]
    else:
        return 400, {"ok": False, "error": f"unsupported_action:{action}"}

    try:
        proc = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=max(5, min(300, int(timeout))),
        )
    except FileNotFoundError:
        return 503, {"ok": False, "error": "agentapi_not_found_on_path"}
    except subprocess.TimeoutExpired:
        return 504, {"ok": False, "error": "agentapi_timeout"}

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    extracted_id = conversation_id
    if not extracted_id:
        match = UUID_RE.search(stdout)
        if match:
            extracted_id = match.group(0)
    if proc.returncode != 0:
        return 502, {
            "ok": False,
            "error": "agentapi_failed",
            "returncode": proc.returncode,
            "stderr": stderr[:600],
            "stdout": stdout[:600],
        }
    return 200, {
        "ok": True,
        "action": action,
        "conversation_id": extracted_id,
        "returncode": 0,
        "stdout": stdout[:2000],
    }


def make_handler(secret_path, replay_cache):
    class WakeHandler(BaseHTTPRequestHandler):
        server_version = "AntigravityChatEventWake/1.0"

        def log_message(self, fmt, *args):
            sys.stderr.write(f"[chatevent-wake] {fmt % args}\n")
            sys.stderr.flush()

        def _send_json(self, code, body):
            data = (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                agentapi_bin = os.environ.get("ANTIGRAVITY_AGENTAPI_BIN") or shutil.which("agentapi")
                self._send_json(200, {
                    "ok": True,
                    "service": "antigravity-chatevent-wake",
                    "agentapiAvailable": bool(agentapi_bin),
                    "secretConfigured": secret_path.is_file() and not secret_path.is_symlink(),
                })
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self):
            if self.path not in ("/v1/chatevent/wake", "/v1/conversations/new", "/v1/conversations/send"):
                self._send_json(404, {"ok": False, "error": "not_found"})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid_content_length"})
                return
            if content_length <= 0:
                self._send_json(400, {"ok": False, "error": "empty_body"})
                return
            if content_length > MAX_BODY_BYTES:
                self._send_json(413, {"ok": False, "error": "payload_too_large"})
                return
            raw_body = self.rfile.read(content_length)
            try:
                secret = load_or_create_secret(secret_path, create=False)
            except Exception as exc:
                self._send_json(503, {"ok": False, "error": f"secret_error:{type(exc).__name__}"})
                return

            ok, status_code, reason = verify_hmac_request(secret, raw_body, self.headers, replay_cache)
            if not ok:
                self._send_json(status_code, {"ok": False, "error": reason})
                return

            try:
                payload = json.loads(raw_body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("body must be JSON object")
            except Exception:
                self._send_json(400, {"ok": False, "error": "invalid_json"})
                return

            prompt = str(payload.get("prompt") or "").strip()
            if not prompt:
                self._send_json(400, {"ok": False, "error": "missing_prompt"})
                return

            conversation_id = str(payload.get("conversation_id") or payload.get("conversationId") or "").strip() or None
            if self.path == "/v1/conversations/new":
                action = "new"
            elif self.path == "/v1/conversations/send":
                action = "send"
            else:
                action = str(payload.get("action") or ("send" if conversation_id else "new")).strip().lower()

            model = payload.get("model")
            timeout = payload.get("timeout_seconds") or 60
            code, result = invoke_agentapi(
                action,
                prompt,
                conversation_id=conversation_id,
                model=model,
                timeout=timeout,
            )
            self._send_json(code, result)

    return WakeHandler


def main():
    host = os.environ.get("CHATEVENT_WAKE_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Refusing to bind non-loopback host")
    port = int(os.environ.get("CHATEVENT_WAKE_PORT", str(DEFAULT_PORT)))
    secret_ref = os.environ.get("CHATEVENT_WAKE_SECRET_REF", DEFAULT_SECRET_REF)
    sec_path = secret_file_path(secret_ref)
    load_or_create_secret(sec_path, create=True)

    replay_cache = NonceReplayCache()
    server = ThreadingHTTPServer((host, port), make_handler(sec_path, replay_cache))

    def shutdown(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    sys.stderr.write(f"[chatevent-wake] listening on {host}:{port}\n")
    sys.stderr.flush()
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
