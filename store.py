# -*- coding: utf-8 -*-
"""State, diff and sync logic for Meeting Todo Sync.

Pure standard-library module (no host imports). Every mutating function takes
a plain state dict and returns plain data so the logic can be unit-tested
standalone and reused by tools, slash commands and PawApp routes.
"""

from __future__ import annotations

import copy
import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

SCHEMA_VERSION = 1
TZ_CN = timezone(timedelta(hours=8))
FUZZY_THRESHOLD = 0.82

STATUSES = ("open", "done", "cancelled")
PRIORITIES = ("high", "medium", "low", "none")


class StateError(Exception):
    """Domain error with a user-facing message."""


def now_iso() -> str:
    return datetime.now(TZ_CN).replace(microsecond=0).isoformat()


def today_iso() -> str:
    return datetime.now(TZ_CN).date().isoformat()


def new_state() -> dict:
    return {
        "schema": SCHEMA_VERSION,
        "counter": 0,
        "draft_counter": 0,
        "audit_seq": 0,
        "todos": {},
        "meetings": {},
        "drafts": {},
        "audit": [],
    }


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_state(raw) -> dict:
    state = new_state()
    if not isinstance(raw, dict):
        return state
    state["counter"] = _as_int(raw.get("counter"))
    state["draft_counter"] = _as_int(raw.get("draft_counter"))
    state["audit_seq"] = _as_int(raw.get("audit_seq"))
    for key in ("todos", "meetings", "drafts"):
        value = raw.get(key)
        if isinstance(value, dict):
            state[key] = value
    audit = raw.get("audit")
    if isinstance(audit, list):
        state["audit"] = audit[-500:]
    return state


def norm_title(text: str) -> str:
    value = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"[\W_]+", "", value)


def meeting_id_from_title(title: str, meeting_date: str = "") -> str:
    """Derived meeting id: normalised title, plus the meeting date when known.

    The date keeps recurring same-title meetings (e.g. a weekly "产品周会")
    apart, while revisions of one meeting share title and date and therefore
    map to the same id.
    """
    base = norm_title(title or "未命名会议")
    if meeting_date:
        base = f"{base}@{meeting_date}"
    digest = hashlib.sha1(base.encode("utf-8")).hexdigest()[:8]
    return f"m-{digest}"


def derive_meeting_id(title: str, explicit: str | None = None, meeting_date: str = "") -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    return meeting_id_from_title(title, meeting_date)


def resolve_meeting_id(
    state: dict,
    title: str,
    explicit: str | None = None,
    meeting_date: str = "",
) -> str:
    """Explicit id wins; otherwise derive from title + date with a legacy fallback.

    Meetings stored by older versions used the title-only hash. That legacy id
    is reused for the same meeting (same or unknown date) so existing data is
    not duplicated, but a same-title meeting on a different date gets the new
    date-qualified id instead of being merged.
    """
    if explicit and explicit.strip():
        return explicit.strip()
    dated = meeting_id_from_title(title, meeting_date)
    if dated in state["meetings"]:
        return dated
    legacy = meeting_id_from_title(title)
    if legacy in state["meetings"]:
        stored_date = str(state["meetings"][legacy].get("date") or "")
        if not meeting_date or not stored_date or stored_date == meeting_date:
            return legacy
    return dated


def source_hash(notes: str) -> str:
    return hashlib.sha256((notes or "").encode("utf-8")).hexdigest()


def _id_number(value: str, prefix: str) -> int:
    match = re.search(r"(\d+)$", str(value))
    return int(match.group(1)) if match else 0


def normalize_todo_id(raw: str) -> str:
    value = (raw or "").strip().upper().lstrip("#")
    if not value:
        return ""
    match = re.fullmatch(r"T-?(\d+)", value)
    if match:
        return f"T-{int(match.group(1))}"
    match = re.fullmatch(r"(\d+)", value)
    if match:
        return f"T-{int(match.group(1))}"
    return value


