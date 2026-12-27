"""Read-only T3 Connect diagnostics. Never forward raw CLI replies or device details."""
import argparse
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys


def read_json(cmd, timeout=15, data=b""):
    try:
        result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout, check=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def obj(value):
    return value if isinstance(value, dict) else {}


def flag(value):
    return value if isinstance(value, bool) else None


def desktop_scope():
    home = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3").expanduser()
    try:
        settings = json.loads((home / "userdata/desktop-settings.json").read_bytes())
    except (OSError, ValueError):
        return None
    if isinstance(settings, dict):
        mode = settings.get("serverExposureMode", "local-only")
        if mode in ("local-only", "network-accessible"):
            return mode
    return None


def ios(row):
    return obj(obj(row).get("client")).get("os") == "iOS"


def last_connection(rows):
    times = []
    for row in rows:
        value = row.get("lastConnectedAt")
        if isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if dt.tzinfo:
                    times.append(dt.astimezone(timezone.utc))
            except (ValueError, OverflowError):
                pass
    return max(times).isoformat().replace("+00:00", "Z") if times else None


def online(rows):
    if rows is None:
        return None
    values = [flag(row.get("connected")) for row in rows]
    if any(values):
        return True
    return None if None in values else False


def inspect_host(key):
    t3 = shutil.which("t3") or str(Path.home() / ".local/bin/t3")

    def read(*args):
        return read_json([t3, *args, "--json"])

    setup = obj(read("status"))
    link = obj(read("connect", "status"))
    reach = obj(link.get("reachability"))
    state = reach.get("status")
    count = reach.get("readyConnections")
    devices = obj(read("auth", "connect-device", "list"))
    trusted, waiting = devices.get("trusted"), devices.get("waiting")
    sessions = read("auth", "session", "list")
    mobile = [s for s in sessions if ios(s)] if isinstance(sessions, list) else None
    account = link.get("cloudUserId")
    tag = None
    if (link.get("authenticated") is True and link.get("linked") is True
            and link.get("revoked") is False and isinstance(account, str) and account.strip()):
        tag = hmac.digest(key, account.encode(), "sha256").hex()
    return {
        "connect_enabled": flag(obj(setup.get("connect")).get("enabled")),
        "authenticated": flag(link.get("authenticated")),
        "linked": flag(link.get("linked")),
        "revoked": flag(link.get("revoked")),
        "reachability": state if state in ("reachable", "unreachable") else None,
        "ready_connections": count if type(count) is int and count >= 0 else None,
        "publish_activity": flag(link.get("publishAgentActivity")),
        "cli_lan": flag(obj(setup.get("lan")).get("enabled")),
        "desktop_scope": desktop_scope(),
        "service_installed": flag(obj(setup.get("service")).get("installed")),
        "trusted_ios": sum(map(ios, trusted)) if isinstance(trusted, list) else None,
        "pending": len(waiting) if isinstance(waiting, list) else None,
        "ios_connected": online(mobile),
        "ios_last_connected_at": last_connection(mobile or []),
    }, tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-ssh", metavar="ALIAS",
                        help="Also check one authorized SSH host with Python 3 and t3")
    args = parser.parse_args()
    peer = args.compare_ssh
    if peer is not None and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", peer):
        parser.error("Use a configured SSH alias.")
    key = secrets.token_bytes(32)
    local, a = inspect_host(key)
    report = {"local": local}
    if peer:
        # Send this read-only probe over stdin. The account comparison tag is single-use.
        cmd = ["ssh", "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
               "-o", "ConnectTimeout=8", peer, "python3", "-", key.hex()]
        result = read_json(cmd, timeout=75, data=Path(__file__).read_bytes())
        remote, b = result if isinstance(result, list) and len(result) == 2 else (None, None)
        valid = isinstance(remote, dict) and remote.keys() == local.keys()
        report["peer"] = remote if valid else None
        report["same_host_account"] = (a == b) if valid and a and b else None
    print(json.dumps(report, indent=2))
    return int(any(obj(v).get("linked") is None for k, v in report.items()
                   if k in ("local", "peer")))


if __name__ == "__main__":
    if sys.argv[0] == "-" and len(sys.argv) == 2 and re.fullmatch("[0-9a-f]{64}", sys.argv[1]):
        print(json.dumps(inspect_host(bytes.fromhex(sys.argv[1]))))
    else:
        sys.exit(main())
