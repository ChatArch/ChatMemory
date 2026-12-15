"""Build an offline index of explicitly selected transcript exports and CCT bundles."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import uuid


def identify(path):
    """Keep separately packaged copies of identical history in the same variant."""
    if path.suffix.lower() == ".md":
        digest = hashlib.sha256()
        with path.open("rb") as src:
            for block in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(block)
        # Even a UUID-looking filename is not proof of a thread's identity.
        return "markdown", digest.hexdigest(), digest.hexdigest()

    # Reuse ChatCodex's offline archive checks. Never echo its titles, paths or stderr.
    result = subprocess.run(
        ["chatcodex", "inspect", str(path.absolute()), "-I"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=180,
    )
    manifest = json.loads(result.stdout)["manifest"]
    if manifest["format"] != "cct.codexbundle":
        raise ValueError("not a CCT bundle")
    thread = str(uuid.UUID(manifest["thread_id"]))
    # An inherited conversation depends on the complete set of physical rollouts.
    members = sorted((row["rollout_id"], row["sha256"]) for row in manifest["sessions"])
    if not members or not any(row["id"] == thread for row in manifest["sessions"]):
        raise ValueError("missing session")
    key = hashlib.sha256(json.dumps([thread, members]).encode()).hexdigest()
    return thread, key, manifest["snapshot_id"]


def catalog(sources):
    groups = {}
    skipped = files = 0
    devices = set()
    for label, name in sources:
        if not label.strip() or label in devices:
            raise ValueError("use unique device labels")
        devices.add(label)
        root = Path(name).expanduser()
        if root.is_symlink():
            raise ValueError("source must not be a symlink")
        paths = sorted(root.iterdir()) if root.is_dir() else [root]
        selected = 0
        for path in paths:
            if path.suffix.lower() not in {".md", ".codexbundle"}:
                skipped += 1
                continue
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode) or not before.st_size:
                raise ValueError("empty or non-regular input")
            thread, key, digest = identify(path)
            after = path.lstat()
            if (not os.path.samestat(before, after) or before.st_size != after.st_size
                    or before.st_mtime_ns != after.st_mtime_ns):
                raise ValueError("input changed")
            if not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("invalid digest")
            variants = groups.setdefault(thread, {})
            variants.setdefault(key, []).append({"device": label, "file": path.name, "sha256": digest})
            selected += 1
            files += 1
        if not selected:
            raise ValueError("empty selection")
    multi = sorted(t for t in groups if t != "markdown" and len(groups[t]) > 1)
    unique = sum(map(len, groups.values()))
    summary = {"devices": len(devices), "files": files, "unique_contents": unique,
               "repeat_copies": files - unique, "threads_with_versions": len(multi),
               "skipped_entries": skipped}
    return {"format": "chatcodex-catalog-v1", "summary": summary,
            "review_threads": multi, "groups": groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", nargs=2, metavar=("DEVICE", "FILE_OR_DIR"), action="append",
                        required=True, help="One export or a flat exports folder per device.")
    parser.add_argument("--output", type=Path, help="Create a new private JSON index. Default: counts only.")
    args = parser.parse_args()
    try:
        report = catalog(args.source)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        parser.error(f"Cannot verify selected exports ({type(exc).__name__}). Check unique device labels, "
                     "regular non-empty files, and chatcodex inspect for CCT bundles. No index written.")
    if args.output:
        if args.output.suffix.lower() != ".json":
            parser.error("Choose a new .json file for the index.")
        try:
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(report, out, indent=2, sort_keys=True, ensure_ascii=True)
                out.write("\n")
        except FileExistsError:
            parser.error("Index already exists. Choose a new filename.")
        except OSError as exc:
            parser.error(f"Index write failed ({type(exc).__name__}). Do not use a partial output.")
    print(json.dumps(report["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
