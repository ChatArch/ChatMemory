#!/usr/bin/env python3
"""Zero-dependency helper for querying ChatEvent local SQLite / REST API and inspecting triggers."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def resolve_chatarch_home() -> Path:
    raw = os.environ.get("CHATARCH_HOME")
    return Path(raw).expanduser() if (raw and raw.strip()) else (Path.home() / ".chatarch")


def default_db_path() -> Path:
    if os.environ.get("CHATEVENT_DB"):
        return Path(os.environ["CHATEVENT_DB"]).expanduser()
    return resolve_chatarch_home() / "chatevent" / "events.db"


def _load_env_profile_vars() -> dict[str, str]:
    """Best-effort read of key=value lines from ~/.chatarch/envs/ChatEvent/*.env without printing secrets."""
    out: dict[str, str] = {}
    env_dir = resolve_chatarch_home() / "envs" / "ChatEvent"
    if not env_dir.is_dir():
        return out
    for env_file in sorted(env_dir.glob("*.env")):
        try:
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[len("export ") :].strip()
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k and v and k not in out:
                    out[k] = v
        except Exception:
            continue
    return out


def resolve_api_connection(explicit_url: str | None = None) -> tuple[str | None, str | None]:
    profile_vars = _load_env_profile_vars()
    base_url = (
        explicit_url
        or os.environ.get("CHATEVENT_API_URL")
        or profile_vars.get("CHATEVENT_API_URL")
    )
    token = os.environ.get("CHATEVENT_ADMIN_TOKEN") or profile_vars.get("CHATEVENT_ADMIN_TOKEN")
    if not token:
        token_file_raw = (
            os.environ.get("CHATEVENT_ADMIN_TOKEN_FILE")
            or profile_vars.get("CHATEVENT_ADMIN_TOKEN_FILE")
            or str(resolve_chatarch_home() / "chatevent" / "secrets" / "admin-token")
        )
        tpath = Path(token_file_raw).expanduser()
        if tpath.is_file():
            try:
                token = tpath.read_text(encoding="utf-8").strip() or None
            except Exception:
                token = None
    return (base_url.rstrip("/") if base_url else None), token


def _display_api_url(base_url: str | None) -> str | None:
    """Show an API origin without userinfo, query credentials, or fragments."""
    if not base_url:
        return None
    try:
        parts = urllib.parse.urlsplit(base_url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            return "<invalid-url>"
        host = parts.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parts.port}" if parts.port else ""
        return urllib.parse.urlunsplit((parts.scheme, host + port, parts.path, "", ""))
    except ValueError:
        return "<invalid-url>"


def _api_get(base_url: str, path: str, params: dict[str, Any] | None, token: str | None, timeout: float = 15.0) -> Any:
    qs = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
    url = f"{base_url}{path}" + (f"?{qs}" if qs else "")
    headers = {"Accept": "application/json"}
    if token:
        headers["X-ChatEvent-Admin-Token"] = token
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _compact_event_item(item: dict[str, Any]) -> dict[str, Any]:
    raw_event = item.get("event")
    ev: dict[str, Any] = raw_event if isinstance(raw_event, dict) else item
    payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
    actor = ev.get("actor")
    if isinstance(actor, dict):
        actor_value = actor.get("display") or actor.get("id")
    else:
        actor_value = actor
    summary = (
        payload.get("summary")
        or payload.get("title")
        or payload.get("subject")
        or payload.get("content")
        or ""
    )
    if isinstance(summary, str) and len(summary) > 240:
        summary = summary[:237] + "..."
    return {
        "sequence": item.get("sequence"),
        "dedupe_key": item.get("dedupe_key") or f"{ev.get('source')}:{ev.get('id')}",
        "id": ev.get("id"),
        "source": ev.get("source"),
        "kind": ev.get("kind"),
        "occurred_at": ev.get("occurred_at"),
        "actor": actor_value,
        "target": (ev.get("target") or {}).get("id") if isinstance(ev.get("target"), dict) else ev.get("target"),
        "url": ev.get("url"),
        "summary": summary,
        "payload": payload,
    }


def _query_local_sqlite(
    db_path: Path,
    *,
    source: str | None = None,
    kind: str | None = None,
    since_seq: int = 0,
    contains: str | None = None,
    limit: int = 20,
    ascending: bool = False,
) -> list[dict[str, Any]]:
    if not db_path.is_file():
        return []
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        if not {"event_offsets", "events"}.issubset(tables):
            return []
        clauses = ["o.sequence > ?"]
        params: list[Any] = [max(0, int(since_seq))]
        if source:
            clauses.append("e.source = ?")
            params.append(source)
        if kind:
            clauses.append("e.kind = ?")
            params.append(kind)
        if contains:
            clauses.append("e.body LIKE ?")
            params.append(f"%{contains}%")
        order = "ASC" if ascending else "DESC"
        params.append(max(1, min(200, int(limit))))
        sql = f"""
            SELECT o.sequence, e.dedupe_key, e.body, e.first_captured_at, e.last_captured_at, e.seen_count
            FROM event_offsets AS o
            JOIN events AS e ON e.dedupe_key = o.dedupe_key
            WHERE {' AND '.join(clauses)}
            ORDER BY o.sequence {order}
            LIMIT ?
        """
        rows = conn.execute(sql, params).fetchall()
        items = []
        for row in rows:
            items.append(
                _compact_event_item(
                    {
                        "sequence": int(row["sequence"]),
                        "dedupe_key": row["dedupe_key"],
                        "event": json.loads(row["body"]),
                    }
                )
            )
        return items
    finally:
        conn.close()


def _cursor_path(cursor_key: str) -> Path:
    safe = "".join(c if (c.isalnum() or c in "-_") else "-" for c in cursor_key.strip()).strip("-")
    if not safe:
        raise ValueError("cursor_key must not be empty")
    cdir = resolve_chatarch_home() / "chatevent" / "cursors"
    cdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return cdir / f"{safe}.json"


def _save_private_json(path: Path, payload: dict[str, Any]) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def cmd_status(args: argparse.Namespace) -> None:
    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    base_url, token = resolve_api_connection(args.base_url)
    wake_secret = resolve_chatarch_home() / "tokens" / "ChatEvent" / "hermes-wake.secret"

    info: dict[str, Any] = {
        "chatarch_home": str(resolve_chatarch_home()),
        "local_db": str(db_path),
        "local_db_exists": db_path.is_file(),
        "local_events": 0,
        "local_head_sequence": 0,
        "local_triggers": 0,
        "local_producers": 0,
        "hermes_wake_secret_configured": wake_secret.is_file(),
        "remote_api_url": _display_api_url(base_url),
        "remote_token_configured": bool(token),
    }
    if db_path.is_file():
        conn = sqlite3.connect(db_path, timeout=5)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "events" in tables:
                info["local_events"] = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
            if "event_offsets" in tables:
                info["local_head_sequence"] = int(
                    conn.execute("SELECT COALESCE(MAX(sequence), 0) FROM event_offsets").fetchone()[0]
                )
            if "event_triggers" in tables:
                info["local_triggers"] = int(conn.execute("SELECT COUNT(*) FROM event_triggers").fetchone()[0])
            if "event_producers" in tables:
                info["local_producers"] = int(conn.execute("SELECT COUNT(*) FROM event_producers").fetchone()[0])
        finally:
            conn.close()
    print(json.dumps(info, ensure_ascii=False, indent=2))


def cmd_recent(args: argparse.Namespace) -> None:
    if args.api or args.base_url:
        base_url, token = resolve_api_connection(args.base_url)
        if not base_url:
            raise SystemExit("CHATEVENT_API_URL is not configured; pass --base-url or omit --api for local SQLite")
        page = _api_get(
            base_url,
            "/api/query",
            {
                "source": args.source,
                "kind": args.kind,
                "view_id": args.view_id,
                "sort": "desc",
                "limit": args.limit,
            },
            token,
        )
        items = [_compact_event_item(it) for it in (page.get("items") or [])]
        print(json.dumps({"mode": "api", "base_url": _display_api_url(base_url), "count": len(items), "items": items}, ensure_ascii=False, indent=2))
        return

    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    items = _query_local_sqlite(
        db_path,
        source=args.source,
        kind=args.kind,
        since_seq=args.since_seq,
        contains=args.contains,
        limit=args.limit,
        ascending=False,
    )
    print(json.dumps({"mode": "local_sqlite", "db": str(db_path), "count": len(items), "items": items}, ensure_ascii=False, indent=2))


def cmd_poll_cursor(args: argparse.Namespace) -> None:
    cpath = _cursor_path(args.cursor_key)
    state: dict[str, Any] = {}
    if cpath.is_file():
        try:
            state = json.loads(cpath.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    if args.api or args.base_url:
        base_url, token = resolve_api_connection(args.base_url)
        if not base_url:
            raise SystemExit("CHATEVENT_API_URL is not configured")
        cursor = state.get("api_cursor")
        page = _api_get(
            base_url,
            "/api/query",
            {
                "source": args.source,
                "kind": args.kind,
                "view_id": args.view_id,
                "sort": "asc",
                "cursor": cursor,
                "limit": args.limit,
            },
            token,
        )
        raw_items = page.get("items") or []
        next_cursor = page.get("next_cursor") or cursor
        if cursor is None and not args.from_start and raw_items:
            # First run without --from-start: initialize cursor to head without replaying old backlog
            while page.get("has_more") and page.get("next_cursor"):
                page = _api_get(
                    base_url,
                    "/api/query",
                    {"source": args.source, "kind": args.kind, "view_id": args.view_id, "sort": "asc", "cursor": page["next_cursor"], "limit": 200},
                    token,
                )
                next_cursor = page.get("next_cursor") or next_cursor
            _save_private_json(cpath, {"api_cursor": next_cursor, "base_url": base_url})
            print(json.dumps({"initialized_baseline": True, "cursor_file": str(cpath), "count": 0, "items": []}, ensure_ascii=False, indent=2))
            return
        _save_private_json(cpath, {"api_cursor": next_cursor, "base_url": base_url})
        items = [_compact_event_item(it) for it in raw_items]
        print(json.dumps({"initialized_baseline": False, "cursor_file": str(cpath), "count": len(items), "items": items}, ensure_ascii=False, indent=2))
        return

    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    if "last_sequence" not in state and not args.from_start:
        head = 0
        if db_path.is_file():
            conn = sqlite3.connect(db_path, timeout=5)
            try:
                head = int(conn.execute("SELECT COALESCE(MAX(sequence), 0) FROM event_offsets").fetchone()[0])
            except Exception:
                head = 0
            finally:
                conn.close()
        _save_private_json(cpath, {"last_sequence": head, "db": str(db_path)})
        print(json.dumps({"initialized_baseline": True, "cursor_file": str(cpath), "last_sequence": head, "count": 0, "items": []}, ensure_ascii=False, indent=2))
        return

    since_seq = int(state.get("last_sequence") or 0)
    items = _query_local_sqlite(
        db_path,
        source=args.source,
        kind=args.kind,
        since_seq=since_seq,
        contains=args.contains,
        limit=args.limit,
        ascending=True,
    )
    new_seq = max([since_seq, *[int(it["sequence"]) for it in items if it.get("sequence") is not None]])
    _save_private_json(cpath, {"last_sequence": new_seq, "db": str(db_path)})
    print(json.dumps({"initialized_baseline": False, "cursor_file": str(cpath), "last_sequence": new_seq, "count": len(items), "items": items}, ensure_ascii=False, indent=2))


def cmd_views(args: argparse.Namespace) -> None:
    if args.api or args.base_url:
        base_url, token = resolve_api_connection(args.base_url)
        if not base_url:
            raise SystemExit("CHATEVENT_API_URL is not configured")
        print(json.dumps(_api_get(base_url, "/api/views", None, token), ensure_ascii=False, indent=2))
        return
    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    if not db_path.is_file():
        print(json.dumps({"items": [], "count": 0}))
        return
    conn = sqlite3.connect(db_path, timeout=5)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "saved_views" not in tables:
            print(json.dumps({"items": [], "count": 0}))
            return
        rows = conn.execute("SELECT body FROM saved_views ORDER BY name ASC").fetchall()
        views = [json.loads(r[0]) for r in rows]
        print(json.dumps({"items": views, "count": len(views)}, ensure_ascii=False, indent=2))
    finally:
        conn.close()


def cmd_triggers(args: argparse.Namespace) -> None:
    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    if not db_path.is_file():
        print(json.dumps({"items": [], "count": 0}))
        return
    conn = sqlite3.connect(db_path, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "event_triggers" not in tables:
            print(json.dumps({"items": [], "count": 0}))
            return
        prods = {}
        if "event_producers" in tables:
            for r in conn.execute("SELECT id, body FROM event_producers").fetchall():
                prods[r["id"]] = json.loads(r["body"])
        items = []
        for r in conn.execute("SELECT body FROM event_triggers ORDER BY id ASC").fetchall():
            trig = json.loads(r["body"])
            items.append({"trigger": trig, "producer": prods.get(trig.get("producer_id"))})
        print(json.dumps({"items": items, "count": len(items)}, ensure_ascii=False, indent=2))
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ChatEvent operational helper for Hermes skills")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Inspect local DB, triggers, and remote API readiness")
    p_st.add_argument("--db", default=None)
    p_st.add_argument("--base-url", default=None)
    p_st.set_defaults(func=cmd_status)

    p_rc = sub.add_parser("recent", help="Fetch latest normalized events")
    p_rc.add_argument("--db", default=None)
    p_rc.add_argument("--api", action="store_true", help="Query remote CHATEVENT_API_URL")
    p_rc.add_argument("--base-url", default=None)
    p_rc.add_argument("--source", default=None)
    p_rc.add_argument("--kind", default=None)
    p_rc.add_argument("--view-id", default=None)
    p_rc.add_argument("--since-seq", type=int, default=0)
    p_rc.add_argument("--contains", default=None)
    p_rc.add_argument("--limit", type=int, default=20)
    p_rc.set_defaults(func=cmd_recent)

    p_pc = sub.add_parser("poll-cursor", help="Fetch only unseen events using a persistent named cursor")
    p_pc.add_argument("--cursor-key", required=True)
    p_pc.add_argument("--db", default=None)
    p_pc.add_argument("--api", action="store_true")
    p_pc.add_argument("--base-url", default=None)
    p_pc.add_argument("--source", default=None)
    p_pc.add_argument("--kind", default=None)
    p_pc.add_argument("--view-id", default=None)
    p_pc.add_argument("--contains", default=None)
    p_pc.add_argument("--limit", type=int, default=50)
    p_pc.add_argument("--from-start", action="store_true")
    p_pc.set_defaults(func=cmd_poll_cursor)

    p_vw = sub.add_parser("views", help="List SavedViews")
    p_vw.add_argument("--db", default=None)
    p_vw.add_argument("--api", action="store_true")
    p_vw.add_argument("--base-url", default=None)
    p_vw.set_defaults(func=cmd_views)

    p_tg = sub.add_parser("triggers", help="List registered ChatEvent triggers and producers")
    p_tg.add_argument("--db", default=None)
    p_tg.set_defaults(func=cmd_triggers)
    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    ns = parser.parse_args(argv)
    ns.func(ns)


if __name__ == "__main__":
    main()