def normalize_draft_id(raw: str) -> str:
    value = (raw or "").strip().upper().lstrip("#")
    if not value:
        return ""
    match = re.fullmatch(r"D-?(\d+)", value)
    if match:
        return f"D-{int(match.group(1))}"
    match = re.fullmatch(r"(\d+)", value)
    if match:
        return f"D-{int(match.group(1))}"
    return value


def _clean_due(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise StateError(f"截止日期格式应为 YYYY-MM-DD：{value}") from exc


def _clean_priority(value: str) -> str:
    priority = (value or "").strip().lower()
    if priority not in PRIORITIES:
        raise StateError(f"优先级应为 {', '.join(PRIORITIES)} 之一：{value}")
    return priority


def _clean_status(value: str) -> str:
    status = (value or "").strip().lower()
    if status not in STATUSES:
        raise StateError(f"状态应为 {', '.join(STATUSES)} 之一：{value}")
    return status


def _item_dict(item) -> dict:
    if isinstance(item, dict):
        return {
            "title": str(item.get("title") or "").strip(),
            "owner": str(item.get("owner") or "").strip(),
            "due_date": str(item.get("due_date") or "").strip(),
            "priority": str(item.get("priority") or "none"),
            "status": str(item.get("status") or "open"),
            "quote": str(item.get("quote") or ""),
            "line_no": int(item.get("line_no") or 0),
            "source": str(item.get("source") or "rule"),
        }
    data = item.as_dict()
    data.setdefault("line_no", 0)
    return data


def compute_changes(state: dict, meeting_id: str, items: list) -> dict:
    """Diff extracted items against the todos already stored for a meeting."""
    extracted = [_item_dict(item) for item in items]
    existing = [
        todo
        for todo in state["todos"].values()
        if todo.get("meeting_id") == meeting_id and todo.get("status") != "cancelled"
    ]
    existing.sort(key=lambda todo: _id_number(todo["id"], "T-"))
    # Normalise each stored todo's title/owner once instead of per comparison.
    normalized = {
        todo["id"]: (norm_title(todo.get("title", "")), norm_title(todo.get("owner", "")))
        for todo in existing
    }

    used: set = set()
    changes = {"new": [], "updated": [], "unchanged": [], "missing": []}

    for item in extracted:
        title = item["title"]
        if not title:
            continue
        key = norm_title(title)
        owner_key = norm_title(item["owner"])
        best = None
        best_score = -1.0
        best_keys = ("", "")

        # Exact normalised title: prefer the same owner, then compatible owner.
        for todo in existing:
            todo_id = todo["id"]
            if todo_id in used:
                continue
            todo_title, todo_owner = normalized[todo_id]
            if todo_title != key:
                continue
            if todo_owner and owner_key and todo_owner != owner_key:
                continue
            score = 2.0 + (1.0 if owner_key and todo_owner == owner_key else 0.0)
            if score > best_score:
                best, best_score, best_keys = todo, score, (todo_title, todo_owner)
        if best is None:
            for todo in existing:
                todo_id = todo["id"]
                if todo_id in used:
                    continue
                todo_title, todo_owner = normalized[todo_id]
                if not todo_title:
                    continue
                if todo_owner and owner_key and todo_owner != owner_key:
                    continue
                # SequenceMatcher.ratio() <= 2*min/(min+max); skip impossible matches.
                short_len, long_len = sorted((len(todo_title), len(key)))
                if long_len and (2.0 * short_len) / (short_len + long_len) < FUZZY_THRESHOLD:
                    continue
                sim = 1.0 if todo_title == key else SequenceMatcher(None, todo_title, key).ratio()
                if sim >= FUZZY_THRESHOLD and sim > best_score:
                    best, best_score, best_keys = todo, sim, (todo_title, todo_owner)

        if best is not None:
            used.add(best["id"])
            best_title_key, best_owner_key = best_keys
            diff = {}
            if title and title != best["title"] and key != best_title_key:
                diff["title"] = {"from": best["title"], "to": title}
            if item["owner"] and owner_key != best_owner_key:
                diff["owner"] = {"from": best.get("owner", ""), "to": item["owner"]}
            if item["due_date"] and item["due_date"] != best.get("due_date", ""):
                diff["due_date"] = {"from": best.get("due_date", ""), "to": item["due_date"]}
            if item["priority"] not in ("", "none") and item["priority"] != best.get("priority", "none"):
                diff["priority"] = {"from": best.get("priority", "none"), "to": item["priority"]}
            if item["status"] == "done" and best.get("status") == "open":
                diff["status"] = {"from": "open", "to": "done"}
            if diff:
                changes["updated"].append(
                    {
                        "todo_id": best["id"],
                        "title": title if "title" in diff else best["title"],
                        "changes": diff,
                        "quote": item["quote"],
                    },
                )
            else:
                changes["unchanged"].append({"todo_id": best["id"], "title": best["title"]})
            continue

        changes["new"].append(item)

    for todo in existing:
        if todo["id"] in used:
            continue
        if todo.get("status") != "open":
            continue
        changes["missing"].append({"todo_id": todo["id"], "title": todo["title"]})
    return changes


def has_changes(changes: dict) -> bool:
    return bool(changes.get("new") or changes.get("updated"))


def needs_draft(changes: dict) -> bool:
    """A draft is staged for new/updated items, or when missing items could be cancelled."""
    return bool(changes.get("new") or changes.get("updated") or changes.get("missing"))


def append_audit(state: dict, action: str, **fields) -> dict:
    state["audit_seq"] = int(state.get("audit_seq") or 0) + 1
    entry = {"seq": state["audit_seq"], "at": now_iso(), "action": action}
    entry.update(fields)
    state["audit"].append(entry)
    if len(state["audit"]) > 500:
        state["audit"] = state["audit"][-500:]
    return entry


def latest_pending_draft(state: dict, meeting_id: str | None = None):
    pending = [
        draft
        for draft in state["drafts"].values()
        if draft.get("status") == "pending"
        and (meeting_id is None or draft.get("meeting_id") == meeting_id)
    ]
    if not pending:
        return None
    pending.sort(key=lambda draft: _id_number(draft["id"], "D-"))
    return pending[-1]


def create_draft(
    state: dict,
    *,
    meeting_id: str,
    meeting_title: str,
    meeting_date: str,
    source_hash_value: str,
    items: list,
    changes: dict,
    extractor: str = "rules",
    extraction_notes: list | None = None,
) -> dict:
    state["draft_counter"] = int(state.get("draft_counter") or 0) + 1
    draft_id = f"D-{state['draft_counter']}"
    previous = latest_pending_draft(state, meeting_id)
    if previous is not None:
        previous["status"] = "superseded"
        previous["superseded_by"] = draft_id
    draft = {
        "id": draft_id,
        "meeting_id": meeting_id,
        "meeting_title": meeting_title,
        "meeting_date": meeting_date,
        "source_hash": source_hash_value,
        "extractor": extractor,
        "extraction_notes": list(extraction_notes or []),
        "items": [_item_dict(item) for item in items],
        "changes_preview": changes,
        "status": "pending",
        "created_at": now_iso(),
        "result": None,
    }
    state["drafts"][draft_id] = draft
    return draft


def find_draft(state: dict, draft_id: str | None):
    if draft_id:
        normalized = normalize_draft_id(draft_id)
        return state["drafts"].get(normalized) or state["drafts"].get(draft_id.strip())
    return latest_pending_draft(state)


def discard_draft(state: dict, draft: dict) -> None:
    if draft.get("status") != "pending":
        raise StateError(f"草稿 {draft['id']} 当前状态为 {draft.get('status')}，无法丢弃")
    draft["status"] = "discarded"
    draft["discarded_at"] = now_iso()
    append_audit(
        state,
        "draft_discarded",
        meeting_id=draft.get("meeting_id", ""),
        draft_id=draft["id"],
    )


def apply_draft(state: dict, draft: dict, *, cancel_missing: bool = False) -> dict:
    """Apply a pending draft to ``state`` (mutates state). Returns the result.

    Missing items are kept by default; ``cancel_missing=True`` marks them as
    cancelled instead (the user explicitly confirmed they were dropped).
    """
    status = draft.get("status")
    if status == "applied":
        return draft.get("result") or {}
    if status != "pending":
        raise StateError(f"草稿 {draft['id']} 已失效（{status}），请重新生成预览")

    meeting_id = draft["meeting_id"]
    changes = compute_changes(state, meeting_id, draft.get("items") or [])
    now = now_iso()
    result = {
        "draft_id": draft["id"],
        "meeting_id": meeting_id,
        "meeting_title": draft.get("meeting_title", ""),
        "applied_at": now,
        "new": [],
        "updated": [],
        "cancelled": [],
        "unchanged": changes["unchanged"],
        "missing": [],
    }

    for item in changes["new"]:
        state["counter"] = int(state.get("counter") or 0) + 1
        todo_id = f"T-{state['counter']}"
        status_value = item.get("status") if item.get("status") in ("open", "done") else "open"
        todo = {
            "id": todo_id,
            "title": item["title"],
            "owner": item.get("owner", ""),
            "due_date": item.get("due_date", ""),
            "priority": item.get("priority", "none") if item.get("priority") in PRIORITIES else "none",
            "status": status_value,
            "meeting_id": meeting_id,
            "meeting_title": draft.get("meeting_title", ""),
            "source_quote": item.get("quote", ""),
            "created_at": now,
            "updated_at": now,
            "history": [{"at": now, "event": "created", "draft_id": draft["id"]}],
        }
        state["todos"][todo_id] = todo
        result["new"].append(
            {
                "todo_id": todo_id,
                "title": todo["title"],
                "owner": todo["owner"],
                "due_date": todo["due_date"],
                "priority": todo["priority"],
                "status": todo["status"],
            },
        )

    for update in changes["updated"]:
        todo = state["todos"][update["todo_id"]]
        for field, change in update["changes"].items():
            todo[field] = change["to"]
        todo["updated_at"] = now
        todo.setdefault("history", []).append(
            {
                "at": now,
                "event": "updated",
                "draft_id": draft["id"],
                "changes": copy.deepcopy(update["changes"]),
            },
        )
        result["updated"].append(
            {
                "todo_id": todo["id"],
                "title": todo["title"],
                "changes": update["changes"],
            },
        )

    if cancel_missing:
        for entry in changes["missing"]:
            todo = state["todos"].get(entry["todo_id"])
            if todo is None or todo.get("status") != "open":
                continue
            change = {"status": {"from": "open", "to": "cancelled"}}
            todo["status"] = "cancelled"
            todo["updated_at"] = now
            todo.setdefault("history", []).append(
                {
                    "at": now,
                    "event": "updated",
                    "draft_id": draft["id"],
                    "changes": copy.deepcopy(change),
                    "note": "本次纪要未出现，经确认取消",
                },
            )
            result["cancelled"].append(
                {"todo_id": todo["id"], "title": todo["title"], "changes": change},
            )
    cancelled_ids = {entry["todo_id"] for entry in result["cancelled"]}
    result["missing"] = [
        entry for entry in changes["missing"] if entry["todo_id"] not in cancelled_ids
    ]

    meeting = state["meetings"].setdefault(
        meeting_id,
        {"id": meeting_id, "created_at": now, "revision": 0},
    )
    meeting["title"] = draft.get("meeting_title") or meeting.get("title", "")
    if draft.get("meeting_date"):
        meeting["date"] = draft["meeting_date"]
    meeting["last_source_hash"] = draft.get("source_hash", "")
    meeting["last_synced_at"] = now
    meeting["last_draft_id"] = draft["id"]
    meeting["revision"] = int(meeting.get("revision") or 0) + 1

    append_audit(
        state,
        "sync_applied",
        meeting_id=meeting_id,
        meeting_title=draft.get("meeting_title", ""),
        draft_id=draft["id"],
        new=len(result["new"]),
        updated=len(result["updated"]),
        cancelled=len(result["cancelled"]),
        unchanged=len(result["unchanged"]),
        missing_kept=len(result["missing"]),
    )

    draft["status"] = "applied"
    draft["applied_at"] = now
    draft["result"] = copy.deepcopy(result)
    draft["changes_preview"] = changes
    result["total_open"] = sum(1 for t in state["todos"].values() if t.get("status") == "open")
    draft["result"]["total_open"] = result["total_open"]
    return result


def get_todo(state: dict, raw_id: str) -> dict:
    todo_id = normalize_todo_id(raw_id)
    todo = state["todos"].get(todo_id)
    if todo is None:
        raise StateError(f"未找到待办 {raw_id}")
    return todo


def update_todo(
    state: dict,
    raw_id: str,
    *,
    status: str | None = None,
    due_date: str | None = None,
    priority: str | None = None,
    owner: str | None = None,
    note: str = "",
) -> tuple[dict, dict]:
    todo = get_todo(state, raw_id)
    changes = {}
    if status is not None:
        value = _clean_status(status)
        if value != todo.get("status"):
            changes["status"] = {"from": todo.get("status", "open"), "to": value}
    if due_date is not None:
        value = _clean_due(due_date)
        if value != todo.get("due_date", ""):
            changes["due_date"] = {"from": todo.get("due_date", ""), "to": value}
    if priority is not None:
        value = _clean_priority(priority)
        if value != todo.get("priority", "none"):
            changes["priority"] = {"from": todo.get("priority", "none"), "to": value}
    if owner is not None:
        value = (owner or "").strip()
        if value != todo.get("owner", ""):
            changes["owner"] = {"from": todo.get("owner", ""), "to": value}
    if not changes:
        return todo, {}
    now = now_iso()
    for field, change in changes.items():
        todo[field] = change["to"]
    todo["updated_at"] = now
    todo.setdefault("history", []).append(
        {"at": now, "event": "manual_update", "changes": copy.deepcopy(changes), "note": note},
    )
    append_audit(
        state,
        "todo_updated",
        todo_id=todo["id"],
        title=todo["title"],
        changes=copy.deepcopy(changes),
    )
    return todo, changes


def sort_todos(todos: list) -> list:
    status_order = {"open": 0, "done": 1, "cancelled": 2}

    def key(todo):
        return (
            status_order.get(todo.get("status"), 3),
            todo.get("due_date") or "9999-99-99",
            _id_number(todo.get("id", ""), "T-"),
        )

    return sorted(todos, key=key)


def list_todos(
    state: dict,
    *,
    status: str = "open",
    owner: str = "",
    meeting_id: str = "",
    query: str = "",
    due_before: str = "",
) -> list:
    status_value = (status or "open").strip().lower()
    owner_key = norm_title(owner)
    query_key = norm_title(query)
    cutoff = _clean_due(due_before) if due_before else ""
    result = []
    for todo in state["todos"].values():
        if status_value != "all" and todo.get("status") != status_value:
            continue
        if owner_key and owner_key not in norm_title(todo.get("owner", "")):
            continue
        if meeting_id and todo.get("meeting_id") != meeting_id:
            continue
        if query_key and query_key not in norm_title(todo.get("title", "")):
            continue
        if cutoff and (not todo.get("due_date") or todo["due_date"] > cutoff):
            continue
        result.append(todo)
    return sort_todos(result)


def stats(state: dict, today: str | None = None) -> dict:
    day = today or today_iso()
    soon_limit = (datetime.strptime(day, "%Y-%m-%d").date() + timedelta(days=3)).isoformat()
    counts = {"total": 0, "open": 0, "done": 0, "cancelled": 0, "overdue": 0, "due_soon": 0}
    for todo in state["todos"].values():
        counts["total"] += 1
        status = todo.get("status", "open")
        if status in counts:
            counts[status] += 1
        if status == "open" and todo.get("due_date"):
            if todo["due_date"] < day:
                counts["overdue"] += 1
            elif todo["due_date"] <= soon_limit:
                counts["due_soon"] += 1
    return counts
