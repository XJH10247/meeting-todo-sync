# -*- coding: utf-8 -*-
"""Workspace-scoped business logic shared by tools, slash commands and routes."""

from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass, field

from . import exporters, store
from .extract import extract_items
from .llm_extract import extract_with_model

MAX_NOTES_CHARS = 200_000
EXPORT_FORMATS = {
    "md": "markdown",
    "markdown": "markdown",
    "ics": "ics",
    "csv": "csv",
    "json": "json",
}
EXPORT_EXTENSIONS = {"markdown": "md", "ics": "ics", "csv": "csv", "json": "json"}
EXPORT_MIME = {
    "markdown": "text/markdown; charset=utf-8",
    "ics": "text/calendar; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
}
LIST_STATUSES = ("open", "done", "cancelled", "all")


@dataclass
class PreviewOutcome:
    ok: bool
    report: str
    error: str = ""
    meeting_id: str = ""
    meeting_title: str = ""
    base_date: str = ""
    draft_id: str | None = None
    created: bool = False
    extractor: str = ""
    item_count: int = 0
    duplicate: bool = False
    missing_count: int = 0
    changes: dict = field(default_factory=dict)


@dataclass
class ConfirmOutcome:
    ok: bool
    report: str
    error: str = ""
    draft_id: str = ""
    repeated: bool = False
    result: dict = field(default_factory=dict)


@dataclass
class DraftOutcome:
    ok: bool
    report: str
    error: str = ""
    draft_id: str = ""


@dataclass
class ListOutcome:
    ok: bool
    report: str
    error: str = ""
    todos: list = field(default_factory=list)


@dataclass
class UpdateOutcome:
    ok: bool
    report: str
    error: str = ""
    todo: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)


@dataclass
class ExportOutcome:
    ok: bool
    report: str
    error: str = ""
    filename: str = ""
    mime: str = "text/plain; charset=utf-8"
    content: str = ""
    count: int = 0


def _draft_number(draft: dict) -> int:
    match = re.search(r"(\d+)$", str(draft.get("id", "")))
    return int(match.group(1)) if match else 0


