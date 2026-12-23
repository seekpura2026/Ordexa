#!/usr/bin/env python3
"""Append-only execution journal with a replayable state head.

The journal is additive evidence, not a replacement for state/STATE.json.
Every accepted execution command appends one immutable event. Existing events
are never edited; corrections are new events. The journal head is bound into
state/RUN.json or EXECUTION/STATE.json when those projections support it.

Usage:
  python3 -I execution_journal.py append --root . --type TASK_BEGIN \
      --task T1 --start S1 --actor host --run-id RUN-1 --payload '{"x":1}'
  python3 -I execution_journal.py verify --root .
  python3 -I execution_journal.py replay --root .
  python3 -I execution_journal.py recover --root .
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

JOURNAL = "EXECUTION/JOURNAL.jsonl"
STATE_CANDIDATES = ("state/RUN.json", "EXECUTION/STATE.json")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def event_digest(event: dict) -> str:
    return sha_text(canonical({k: v for k, v in event.items() if k != "event_digest"}))


def path(root: Path) -> Path:
    return Path(root) / JOURNAL


def read_bytes(root: Path) -> bytes:
    p = path(root)
    return p.read_bytes() if p.is_file() else b""


def tail_state(root: Path) -> str:
    """CLEAN, MISSING_NEWLINE (complete JSON tail), or TORN (partial tail)."""
    raw = read_bytes(root)
    if not raw or raw.endswith(b"\n"):
        return "CLEAN"
    try:
        json.loads(raw.splitlines()[-1])
    except Exception:
        return "TORN"
    return "MISSING_NEWLINE"


def read_events(root: Path, strict: bool = True) -> list[dict]:
    raw = read_bytes(root)
    if not raw:
        return []
    lines = raw.splitlines(keepends=True)
    out: list[dict] = []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("event is not an object")
        except (ValueError, UnicodeError) as exc:
            torn_tail = i == len(lines) - 1 and not line.endswith(b"\n")
            if strict and not torn_tail:
                raise ValueError(f"journal line {i + 1} is corrupt: {exc}") from exc
            if torn_tail:
                break
            raise
        out.append(event)
    return out


def sync_state_head(root: Path) -> bool:
    """Write the journal head/seq into the existing mutable state projection."""
    events = read_events(root)
    head = str(events[-1].get("event_digest") or "") if events else ""
    seq = len(events)
    for rel in STATE_CANDIDATES:
        p = Path(root) / rel
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:
            return False
        if not isinstance(doc, dict):
            return False
        doc["journal_head"] = head
        doc["journal_seq"] = seq
        tmp = p.with_name(p.name + ".journal-tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, p)
        return True
    return False


def state_head(root: Path) -> tuple[str, int]:
    for rel in STATE_CANDIDATES:
        p = Path(root) / rel
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if isinstance(doc, dict) and (doc.get("journal_head") or doc.get("journal_seq")):
            return str(doc.get("journal_head") or ""), int(doc.get("journal_seq") or 0)
    return "", 0


def append(root: Path, event_type: str, *, task_id: str = "", start_id: str = "",
           actor: str = "host", run_id: str = "", candidate: str = "",
           commit: str = "", payload: dict | None = None) -> dict:
    root = Path(root)
    tail = tail_state(root)
    if tail == "TORN":
        raise ValueError("journal has a torn tail; run recover before appending")
    if tail == "MISSING_NEWLINE":
        with path(root).open("ab") as fh:
            fh.write(b"\n")
    existing = verify(root)
    if existing:
        raise ValueError("journal is invalid: " + "; ".join(existing[:5]))
    events = read_events(root)
    last = events[-1] if events else {}
    seq = int(last.get("seq") or 0) + 1
    event = {
        "schema_version": "1.0",
        "event_id": "EVT-" + uuid.uuid4().hex,
        "seq": seq,
        "at": now(),
        "type": str(event_type),
        "task_id": str(task_id or ""),
        "start_id": str(start_id or ""),
        "actor": str(actor or ""),
        "run_id": str(run_id or ""),
        "candidate": str(candidate or ""),
        "commit": str(commit or ""),
        "payload": payload or {},
        "prev_event_digest": str(last.get("event_digest") or ""),
    }
    event["payload_digest"] = sha_text(canonical(event["payload"]))
    event["event_digest"] = event_digest(event)
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(canonical(event) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    sync_state_head(root)
    return event


def verify(root: Path) -> list[str]:
    root = Path(root)
    errors: list[str] = []
    try:
        events = read_events(root)
    except ValueError as exc:
        return [str(exc)]
    if tail_state(root) == "TORN":
        errors.append("journal has a torn tail; run recover")
    seen: set[str] = set()
    prev = ""
    expected_seq = 1
    for event in events:
        eid = str(event.get("event_id") or "")
        if not eid or eid in seen:
            errors.append(f"duplicate or missing event_id at seq {event.get('seq')}")
        seen.add(eid)
        if int(event.get("seq") or 0) != expected_seq:
            errors.append(f"non-contiguous seq {event.get('seq')} (expected {expected_seq})")
        expected_seq += 1
        if str(event.get("prev_event_digest") or "") != prev:
            errors.append(f"broken hash chain at seq {event.get('seq')}")
        if str(event.get("event_digest") or "") != event_digest(event):
            errors.append(f"event digest mismatch at seq {event.get('seq')}")
        if str(event.get("payload_digest") or "") != sha_text(canonical(event.get("payload") or {})):
            errors.append(f"payload digest mismatch at seq {event.get('seq')}")
        prev = str(event.get("event_digest") or "")
    head, seq = state_head(root)
    if events:
        if head and head != prev:
            errors.append("state journal_head differs from journal head")
        if seq and seq != len(events):
            errors.append("state journal_seq differs from journal length")
    elif head or seq:
        errors.append("state has journal head but journal is empty")
    return errors


def replay(root: Path) -> dict:
    """Project task/start statuses from events; never writes state."""
    out: dict = {"events": 0, "tasks": {}, "starts": {}, "last": {}}
    for event in read_events(root):
        out["events"] += 1
        typ = str(event.get("type") or "")
        tid = str(event.get("task_id") or "")
        sid = str(event.get("start_id") or "")
        if tid:
            out["tasks"].setdefault(tid, {"status": "TODO", "events": 0})
            out["tasks"][tid]["events"] += 1
            if typ == "TASK_BEGIN":
                out["tasks"][tid]["status"] = "IN_PROGRESS"
            elif typ == "TASK_DONE":
                out["tasks"][tid]["status"] = "DONE"
            elif typ == "ABORT":
                out["tasks"][tid]["status"] = "ABORTED"
        if sid:
            out["starts"].setdefault(sid, {"status": "PLANNED", "events": 0})
            out["starts"][sid]["events"] += 1
            if typ == "START_CLOSE":
                out["starts"][sid]["status"] = "CLOSED"
        out["last"] = event
    return out


def recover(root: Path) -> dict:
    """Preserve a torn tail, then restore the valid prefix. Never repairs corrupt middle lines."""
    root = Path(root)
    p = path(root)
    raw = p.read_bytes() if p.is_file() else b""
    if not raw:
        return {"status": "EMPTY", "recovered": 0}
    lines = raw.splitlines(keepends=True)
    if lines and not lines[-1].endswith(b"\n"):
        backup = p.parent / f"journal-recovery-{uuid.uuid4().hex}.jsonl"
        backup.write_bytes(raw)
        try:
            json.loads(lines[-1])
        except Exception:
            p.write_bytes(b"".join(lines[:-1]))
            sync_state_head(root)
            return {"status": "RECOVERED", "backup": str(backup), "recovered": len(lines) - 1}
        p.write_bytes(raw + b"\n")
        sync_state_head(root)
        return {"status": "RECOVERED", "backup": str(backup), "recovered": len(lines)}
    errors = verify(root)
    return {"status": "OK" if not errors else "CORRUPT", "errors": errors}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["append", "verify", "replay", "recover"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--type", default="")
    ap.add_argument("--task", default="")
    ap.add_argument("--start", default="")
    ap.add_argument("--actor", default="host")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--candidate", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--payload", default="{}")
    args = ap.parse_args()
    root = Path(args.root)
    if args.command == "append":
        if not args.type:
            print(json.dumps({"result": "ERROR", "errors": ["--type required"]}))
            return 1
        try:
            payload = json.loads(args.payload or "{}")
        except Exception as exc:
            print(json.dumps({"result": "ERROR", "errors": [str(exc)]}))
            return 1
        event = append(root, args.type, task_id=args.task, start_id=args.start,
                       actor=args.actor, run_id=args.run_id, candidate=args.candidate,
                       commit=args.commit, payload=payload)
        print(json.dumps({"result": "APPENDED", "event": event}, ensure_ascii=False))
        return 0
    if args.command == "verify":
        errors = verify(root)
        print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors}, ensure_ascii=False))
        return 0 if not errors else 1
    if args.command == "replay":
        print(json.dumps(replay(root), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(recover(root), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
