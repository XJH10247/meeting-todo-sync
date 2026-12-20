# -*- coding: utf-8 -*-
"""Report and export rendering for Meeting Todo Sync (standard library only)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import date, datetime, timedelta, timezone

PRIORITY_LABELS = {"high": "高", "medium": "中", "low": "低", "none": ""}
STATUS_LABELS = {"open": "待处理", "done": "已完成", "cancelled": "已取消"}
FIELD_LABELS = {
    "title": "标题",
    "owner": "负责人",
    "due_date": "截止",
    "priority": "优先级",
    "status": "状态",
}
AUDIT_LABELS = {
    "sync_applied": "同步写入",
    "todo_updated": "更新待办",
    "draft_discarded": "丢弃草稿",
}


def priority_label(value: str) -> str:
    return PRIORITY_LABELS.get(value or "none", "")


def status_label(value: str) -> str:
    return STATUS_LABELS.get(value or "open", value or "")


def format_field_value(field: str, value) -> str:
    if field == "priority":
        return priority_label(str(value)) or "无"
    if field == "status":
        return status_label(str(value))
    if field == "due_date":
        return str(value) if value else "未设置"
    if field == "owner":
        return str(value) if value else "未指派"
    return str(value if value is not None else "")


def todo_line(todo: dict, today: str | None = None, *, with_quote: bool = False) -> str:
    status = todo.get("status", "open")
    box = "[x]" if status == "done" else "[ ]"
    title = todo["title"]
    if status == "cancelled":
        box = "[-]"
    meta = []
    if todo.get("owner"):
        meta.append(todo["owner"])
    due = todo.get("due_date") or ""
    if due:
        overdue = status == "open" and today and due < today
        meta.append(f"截止 {due}" + ("，已逾期" if overdue else ""))
    label = priority_label(todo.get("priority", "none"))
    if label:
        meta.append(f"{label}优先级")
    if todo.get("meeting_title"):
        meta.append(todo["meeting_title"])
    suffix = f"（{' · '.join(meta)}）" if meta else ""
    line = f"- {box} **{todo['id']}** {title}{suffix}"
    if with_quote and todo.get("source_quote"):
        line += f"\n  - 纪要原文：{todo['source_quote']}"
    return line


def _group_by_owner(todos: list) -> list:
    groups: dict = {}
    for todo in todos:
        owner = todo.get("owner") or "未指派"
        groups.setdefault(owner, []).append(todo)
    owners = sorted(groups, key=lambda name: (name == "未指派", name))
    return [(owner, groups[owner]) for owner in owners]


# ---------------------------------------------------------------------------
# Preview / confirm reports
# ---------------------------------------------------------------------------


def _item_line(item: dict) -> str:
    meta = []
    if item.get("owner"):
        meta.append(f"负责人：{item['owner']}")
    if item.get("due_date"):
        meta.append(f"截止：{item['due_date']}")
    label = priority_label(item.get("priority", "none"))
    if label:
        meta.append(f"优先级：{label}")
    if item.get("status") == "done":
        meta.append("纪要中已标记完成")
    suffix = "（" + "；".join(meta) + "）" if meta else ""
    line = f"「{item['title']}」{suffix}"
    if item.get("quote"):
        line += f"\n   原文：{item['quote']}"
    return line


def _change_lines(update: dict) -> list:
    lines = []
    for field, change in (update.get("changes") or {}).items():
        label = FIELD_LABELS.get(field, field)
        lines.append(
            f"- {label}：{format_field_value(field, change.get('from'))} → "
            f"{format_field_value(field, change.get('to'))}",
        )
    return lines


def render_preview_report(
    meeting_title: str,
    meeting_id: str,
    base_date: str,
    extractor: str,
    item_count: int,
    changes: dict,
    draft_id: str | None,
    *,
    duplicate_revision: bool = False,
    notes: list | None = None,
) -> str:
    lines = [f"## 待办同步预览 · {meeting_title or '未命名会议'}"]
    source_label = "规则解析" if extractor == "rules" else "模型解析" if extractor == "model" else "规则 + 模型"
    lines.append(f"- 会议 ID：{meeting_id}｜基准日期：{base_date}｜解析方式：{source_label}")
    lines.append(f"- 识别到 {item_count} 条待办")
    if duplicate_revision:
        lines.append("- 这份纪要的内容与上次已同步版本一致，无需重复导入")
    for note in notes or []:
        lines.append(f"- 提示：{note}")
    lines.append("")

    new_items = changes.get("new") or []
    updated = changes.get("updated") or []
    unchanged = changes.get("unchanged") or []
    missing = changes.get("missing") or []

    if new_items:
        lines.append(f"### 新增（{len(new_items)}）")
        for index, item in enumerate(new_items, 1):
            lines.append(f"{index}. {_item_line(item)}")
        lines.append("")
    if updated:
        lines.append(f"### 更新（{len(updated)}）")
        for update in updated:
            lines.append(f"- {update['todo_id']}「{update['title']}」")
            lines.extend("  " + line for line in _change_lines(update))
        lines.append("")
    if unchanged:
        lines.append(f"### 无变化（{len(unchanged)}）")
        for entry in unchanged:
            lines.append(f"- {entry['todo_id']}「{entry['title']}」")
        lines.append("")
    if missing:
        lines.append(f"### 本次纪要未出现（默认保留，可确认取消）（{len(missing)}）")
        for entry in missing:
            lines.append(f"- {entry['todo_id']}「{entry['title']}」")
        lines.append(
            "如确认这些待办已被取消：确认草稿时传入 cancel_missing=true"
            "（控制台勾选「同时取消本次纪要中未出现的待办」，或 `/todos confirm --cancel-missing`）"
            "即可将它们标记为已取消；不传则保留原任务。",
        )
        lines.append("")

    if draft_id:
        lines.append(
            f"草稿 {draft_id} 已生成，**尚未写入待办库**。"
            "请先向用户展示以上差异，用户确认后再调用 meeting_todo_confirm"
            f"（draft_id: {draft_id}）完成同步；如需放弃可让用户忽略该草稿。",
        )
    else:
        lines.append("与现有待办比对后没有需要写入的变更，未生成草稿，也没有修改任何数据。")
    return "\n".join(lines)


def render_confirm_report(result: dict, *, repeated: bool = False) -> str:
    lines = [f"## 待办同步完成 · {result.get('meeting_title') or result.get('meeting_id', '')}"]
    if repeated:
        lines.append(f"- 草稿 {result.get('draft_id', '')} 此前已确认同步，本次未重复写入")
    new_items = result.get("new") or []
    updated = result.get("updated") or []
    cancelled = result.get("cancelled") or []
    unchanged = result.get("unchanged") or []
    missing = result.get("missing") or []
    summary = [f"新增 {len(new_items)} 条", f"更新 {len(updated)} 条"]
    if cancelled:
        summary.append(f"取消 {len(cancelled)} 条")
    summary += [f"无变化 {len(unchanged)} 条", f"未出现保留 {len(missing)} 条"]
    lines.append("- " + "｜".join(summary))

    if new_items:
        lines.append("")
        lines.append("### 新增待办")
        for item in new_items:
            meta = [f"负责人：{item.get('owner') or '未指派'}"]
            meta.append(f"截止：{item.get('due_date') or '未设置'}")
            label = priority_label(item.get("priority", "none"))
            if label:
                meta.append(f"优先级：{label}")
            if item.get("status") == "done":
                meta.append("已完成")
            lines.append(f"- **{item['todo_id']}**「{item['title']}」（{'；'.join(meta)}）")
    if updated:
        lines.append("")
        lines.append("### 更新待办")
        for update in updated:
            lines.append(f"- {update['todo_id']}「{update['title']}」")
            lines.extend("  " + line for line in _change_lines(update))
    if cancelled:
        lines.append("")
        lines.append("### 已取消的待办（本次纪要未出现，经确认取消）")
        for entry in cancelled:
            lines.append(f"- {entry['todo_id']}「{entry['title']}」")
    if missing:
        lines.append("")
        lines.append("### 保留的历史待办（本次纪要未出现）")
        for entry in missing:
            lines.append(f"- {entry['todo_id']}「{entry['title']}」")
    total_open = result.get("total_open")
    if total_open is not None:
        lines.append("")
        lines.append(f"当前待处理待办共 {total_open} 条。")
    return "\n".join(lines)


def render_list_report(
    todos: list,
    *,
    heading: str = "待办清单",
    today: str | None = None,
    with_quote: bool = False,
) -> str:
    if not todos:
        return f"## {heading}\n\n暂无符合条件的待办。"
    lines = [f"## {heading}（共 {len(todos)} 条）"]
    opened = sum(1 for t in todos if t.get("status") == "open")
    lines.append(f"- 待处理 {opened} 条｜已完成 {sum(1 for t in todos if t.get('status') == 'done')} 条｜已取消 {sum(1 for t in todos if t.get('status') == 'cancelled')} 条")
    for owner, group in _group_by_owner(todos):
        lines.append("")
        lines.append(f"### {owner}（{len(group)}）")
        for todo in group:
            lines.append(todo_line(todo, today, with_quote=with_quote))
    return "\n".join(lines)


def render_todo_card(todo: dict, changes: dict | None = None, today: str | None = None) -> str:
    lines = [f"### 待办 {todo['id']}「{todo['title']}」"]
    lines.append(f"- 负责人：{todo.get('owner') or '未指派'}")
    lines.append(f"- 截止：{todo.get('due_date') or '未设置'}")
    label = priority_label(todo.get("priority", "none"))
    lines.append(f"- 优先级：{label or '无'}")
    lines.append(f"- 状态：{status_label(todo.get('status'))}")
    if todo.get("meeting_title"):
        lines.append(f"- 来源会议：{todo['meeting_title']}（{todo.get('meeting_id', '')}）")
    if todo.get("source_quote"):
        lines.append(f"- 纪要原文：{todo['source_quote']}")
    if changes:
        lines.append("- 本次修改：")
        for field, change in changes.items():
            lines.append(
                f"  - {FIELD_LABELS.get(field, field)}：{format_field_value(field, change.get('from'))} → "
                f"{format_field_value(field, change.get('to'))}",
            )
    elif changes == {}:
        lines.append("- 本次未发生变化")
    return "\n".join(lines)


def render_history_report(state: dict, limit: int = 10) -> str:
    audit = list(state.get("audit") or [])
    if not audit:
        return "## 最近记录\n\n暂无同步或变更记录。"
    lines = [f"## 最近记录（最近 {min(limit, len(audit))} 条，共 {len(audit)} 条）"]
    for entry in reversed(audit[-limit:]):
        action = entry.get("action", "")
        label = AUDIT_LABELS.get(action, action)
        at = entry.get("at", "")
        seq = entry.get("seq", "")
        if action == "sync_applied":
            parts = [f"新增 {entry.get('new', 0)}", f"更新 {entry.get('updated', 0)}"]
            if entry.get("cancelled"):
                parts.append(f"取消 {entry['cancelled']}")
            parts += [
                f"无变化 {entry.get('unchanged', 0)}",
                f"未出现保留 {entry.get('missing_kept', 0)}",
            ]
            detail = (
                f"「{entry.get('meeting_title') or entry.get('meeting_id', '')}」"
                f"（{entry.get('draft_id', '')}）：" + "｜".join(parts)
            )
        elif action == "todo_updated":
            parts = []
            for field, change in (entry.get("changes") or {}).items():
                parts.append(
                    f"{FIELD_LABELS.get(field, field)} "
                    f"{format_field_value(field, change.get('from'))} → {format_field_value(field, change.get('to'))}",
                )
            detail = f"{entry.get('todo_id', '')}「{entry.get('title', '')}」：" + "；".join(parts)
        elif action == "draft_discarded":
            detail = f"草稿 {entry.get('draft_id', '')}（会议 {entry.get('meeting_id', '')}）"
        else:
            detail = json.dumps({k: v for k, v in entry.items() if k not in ("seq", "at", "action")}, ensure_ascii=False)
        lines.append(f"- #{seq} {at} {label} · {detail}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Export formats
# ---------------------------------------------------------------------------


def render_export_markdown(todos: list, *, exported_at: str | None = None, today: str | None = None) -> str:
    stamp = exported_at or datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0).isoformat()
    lines = ["# 会后待办清单", "", f"> 导出时间：{stamp} ｜ 共 {len(todos)} 条", ""]
    if not todos:
        lines.append("暂无待办。")
        return "\n".join(lines) + "\n"
    for owner, group in _group_by_owner(todos):
        lines.append(f"## {owner}")
        lines.append("")
        for todo in group:
            lines.append(todo_line(todo, today))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _ics_escape(text: str) -> str:
    value = str(text or "")
    value = value.replace("\\", "\\\\")
    value = value.replace(";", "\\;").replace(",", "\\,")
    value = value.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    return value


def _fold_line(line: str) -> str:
    if len(line.encode("utf-8")) <= 75:
        return line
    chunks = []
    current = ""
    current_len = 0
    for char in line:
        size = len(char.encode("utf-8"))
        if current_len + size > 75:
            chunks.append(current)
            current = " " + char
            current_len = 1 + size
        else:
            current += char
            current_len += size
    chunks.append(current)
    return "\r\n".join(chunks)


def render_export_ics(
    todos: list,
    *,
    cal_name: str = "会后待办",
    dtstamp: datetime | None = None,
) -> str:
    stamp = (dtstamp or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//QwenPaw//Meeting Todo Sync 1.0//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(cal_name)}",
    ]
    priority_map = {"high": "1", "medium": "5", "low": "9"}
    for todo in todos:
        due = todo.get("due_date") or ""
        if not due or todo.get("status") == "cancelled":
            continue
        try:
            start = date.fromisoformat(due)
        except ValueError:
            continue
        end = start + timedelta(days=1)
        owner = todo.get("owner") or "未指派"
        summary = f"[待办] {todo['title']}（{owner}）"
        description = (
            f"待办 {todo['id']}｜状态：{status_label(todo.get('status'))}｜"
            f"负责人：{owner}｜优先级：{priority_label(todo.get('priority', 'none')) or '无'}\n"
            f"来源会议：{todo.get('meeting_title') or todo.get('meeting_id') or '未记录'}"
        )
        if todo.get("source_quote"):
            description += f"\n纪要原文：{todo['source_quote']}"
        # Stable UID: stays the same when a revision rewords the title.
        uid_seed = f"{todo.get('meeting_id', '')}:{todo['id']}"
        uid = hashlib.sha1(uid_seed.encode("utf-8")).hexdigest()[:16]
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:meeting-todo-sync-{uid}@qwenpaw.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(description)}",
                f"PRIORITY:{priority_map.get(todo.get('priority', 'none'), '5')}",
                "STATUS:COMPLETED" if todo.get("status") == "done" else "STATUS:CONFIRMED",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ],
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_line(line) for line in lines) + "\r\n"


CSV_COLUMNS = [
    "id", "title", "owner", "due_date", "priority", "status",
    "meeting_id", "meeting_title", "source_quote", "created_at", "updated_at",
]


def _csv_safe(value: str) -> str:
    # Spreadsheet formula injection guard: titles come from meeting notes.
    text = str(value if value is not None else "")
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


def render_export_csv(todos: list) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for todo in todos:
        writer.writerow([_csv_safe(todo.get(column, "") or "") for column in CSV_COLUMNS])
    return "\ufeff" + buffer.getvalue()


def render_export_json(todos: list, *, exported_at: str | None = None) -> str:
    stamp = exported_at or datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0).isoformat()
    payload = {"exported_at": stamp, "count": len(todos), "todos": todos}
    return json.dumps(payload, ensure_ascii=False, indent=2)