class TodoService:
    """All methods take ``workspace_id`` and serialize on a per-workspace lock."""

    def __init__(self, storage, locks=None):
        self._storage = storage
        self._locks = locks if locks is not None else {}

    def lock(self, workspace_id: str) -> asyncio.Lock:
        key = workspace_id or "default"
        existing = self._locks.get(key)
        if existing is None:
            existing = asyncio.Lock()
            self._locks[key] = existing
        return existing

    @staticmethod
    def ws_key(workspace_id: str) -> str:
        raw = workspace_id or "default"
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("_")[:40] or "ws"
        digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
        return f"{safe}-{digest}"

    def _path(self, workspace_id: str) -> str:
        return f"ws/{self.ws_key(workspace_id)}/state.json"

    async def _load(self, workspace_id: str) -> dict:
        raw = await self._storage.aread_json(self._path(workspace_id), None)
        return store.normalize_state(raw)

    async def _save(self, workspace_id: str, state: dict) -> None:
        await self._storage.awrite_json(self._path(workspace_id), state)

    # -- preview -----------------------------------------------------------

    async def preview(
        self,
        workspace_id: str,
        *,
        notes: str,
        meeting_id: str | None = None,
        meeting_title: str | None = None,
        meeting_date: str | None = None,
        use_model: bool = False,
        models=None,
    ) -> PreviewOutcome:
        text = (notes or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip():
            return PreviewOutcome(
                ok=False,
                error="会议纪要内容为空",
                report="会议纪要内容为空，请提供纪要文本。",
            )
        if len(text) > MAX_NOTES_CHARS:
            return PreviewOutcome(
                ok=False,
                error="会议纪要过长",
                report=f"会议纪要超过 {MAX_NOTES_CHARS} 字符上限，请拆分后再试。",
            )

        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
            extraction = extract_items(
                text,
                meeting_date=meeting_date or None,
                meeting_title=meeting_title or None,
            )
            extractor = "rules"
            notes_list = list(extraction.notes)
            items = [item.as_dict() for item in extraction.items]

            if use_model:
                if models is None:
                    notes_list.append("当前上下文不支持模型调用，已使用规则解析")
                else:
                    try:
                        model_items = await extract_with_model(models, text, extraction.base_date)
                        if model_items:
                            items = model_items
                            extractor = "model"
                        else:
                            notes_list.append("模型未识别到待办，已保留规则解析结果")
                    except Exception as exc:  # model failure must not block preview
                        notes_list.append(f"模型提取失败，已回退到规则解析：{str(exc)[:160]}")

            title_value = ((meeting_title or "").strip() or extraction.meeting_title or "未命名会议")[:120]
            explicit_id = (meeting_id or "").strip()[:80] or None
            stored_date = ""
            if extraction.base_date_source != "today":
                stored_date = extraction.base_date
            resolved_id = store.resolve_meeting_id(state, title_value, explicit_id, stored_date)

            digest = store.source_hash(text)
            meeting = state["meetings"].get(resolved_id)
            duplicate_source = bool(meeting and meeting.get("last_source_hash") == digest)
            changes = store.compute_changes(state, resolved_id, items)
            draft_needed = store.needs_draft(changes)

            draft_id = None
            created = False
            if duplicate_source and not draft_needed:
                # Identical notes and nothing diverged: strict no-op, no draft.
                report = exporters.render_preview_report(
                    title_value, resolved_id, extraction.base_date, extractor,
                    len(items), changes, None,
                    duplicate_revision=True, notes=notes_list,
                )
                return PreviewOutcome(
                    ok=True, report=report, meeting_id=resolved_id,
                    meeting_title=title_value, base_date=extraction.base_date,
                    draft_id=None, created=False, extractor=extractor,
                    item_count=len(items), duplicate=True, changes=changes,
                )
            if duplicate_source:
                # Same notes as last sync, but the store was edited since then:
                # fall through so the user can review and re-apply the diff.
                notes_list.append("纪要内容与上次同步版本一致，但待办库已有后续修改，以下为重新比对后的变更")

            if draft_needed:
                draft = store.create_draft(
                    state,
                    meeting_id=resolved_id,
                    meeting_title=title_value,
                    meeting_date=stored_date,
                    source_hash_value=digest,
                    items=items,
                    changes=changes,
                    extractor=extractor,
                    extraction_notes=notes_list,
                )
                draft_id = draft["id"]
                created = True
                await self._save(workspace_id, state)

            report = exporters.render_preview_report(
                title_value, resolved_id, extraction.base_date, extractor,
                len(items), changes, draft_id, notes=notes_list,
            )
            return PreviewOutcome(
                ok=True, report=report, meeting_id=resolved_id,
                meeting_title=title_value, base_date=extraction.base_date,
                draft_id=draft_id, created=created, extractor=extractor,
                item_count=len(items), duplicate=False, changes=changes,
                missing_count=len(changes.get("missing") or []),
            )

    # -- confirm / discard ---------------------------------------------------

    async def confirm(
        self,
        workspace_id: str,
        draft_id: str | None = None,
        *,
        cancel_missing: bool = False,
    ) -> ConfirmOutcome:
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
            draft = store.find_draft(state, draft_id) if draft_id else store.latest_pending_draft(state)
            if draft is None:
                if draft_id:
                    message = f"未找到草稿 {draft_id}。请先调用 meeting_todo_preview 生成预览。"
                else:
                    message = "当前没有待确认的同步草稿。请先调用 meeting_todo_preview 生成预览。"
                return ConfirmOutcome(ok=False, error=message, report=message)
            status = draft.get("status")
            if status == "applied":
                result = draft.get("result") or {}
                return ConfirmOutcome(
                    ok=True, repeated=True, draft_id=draft["id"], result=result,
                    report=exporters.render_confirm_report(result, repeated=True),
                )
            if status == "discarded":
                message = f"草稿 {draft['id']} 已被丢弃，未做任何修改。请重新生成预览。"
                return ConfirmOutcome(ok=False, draft_id=draft["id"], error=message, report=message)
            if status == "superseded":
                newer = draft.get("superseded_by") or "（见最新草稿）"
                message = (
                    f"草稿 {draft['id']} 已被更新的预览取代（新草稿 {newer}）。"
                    "请确认最新草稿，或先调用 meeting_todo_preview 重新生成。"
                )
                return ConfirmOutcome(ok=False, draft_id=draft["id"], error=message, report=message)
            try:
                result = store.apply_draft(state, draft, cancel_missing=cancel_missing)
            except store.StateError as exc:
                return ConfirmOutcome(ok=False, draft_id=draft["id"], error=str(exc), report=str(exc))
            await self._save(workspace_id, state)
            return ConfirmOutcome(
                ok=True, draft_id=draft["id"], result=result,
                report=exporters.render_confirm_report(result),
            )

    async def discard(self, workspace_id: str, draft_id: str | None = None) -> DraftOutcome:
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
            draft = store.find_draft(state, draft_id) if draft_id else store.latest_pending_draft(state)
            if draft is None:
                message = f"未找到草稿 {draft_id}" if draft_id else "当前没有待确认的同步草稿"
                return DraftOutcome(ok=False, error=message, report=message)
            try:
                store.discard_draft(state, draft)
            except store.StateError as exc:
                return DraftOutcome(ok=False, draft_id=draft["id"], error=str(exc), report=str(exc))
            await self._save(workspace_id, state)
            return DraftOutcome(
                ok=True, draft_id=draft["id"],
                report=f"已丢弃草稿 {draft['id']}，待办库未发生变化。",
            )

    # -- queries / updates -----------------------------------------------------

    async def list_todos(
        self,
        workspace_id: str,
        *,
        status: str = "open",
        owner: str = "",
        meeting_id: str = "",
        query: str = "",
        due_before: str = "",
    ) -> ListOutcome:
        status_value = (status or "open").strip().lower()
        if status_value not in LIST_STATUSES:
            message = f"status 应为 {' / '.join(LIST_STATUSES)} 之一"
            return ListOutcome(ok=False, error=message, report=message)
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
        try:
            todos = store.list_todos(
                state,
                status=status_value,
                owner=owner or "",
                meeting_id=meeting_id or "",
                query=query or "",
                due_before=due_before or "",
            )
        except store.StateError as exc:
            return ListOutcome(ok=False, error=str(exc), report=str(exc))
        heading = {
            "open": "待办清单 · 待处理",
            "done": "待办清单 · 已完成",
            "cancelled": "待办清单 · 已取消",
            "all": "待办清单 · 全部",
        }[status_value]
        report = exporters.render_list_report(todos, heading=heading, today=store.today_iso())
        return ListOutcome(ok=True, report=report, todos=todos)

    async def update_todo(
        self,
        workspace_id: str,
        todo_id: str,
        *,
        status: str | None = None,
        due_date: str | None = None,
        priority: str | None = None,
        owner: str | None = None,
        note: str = "",
    ) -> UpdateOutcome:
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
            try:
                todo, changes = store.update_todo(
                    state,
                    todo_id,
                    status=status,
                    due_date=due_date,
                    priority=priority,
                    owner=owner,
                    note=note or "",
                )
            except store.StateError as exc:
                return UpdateOutcome(ok=False, error=str(exc), report=str(exc))
            if changes:
                await self._save(workspace_id, state)
        report = exporters.render_todo_card(todo, changes, today=store.today_iso())
        return UpdateOutcome(ok=True, report=report, todo=todo, changes=changes)

    async def history(self, workspace_id: str, limit: int = 10) -> str:
        try:
            limit = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            limit = 10
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
        return exporters.render_history_report(state, limit=limit)

    # -- export / reset / snapshot --------------------------------------------

    async def export(self, workspace_id: str, fmt: str, status: str = "open") -> ExportOutcome:
        fmt_key = (fmt or "markdown").strip().lower()
        if fmt_key not in EXPORT_FORMATS:
            message = "导出格式应为 markdown（md）/ ics / csv / json 之一"
            return ExportOutcome(ok=False, error=message, report=message)
        fmt_norm = EXPORT_FORMATS[fmt_key]
        status_value = (status or "open").strip().lower()
        if status_value not in LIST_STATUSES:
            message = f"status 应为 {' / '.join(LIST_STATUSES)} 之一"
            return ExportOutcome(ok=False, error=message, report=message)
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
        todos = store.list_todos(state, status=status_value)
        stamp = store.now_iso()
        today = store.today_iso()
        if fmt_norm == "markdown":
            content = exporters.render_export_markdown(todos, exported_at=stamp, today=today)
        elif fmt_norm == "ics":
            content = exporters.render_export_ics(todos, cal_name="会后待办")
        elif fmt_norm == "csv":
            content = exporters.render_export_csv(todos)
        else:
            content = exporters.render_export_json(todos, exported_at=stamp)
        filename = f"meeting-todos-{status_value}.{EXPORT_EXTENSIONS[fmt_norm]}"
        report = f"已导出 {len(todos)} 条待办为 {fmt_norm.upper()} 格式，文件名 {filename}。"
        return ExportOutcome(
            ok=True, report=report, filename=filename,
            mime=EXPORT_MIME[fmt_norm], content=content, count=len(todos),
        )

    async def reset(self, workspace_id: str) -> None:
        async with self.lock(workspace_id):
            await self._save(workspace_id, store.new_state())

    async def snapshot(self, workspace_id: str) -> dict:
        async with self.lock(workspace_id):
            state = await self._load(workspace_id)
        today = store.today_iso()
        todos = store.sort_todos(list(state["todos"].values()))
        pending = store.latest_pending_draft(state)
        meetings = sorted(
            state["meetings"].values(),
            key=lambda item: item.get("last_synced_at", ""),
            reverse=True,
        )
        drafts = sorted(state["drafts"].values(), key=_draft_number)
        return {
            "today": today,
            "stats": store.stats(state, today),
            "todos": todos,
            "pending_draft": pending,
            "meetings": meetings,
            "recent_drafts": list(reversed(drafts[-5:])),
            "history": list(reversed(state["audit"][-10:])),
            "cursor": state["counter"],
        }
