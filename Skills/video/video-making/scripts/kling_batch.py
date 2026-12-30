#!/usr/bin/env python3
"""Batch personal Kling 4.5 shots. Offline unless checking, submitting or collecting."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

MODEL = "kling-video-v4_5_preview"
ENV = dict(os.environ, KLING_NONINTERACTIVE="1")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,255}")
TAKE = re.compile(r"[\w][\w-]{0,63}")


def require(ok, why):
    if not ok:
        raise SystemExit(why)


def unique(items):
    require(len(items) == len(dict(items)), "Duplicate JSON field")
    return dict(items)


def read(path):
    require(not path.is_symlink(), "Use a real file for the plan and ledger")
    doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(isinstance(doc, dict), "Expected a JSON object")
    return doc


def write(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def run(args, timeout, allow_partial=False):
    # Neither raw streams nor signed media URLs belong in the batch report.
    p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, timeout=timeout)
    doc = json.loads(p.stdout)
    require(isinstance(doc, dict), "Invalid response")
    if allow_partial:
        return doc
    if args[1] in ("text_to_video", "image_to_video") and p.returncode == 3 and doc.get("submissionStatus") == "submitted":
        return dict(doc["body"], stop_after_receipt=True)
    require(p.returncode == 0, f"{args[0]} {args[1]} failed (exit {p.returncode})")
    require(doc.get("ok", True) is True, "Official command failed")
    body = doc.get("body", doc)
    require(isinstance(body, dict), "Invalid response body")
    return body


def digest(data):
    return hashlib.sha256(data).hexdigest()


def image(path):
    require(path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"},
            "Expected a local image")
    desc = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,codec_name", "-of", "json", str(path)], 12)
    stream, = desc["streams"]
    w, h = stream["width"], stream["height"]
    require(stream["codec_name"] in {"png", "mjpeg", "webp"} and min(w, h) >= 300
            and .4 <= w / h <= 2.5, "Invalid image codec, aspect ratio or short edge")
    return digest(path.read_bytes())


def prepare(parent, obj):
    require(isinstance(obj, dict) and set(obj) <= {"prompt", "first", "last", "model", "seconds", "resolution"},
            "Unknown take fields")
    sec, res = obj["seconds"], obj.get("resolution", "480p")
    require(type(sec) is int and 3 <= sec <= 45 and res in ("480p", "1080p"), "Invalid seconds or resolution")
    require(obj.get("model", MODEL) == MODEL, "This runner targets Kling 4.5 Preview")
    require("last" not in obj or "first" in obj, "Last frame requires a first frame")
    prompt_path = (parent / obj["prompt"]).resolve(strict=True)
    require(prompt_path.is_file(), "Expected a prompt file")
    prompt = prompt_path.read_text(encoding="utf-8-sig").strip()
    require(prompt and not prompt.startswith("-") and "\0" not in prompt, "Invalid prompt")
    tool = "image_to_video" if "first" in obj else "text_to_video"
    opts = dict(duration=str(sec), resolution=res, imageCount="1")
    args = ["kling", tool, "--quiet", "--model", MODEL, "--prompt", prompt]
    for name, val in opts.items():
        args.extend(["--" + name, val])
    frames = {}
    for name, flag in (("first", "--image"), ("last", "--tailImage")):
        if name in obj:
            path = (parent / obj[name]).resolve(strict=True)
            frames["first_image" if name == "first" else "tail_image"] = image(path)
            args.extend([flag, str(path)])
    payload = dict(tool=tool, model=MODEL, options=opts, frames=frames, prompt_sha256=digest(prompt.encode()))
    payload["sha256"] = digest(json.dumps(payload, sort_keys=True).encode())
    return args, payload


def preflight(jobs):
    account = run(["kling", "account", "--quiet"], 30)
    who = run(["kling", "who_am_i", "--quiet"], 30)
    uid = account.get("userId")
    identity = who.get("user", {}).get("userId", who.get("userId"))
    require(type(uid) in (str, int) and str(uid) and identity is not None and str(identity) == str(uid)
            and str(who.get("userId", uid)) == str(uid),
            "Missing or conflicting account identity")
    tag = digest(str(uid).encode())[:12]
    balance = account.get("availableRemainCredits")
    require(str(balance).isascii() and str(balance).isdecimal(), "Cannot verify available personal credits")
    for _, job in jobs.values():
        bucket = who["availableModels"][job["tool"]]
        items = bucket["models"] if isinstance(bucket, dict) else bucket
        model = next((m for m in items if m["model"] == MODEL), None)
        require(model, f"{MODEL} unavailable for {job['tool']}")
        fields = {a["name"]: a for a in model["arguments"]}
        for key, value in job["options"].items():
            require(key in fields and value in map(str, fields[key]["allowedValues"]),
                    f"Unsupported {key}={value}")
        inputs = {i["name"]: i for i in model.get("inputs", [])}
        require(job["frames"].keys() <= inputs.keys() and all(
            not v.get("required") or k in job["frames"] for k, v in inputs.items()), "Unsupported frame slots")
    emit(dict(account_tag=tag, available_credits=int(balance), verified=list(jobs), submitted=False))
    return tag, int(balance)


def register(work, state, name, job, gid):
    require(isinstance(gid, str) and ID.fullmatch(gid), "Expected the official generationId")
    require(not any(e.get("id") == gid for e in state.values()), "Duplicate generationId")
    state[name] = dict(job, status="registered", id=gid)
    write(work / "requests.json", state)
    write(work / "shots.json", {k: v["id"] for k, v in state.items() if "id" in v})
    emit(dict(take=name, status="registered", credits=job.get("credits")))


def dispatch(a, jobs, state):
    new = {}
    for name, pair in jobs.items():
        if name in state:
            old = state[name]
            require(old["sha256"] == pair[1]["sha256"], f"{name}: inputs changed, use a new take")
            if "id" in old:
                require(not a.import_id or old["id"] == a.import_id[1], "ID conflicts with receipt")
                emit(dict(take=name, status="already_registered"))
                continue
            require(a.import_id, f"{name}: unresolved submission, reconcile first")
        new[name] = pair
    if not new:
        return
    if a.import_id:
        name, gid = a.import_id
        register(a.work, state, name, state.get(name, new[name][1]), gid)
        return
    require(not any(v.get("status") == "uncertain" for v in state.values()),
            "Unresolved submission in this batch. Reconcile before dispatching more shots.")
    require(not any(os.path.lexists(a.work / "takes" / k) for k in new),
            "Existing output without a receipt. Reconcile the original task first.")
    tag, available = preflight(new)
    require(a.account_tag == tag, "Verify the account with --check, then pass --account-tag")
    require(all(row.get("account_tag", tag) == tag for row in state.values()), "Different account in this batch")
    require(available > 0, "No available personal credits")
    require(shutil.which("chatvideo") and shutil.which("ffmpeg"), "Install the collector and ffmpeg before dispatch")
    for name, (cmd, job) in new.items():
        require(prepare(a.plan.parent, a.rows[name])[1] == job, f"{name}: inputs changed after check")
        state[name] = dict(job, status="uncertain", account_tag=tag)
        write(a.work / "requests.json", state)  # Exit/timeout after this line cannot silently resubmit.
        try:
            reply = run(cmd, 240)
            gid = reply.get("generationId", reply.get("generation_id"))
            details = dict(job, account_tag=tag)
            cost = reply.get("creditsConsumed", reply.get("credits_consumed"))
            if type(cost) in (float, int):
                details["credits"] = cost
            register(a.work, state, name, details, gid)
        except (Exception, SystemExit, KeyboardInterrupt):
            raise SystemExit(f"{name}: check the original result and receipt, never auto-resubmit") from None
        if reply.get("stop_after_receipt"):
            raise SystemExit(f"{name}: provider reported submitted with a warning. ID saved. Use --collect.")


def collect(a, ids):
    require(ids, "No generationId to collect")
    deadline = time.monotonic() + (a.poll or 0)
    pending = dict(ids)
    summary = a.work / "collection.json"
    result = read(summary) if summary.exists() else {}
    gap = 10
    # One pass over outstanding IDs. Never wait poll seconds for each individual clip.
    while pending:
        command = ["chatvideo", "kling", "collect", "--out", str(a.work / "takes"), "--poll", "0"]
        if not a.allow_standard:
            command.append("--no-watermark")
        command.extend(f"{key}={value}" for key, value in pending.items())
        try:
            shots = run(command, 190 * len(pending) + 15, allow_partial=True)["shots"]
        except (ValueError, KeyError, OSError, subprocess.TimeoutExpired):
            raise SystemExit("Collection interrupted. Resume with --collect only.") from None
        require(set(shots) == set(pending), "Unexpected set of collection receipts")
        result.update(shots)
        write(summary, result)
        emit({"collection": {k: row["status"] for k, row in shots.items()}})
        pending = {k: ids[k] for k, row in shots.items() if row["status"] in ("pending", "timeout")}
        left = deadline - time.monotonic()
        if not pending or left <= 0:
            break
        time.sleep(min(gap, left))
        gap = min(60, gap * 2)
    require(all(result[k]["status"] in ("cached", "saved") for k in ids),
            "Some takes are incomplete. Inspect collection.json and resume with --collect.")


def read_ledger(work):
    ledger, mapping = work / "requests.json", work / "shots.json"
    state = read(ledger) if ledger.exists() else {}
    ids = {}
    for name, row in state.items():
        require(TAKE.fullmatch(name) and isinstance(row, dict), "Invalid ledger")
        if row.get("status") == "registered":
            gid = row["id"]
            require(ID.fullmatch(gid) and gid not in ids.values(), "Invalid or duplicate receipt")
            ids[name] = gid
        else:
            require(row.get("status") == "uncertain" and "id" not in row, "Invalid receipt")
    previous = read(mapping) if mapping.exists() else {}
    require(all(k in ids and ids[k] == v for k, v in previous.items()), "Do not overwrite a conflicting ID map")
    if ids != previous:  # Process stopped between the two atomic writes.
        write(mapping, ids)
    return state, ids


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("plan", type=Path, help="JSON take map, not read by --collect")
    p.add_argument("--work", type=Path, required=True, help="Reuse this private batch directory for every retry")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Check account and model only, no upload")
    mode.add_argument("--submit", nargs="+", metavar="TAKE", help="Spend personal credits on these takes only")
    mode.add_argument("--import-id", nargs=2, metavar=("TAKE", "ID"), help="Reconcile a known generationId offline")
    mode.add_argument("--collect", action="store_true", help="Download known tasks, never generate")
    p.add_argument("--account-tag", help="Account tag returned by --check, required for submission")
    p.add_argument("--poll", type=int, help="Collect after submission or wait between collection passes, 0–3600 seconds")
    p.add_argument("--allow-standard", action="store_true", help="Accept regular downloads instead of requiring watermark-free")
    a = p.parse_args()
    require(a.poll is None or (0 <= a.poll <= 3600 and (a.collect or a.submit)), "Use --poll with --submit or --collect")
    require(not a.work.is_symlink(), "Work directory cannot be a symlink")
    if not a.collect:
        a.rows = read(a.plan)
        require(a.rows and all(TAKE.fullmatch(k) for k in a.rows)
                and len(set(k.casefold() for k in a.rows)) == len(a.rows), "Invalid or duplicate take names")
        names = a.submit or ([a.import_id[0]] if a.import_id else list(a.rows))
        require(len(set(names)) == len(names) and set(names) <= a.rows.keys(), "Unknown or duplicate take")
        jobs = {k: prepare(a.plan.parent, a.rows[k]) for k in names}
        if not (a.submit or a.import_id):
            for k, (_, job) in jobs.items():
                emit(dict(take=k, **job, submitted=False))
            if a.check:
                preflight(jobs)
            return
    else:
        require((a.work / "requests.json").is_file(), "Reuse the original working directory")
    a.work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (a.work / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state, ids = read_ledger(a.work)
        if not a.collect:
            require(len({k.casefold() for k in set(state) | set(jobs)}) == len(set(state) | set(jobs)),
                    "Inconsistent take name casing")
            dispatch(a, jobs, state)
            state, ids = read_ledger(a.work)
            if a.poll is None:
                return
            ids = {k: ids[k] for k in names}
    with (a.work / ".collect.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        collect(a, ids)
    require(not any(v["status"] == "uncertain" for v in state.values()),
            "Confirmed tasks collected. Resolve remaining uncertain receipts before further submission.")


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        raise SystemExit("Batch is busy. Check its receipts.") from None
    except (KeyError, TypeError, ValueError, AttributeError, OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"{type(exc).__name__}: verify plan, local files, official CLI and receipts.") from None
