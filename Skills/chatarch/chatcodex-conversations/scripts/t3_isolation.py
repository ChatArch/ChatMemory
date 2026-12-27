"""Read-only check of T3 Codex provider paths. Never read messages or login files."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tomllib


REQUIRED = {"sessions", "archived_sessions", "thread-writer-locks", "sqlite"}
STATE = REQUIRED | {
    "session_index.jsonl", "session_index.jsonl.lock", "history.jsonl",
    "rollout-images", "rollout-migrations", "project-metadata-locks",
    "app-server-control", "app-server-daemon", "ipc", "memories", "logs",
    "config.toml",
}


def absolute(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("expected absolute path")
    return path.resolve()


def overlaps(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def check_home(home, shared, desktop):
    if overlaps(home, desktop) or overlaps(shared, desktop):
        return {"desktop_overlap"}
    if not home.is_dir() or not shared.is_dir():
        return {"missing_directory"}
    issues = set()
    for name in REQUIRED:
        if not (home / name).is_dir():
            issues.add("unverified_directory")
    for entry in home.iterdir():
        if home != shared and entry.is_symlink():
            # Check the first hop too. A stale link may now be dangling.
            destination = Path(os.path.abspath(home / entry.readlink()))
            if destination.is_relative_to(desktop):
                issues.add("legacy_desktop_link")
        if entry.name not in STATE and ".sqlite" not in entry.name:
            continue
        target = entry.resolve()
        account_local = not entry.is_symlink() and (
            entry.name in {"memories", "logs", ".sqlite-maintenance.lock"}
            or re.fullmatch(r"turn_metadata_[0-9]+\.sqlite(?:-wal|-shm)?", entry.name)
        )
        if target.is_symlink():
            issues.add("unresolved_state_link")
        elif overlaps(target, desktop) or (not account_local and not target.is_relative_to(shared)):
            issues.add("state_outside_private_home")
        elif entry.name in REQUIRED and target != shared / entry.name:
            issues.add("unexpected_account_target")
        elif target.is_file() and target.stat().st_nlink > 1:
            issues.add("hardlinked_state")
        elif entry.name == "config.toml":
            if target != shared / "config.toml" or not target.is_file():
                issues.add("check_config_target")
                continue
            with target.open("rb") as stream:
                config = tomllib.load(stream)
            if any(key in config for key in ("sqlite_home", "log_dir")):
                issues.add("check_storage_overrides")
    return issues


def audit(settings, desktop):
    providers = settings["providerInstances"]
    report = []
    roots = set()
    issues = set()
    for key, instance in providers.items():
        if instance.get("driver") != "codex" or instance.get("enabled") is False:
            continue
        config = instance.get("config", {})
        shared = config.get("homePath", "").strip()
        shadow = config.get("shadowHomePath", "").strip()
        flags = set()
        if not shared:
            flags.add("implicit_home")
        else:
            root = absolute(shared)
            roots.add(root)
            flags.update(check_home(root, root, desktop))
            if shadow:
                private = absolute(shadow)
                if overlaps(private, root):
                    flags.add("account_home_overlap")
                else:
                    flags.update(check_home(private, root, desktop))
        if config.get("launchArgs") or instance.get("environment"):
            flags.add("check_launch_overrides")
        report.append({"default": key == "codex", "issues": sorted(flags)})
    if not report:
        issues.add("no_explicit_enabled_codex")
    if "codex" not in providers:
        issues.add("implicit_default_unverified")
    if len(roots) > 1:
        issues.add("multiple_session_homes")
    return {"issues": sorted(issues), "providers": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--t3-home", default=os.environ.get("T3CODE_HOME") or "~/.t3")
    parser.add_argument("--desktop-home", default="~/.codex")
    args = parser.parse_args()
    try:
        path = absolute(args.t3_home) / "userdata" / "settings.json"
        result = audit(json.loads(path.read_bytes()), absolute(args.desktop_home))
    except (OSError, RuntimeError, AttributeError, KeyError, ValueError, TypeError):
        print(json.dumps({"error": "unable_to_verify_paths_or_settings"}))
        return 2
    print(json.dumps(result, indent=2))
    return int(bool(result["issues"]) or any(row["issues"] for row in result["providers"]))


if __name__ == "__main__":
    sys.exit(main())
