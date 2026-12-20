# -*- coding: utf-8 -*-
"""会后待办协同助手 — Meeting Todo Sync (QwenPaw plugin entry).

Public-SDK plugin (SDK 1.2.0) that turns meeting notes into tracked todos:
extract -> preview diff -> confirm -> idempotent sync -> export.
"""

from __future__ import annotations

from qwenpaw.plugins import PluginContext
from qwenpaw.plugins.apps import AppContext, HttpRequest, HttpResponse, PawApp
from qwenpaw.plugins.commands import CommandResult, CommandSpec
from qwenpaw.plugins.messages import ContentBlock, Message
from qwenpaw.plugins.tools import ToolContext, ToolResult, ToolSpec

from .service import TodoService

APP_ID = "meeting-todo-sync"


def _text_field(payload: dict, key: str) -> str | None:
    """Optional string field: empty/whitespace becomes ``None``; wrong types raise."""
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"字段 {key} 应为字符串")
    return value.strip() or None


def _draft_field(payload: dict) -> str | None:
    value = payload.get("draft_id")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("字段 draft_id 应为字符串或数字")
    return str(value).strip() or None


_HELP_TEXT = """## /todos 命令帮助

- `/todos` 查看待处理待办
- `/todos list [open|done|cancelled|all]` 按状态查看
- `/todos confirm [D-编号] [--cancel-missing]` 确认最近的同步草稿并写入；加 `--cancel-missing` 时把本次纪要中未出现的待办一并取消（默认保留）
- `/todos discard [D-编号]` 丢弃同步草稿
- `/todos complete T-编号` / `reopen T-编号` / `cancel T-编号` 更新状态
- `/todos export [md|ics|csv|json] [all]` 导出待办文件
- `/todos history [条数]` 查看最近同步与变更记录
- `/todos reset confirm` 清空当前工作区的待办数据（不可恢复）
"""

_PREVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "notes": {"type": "string", "description": "会议纪要原文（Markdown 或纯文本）"},
        "meeting_id": {"type": "string", "description": "可选：会议标识；同一会议的修订版请传相同的 meeting_id（不填时按纪要标题自动推导）"},
        "meeting_title": {"type": "string", "description": "可选：会议标题（默认取纪要中的一级标题或“会议主题：”）"},
        "meeting_date": {"type": "string", "description": "可选：会议日期 YYYY-MM-DD，用于解析“下周三”“明天”等相对日期"},
        "use_model": {"type": "boolean", "description": "可选：为 true 时调用工作区已配置的模型辅助提取（默认 false，仅本地规则解析）"},
    },
    "required": ["notes"],
    "additionalProperties": False,
}

_CONFIRM_SCHEMA = {
    "type": "object",
    "properties": {
        "draft_id": {"type": "string", "description": "可选：草稿编号（如 D-1）；不填则确认最近一份待确认草稿"},
        "cancel_missing": {
            "type": "boolean",
            "description": "可选：为 true 时把本次纪要中未出现（missing）的待办一并标记为已取消；默认 false 表示保留原任务。仅在用户明确表示这些待办已取消时传 true。",
        },
    },
    "additionalProperties": False,
}

_LIST_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["open", "done", "cancelled", "all"], "description": "按状态过滤，默认 open"},
        "owner": {"type": "string", "description": "可选：按负责人过滤（包含匹配）"},
        "meeting_id": {"type": "string", "description": "可选：按会议 ID 过滤"},
        "query": {"type": "string", "description": "可选：按待办标题关键词过滤"},
        "due_before": {"type": "string", "description": "可选：只返回截止日期不晚于该日期的待办（YYYY-MM-DD）"},
    },
    "additionalProperties": False,
}

_UPDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "todo_id": {"type": "string", "description": "待办编号，如 T-1"},
        "status": {"type": "string", "enum": ["open", "done", "cancelled"], "description": "可选：新状态"},
        "due_date": {"type": "string", "description": "可选：新的截止日期 YYYY-MM-DD；传空字符串表示清除"},
        "priority": {"type": "string", "enum": ["high", "medium", "low", "none"], "description": "可选：新优先级"},
        "owner": {"type": "string", "description": "可选：新负责人；传空字符串表示清除"},
        "note": {"type": "string", "description": "可选：本次修改的备注"},
    },
    "required": ["todo_id"],
    "additionalProperties": False,
}

_EXPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "format": {"type": "string", "enum": ["markdown", "md", "ics", "csv", "json"], "description": "导出格式"},
        "status": {"type": "string", "enum": ["open", "done", "cancelled", "all"], "description": "导出范围，默认 open"},
    },
    "required": ["format"],
    "additionalProperties": False,
}

_HISTORY_SCHEMA = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "返回最近多少条记录，默认 10"},
    },
    "additionalProperties": False,
}


class Plugin:
    def __init__(self) -> None:
        self._service: TodoService | None = None
        self._app: PawApp | None = None

    # ------------------------------------------------------------------ tools

    async def _tool_preview(self, call: ToolContext, arguments: dict) -> ToolResult:
        use_model = bool(arguments.get("use_model", False))
        try:
            outcome = await self._service.preview(
                call.workspace_id,
                notes=arguments.get("notes") or "",
                meeting_id=arguments.get("meeting_id") or None,
                meeting_title=arguments.get("meeting_title") or None,
                meeting_date=arguments.get("meeting_date") or None,
                use_model=use_model,
                models=call.models if use_model else None,
            )
        except Exception as exc:  # keep tool failures readable for the agent
            call.logger.exception("meeting_todo_preview failed")
            return ToolResult.text(f"生成待办预览失败：{exc}", is_error=True)
        call.logger.info(
            "meeting_todo_preview",
            fields={
                "ok": outcome.ok,
                "items": outcome.item_count,
                "draft_id": outcome.draft_id or "",
                "created": outcome.created,
            },
        )
        return ToolResult.text(outcome.report, is_error=not outcome.ok)

    async def _tool_confirm(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            outcome = await self._service.confirm(
                call.workspace_id,
                arguments.get("draft_id") or None,
                cancel_missing=bool(arguments.get("cancel_missing", False)),
            )
        except Exception as exc:
            call.logger.exception("meeting_todo_confirm failed")
            return ToolResult.text(f"确认同步失败：{exc}", is_error=True)
        call.logger.info(
            "meeting_todo_confirm",
            fields={
                "ok": outcome.ok,
                "draft_id": outcome.draft_id,
                "repeated": outcome.repeated,
                "cancel_missing": bool(arguments.get("cancel_missing", False)),
            },
        )
        return ToolResult.text(outcome.report, is_error=not outcome.ok)

    async def _tool_list(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            outcome = await self._service.list_todos(
                call.workspace_id,
                status=arguments.get("status") or "open",
                owner=arguments.get("owner") or "",
                meeting_id=arguments.get("meeting_id") or "",
                query=arguments.get("query") or "",
                due_before=arguments.get("due_before") or "",
            )
        except Exception as exc:
            call.logger.exception("meeting_todo_list failed")
            return ToolResult.text(f"查询待办失败：{exc}", is_error=True)
        return ToolResult.text(outcome.report, is_error=not outcome.ok)

    async def _tool_update(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            outcome = await self._service.update_todo(
                call.workspace_id,
                arguments.get("todo_id") or "",
                status=arguments.get("status"),
                due_date=arguments.get("due_date"),
                priority=arguments.get("priority"),
                owner=arguments.get("owner"),
                note=arguments.get("note") or "",
            )
        except Exception as exc:
            call.logger.exception("meeting_todo_update failed")
            return ToolResult.text(f"更新待办失败：{exc}", is_error=True)
        call.logger.info("meeting_todo_update", fields={"ok": outcome.ok, "todo_id": arguments.get("todo_id", "")})
        return ToolResult.text(outcome.report, is_error=not outcome.ok)

    async def _tool_export(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            outcome = await self._service.export(
                call.workspace_id,
                arguments.get("format") or "markdown",
                arguments.get("status") or "open",
            )
        except Exception as exc:
            call.logger.exception("meeting_todo_export failed")
            return ToolResult.text(f"导出待办失败：{exc}", is_error=True)
        if not outcome.ok:
            return ToolResult.text(outcome.report, is_error=True)
        blocks = [
            ContentBlock(
                text=outcome.report + "\n\n导出内容预览：\n\n```\n" + outcome.content[:900] + "\n```",
            ),
        ]
        try:
            attachment = await call.media.awrite(
                outcome.filename,
                outcome.content.encode("utf-8"),
                mime_type=outcome.mime.split(";")[0],
            )
            blocks.append(ContentBlock(type="file", attachment=attachment))
        except Exception as exc:  # attachment is a bonus; text export still works
            blocks.append(ContentBlock(text=f"（附件生成失败：{exc}）"))
        return ToolResult(content=tuple(blocks))

    async def _tool_history(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            limit = int(arguments.get("limit") or 10)
            limit = max(1, min(limit, 50))
            report = await self._service.history(call.workspace_id, limit=limit)
        except Exception as exc:
            call.logger.exception("meeting_todo_history failed")
            return ToolResult.text(f"查询记录失败：{exc}", is_error=True)
        return ToolResult.text(report)

    # ---------------------------------------------------------------- command

    async def _export_reply(self, call, fmt: str, status: str):
        outcome = await self._service.export(call.workspace_id, fmt, status)
        if not outcome.ok:
            return outcome.report, ()
        blocks = [ContentBlock(text=outcome.report)]
        try:
            attachment = await call.media.awrite(
                outcome.filename,
                outcome.content.encode("utf-8"),
                mime_type=outcome.mime.split(";")[0],
            )
            blocks.append(ContentBlock(type="file", attachment=attachment))
        except Exception as exc:
            blocks[0] = ContentBlock(
                text=outcome.report + f"\n（附件生成失败：{exc}）\n\n" + outcome.content[:2000],
            )
        return outcome.report, tuple(blocks)

    async def _cmd_todos(self, call, arguments: str) -> CommandResult:
        raw = (arguments or "").strip()
        tokens = raw.split()
        sub = tokens[0].lower() if tokens else "list"
        rest = tokens[1:]
        ws = call.workspace_id
        report = ""
        blocks = ()
        try:
            if sub in ("help", "-h", "--help", "?"):
                report = _HELP_TEXT
            elif sub in ("list", "ls"):
                status = rest[0].lower() if rest else "open"
                outcome = await self._service.list_todos(ws, status=status)
                report = outcome.report
            elif sub == "all":
                outcome = await self._service.list_todos(ws, status="all")
                report = outcome.report
            elif sub == "confirm":
                cancel_flag = False
                ref = None
                for token in rest:
                    low = token.lower()
                    if low in ("--cancel-missing", "cancel-missing", "--cancel_missing"):
                        cancel_flag = True
                    elif ref is None:
                        ref = token
                outcome = await self._service.confirm(ws, ref, cancel_missing=cancel_flag)
                report = outcome.report
            elif sub == "discard":
                outcome = await self._service.discard(ws, rest[0] if rest else None)
                report = outcome.report
            elif sub == "complete":
                if not rest:
                    report = "用法：/todos complete T-编号"
                else:
                    outcome = await self._service.update_todo(ws, rest[0], status="done", note="/todos complete")
                    report = outcome.report
            elif sub == "reopen":
                if not rest:
                    report = "用法：/todos reopen T-编号"
                else:
                    outcome = await self._service.update_todo(ws, rest[0], status="open", note="/todos reopen")
                    report = outcome.report
            elif sub == "cancel":
                if not rest:
                    report = "用法：/todos cancel T-编号"
                else:
                    outcome = await self._service.update_todo(ws, rest[0], status="cancelled", note="/todos cancel")
                    report = outcome.report
            elif sub == "export":
                fmt = rest[0].lower() if rest else "md"
                status = rest[1].lower() if len(rest) > 1 else "open"
                report, blocks = await self._export_reply(call, fmt, status)
            elif sub == "history":
                limit = 10
                if rest:
                    try:
                        limit = int(rest[0])
                    except ValueError:
                        limit = 10
                report = await self._service.history(ws, limit=max(1, min(limit, 50)))
            elif sub == "reset":
                if len(rest) >= 1 and rest[0].lower() == "confirm":
                    await self._service.reset(ws)
                    report = "已清空当前工作区的待办、草稿与同步记录。"
                else:
                    report = "该操作会清空当前工作区的全部待办数据且不可恢复。确认执行请输入：/todos reset confirm"
            else:
                report = f"未知子命令：{sub}\n\n" + _HELP_TEXT
        except Exception as exc:
            call.logger.exception("todos command failed")
            report = f"命令执行失败：{exc}"
        if not blocks:
            blocks = (ContentBlock(text=report),)
        return CommandResult(action="reply", message=Message("assistant", blocks))

    # ------------------------------------------------------------------- app

    def _build_app(self) -> PawApp:
        app = PawApp("会后待办协同助手", app_id=APP_ID)

        def _bad(message: str, status: int = 400) -> HttpResponse:
            return HttpResponse({"detail": message}, status=status)

        @app.route("/state", methods=("GET",))
        async def state_route(context: AppContext, request: HttpRequest):
            return await self._service.snapshot(context.workspace_id)

        @app.route("/extract", methods=("POST",))
        async def extract_route(context: AppContext, request: HttpRequest):
            try:
                payload = request.json()
            except Exception:
                return _bad("请求体不是有效的 JSON")
            if not isinstance(payload, dict):
                return _bad("请求体应为 JSON 对象")
            notes = payload.get("notes")
            if not isinstance(notes, str) or not notes.strip():
                return _bad("请粘贴会议纪要文本（notes）")
            raw_model = payload.get("use_model", False)
            if not isinstance(raw_model, bool):
                return _bad("字段 use_model 应为布尔值")
            use_model = raw_model
            try:
                meeting_id = _text_field(payload, "meeting_id")
                meeting_title = _text_field(payload, "meeting_title")
                meeting_date = _text_field(payload, "meeting_date")
            except ValueError as exc:
                return _bad(str(exc))
            try:
                outcome = await self._service.preview(
                    context.workspace_id,
                    notes=notes,
                    meeting_id=meeting_id,
                    meeting_title=meeting_title,
                    meeting_date=meeting_date,
                    use_model=use_model,
                    models=context.models if use_model else None,
                )
            except Exception as exc:
                context.logger.exception("extract route failed")
                return _bad(f"解析失败：{exc}", 500)
            if not outcome.ok:
                return _bad(outcome.error or outcome.report)
            context.logger.info(
                "app_extract",
                fields={"draft_id": outcome.draft_id or "", "items": outcome.item_count},
            )
            return {
                "ok": True,
                "report": outcome.report,
                "draft_id": outcome.draft_id,
                "created": outcome.created,
                "meeting_id": outcome.meeting_id,
                "meeting_title": outcome.meeting_title,
                "item_count": outcome.item_count,
                "missing_count": outcome.missing_count,
                "duplicate": outcome.duplicate,
                "extractor": outcome.extractor,
            }

        @app.route("/confirm", methods=("POST",))
        async def confirm_route(context: AppContext, request: HttpRequest):
            try:
                payload = request.json()
            except Exception:
                payload = {}
            try:
                draft_ref = _draft_field(payload) if isinstance(payload, dict) else None
            except ValueError as exc:
                return _bad(str(exc))
            raw_cancel = payload.get("cancel_missing", False) if isinstance(payload, dict) else False
            if not isinstance(raw_cancel, bool):
                return _bad("字段 cancel_missing 应为布尔值")
            outcome = await self._service.confirm(
                context.workspace_id, draft_ref, cancel_missing=raw_cancel,
            )
            if not outcome.ok:
                return _bad(outcome.error or outcome.report)
            return {
                "ok": True,
                "report": outcome.report,
                "result": outcome.result,
                "repeated": outcome.repeated,
                "draft_id": outcome.draft_id,
            }

        @app.route("/discard", methods=("POST",))
        async def discard_route(context: AppContext, request: HttpRequest):
            try:
                payload = request.json()
            except Exception:
                payload = {}
            try:
                draft_ref = _draft_field(payload) if isinstance(payload, dict) else None
            except ValueError as exc:
                return _bad(str(exc))
            outcome = await self._service.discard(context.workspace_id, draft_ref)
            if not outcome.ok:
                return _bad(outcome.error or outcome.report)
            return {"ok": True, "report": outcome.report, "draft_id": outcome.draft_id}

        @app.route("/todos/{todo_id}", methods=("POST",))
        async def todo_update_route(context: AppContext, request: HttpRequest):
            try:
                payload = request.json()
            except Exception:
                return _bad("请求体不是有效的 JSON")
            if not isinstance(payload, dict):
                return _bad("请求体应为 JSON 对象")
            fields = {}
            for name in ("status", "due_date", "priority", "owner"):
                if name in payload and payload[name] is not None:
                    if not isinstance(payload[name], str):
                        return _bad(f"字段 {name} 应为字符串")
                    fields[name] = payload[name]
            raw_note = payload.get("note")
            if raw_note is not None and not isinstance(raw_note, str):
                return _bad("字段 note 应为字符串")
            outcome = await self._service.update_todo(
                context.workspace_id,
                request.path_params.get("todo_id", ""),
                note=raw_note or "",
                **fields,
            )
            if not outcome.ok:
                return _bad(outcome.error or outcome.report)
            return {
                "ok": True,
                "report": outcome.report,
                "todo": outcome.todo,
                "changes": outcome.changes,
            }

        @app.route("/export/{fmt}", methods=("GET",))
        async def export_route(context: AppContext, request: HttpRequest):
            fmt = request.path_params.get("fmt", "md")
            status = request.query.get("status", "open")
            outcome = await self._service.export(context.workspace_id, fmt, status)
            if not outcome.ok:
                return _bad(outcome.error or outcome.report)
            headers = {"Content-Disposition": f'attachment; filename="{outcome.filename}"'}
            return HttpResponse(
                body=outcome.content.encode("utf-8"),
                headers=headers,
                media_type=outcome.mime.split(";")[0],
            )

        @app.route("/reset", methods=("POST",))
        async def reset_route(context: AppContext, request: HttpRequest):
            try:
                payload = request.json()
            except Exception:
                payload = {}
            if not (isinstance(payload, dict) and payload.get("confirm") is True):
                return _bad("重置需要显式确认（confirm: true）")
            await self._service.reset(context.workspace_id)
            context.logger.info("app_reset", fields={"workspace": context.workspace_id})
            return {"ok": True}

        return app

    # -------------------------------------------------------------- register

    def register(self, context: PluginContext) -> None:
        self._service = TodoService(context.storage)
        self._app = self._build_app()

        context.register_tool(
            ToolSpec(
                name="meeting_todo_preview",
                description=(
                    "从会议纪要中提取待办事项（标题、负责人、截止日期、优先级），并与当前工作区的待办比对，"
                    "生成一份待确认的同步草稿（只预览，不写入）。当用户提供会议纪要并要求整理待办、同步待办或更新会议待办时使用。"
                    "返回新增/更新/无变化/本次纪要未出现（默认保留，可确认取消）清单与 draft_id。"
                    "必须先把差异展示给用户，经用户确认后再调用 meeting_todo_confirm 写入。"
                ),
                icon="📝",
                handler=self._tool_preview,
                input_schema=_PREVIEW_SCHEMA,
                enabled=True,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="meeting_todo_confirm",
                description=(
                    "确认并写入待办同步草稿（默认最近一份待确认草稿，也可指定 draft_id）：新增待办，并只更新发生变化的字段（如截止日期）。"
                    "幂等：同一草稿重复确认不会重复写入；纪要内容未变时不会产生重复待办。仅在用户确认预览结果后调用。"
                    "cancel_missing=true 时把本次纪要中未出现的待办一并标记为已取消（仅当用户明确说这些待办已取消/删除时使用）；默认 false 保留原任务。"
                    "已完成的待办不会被改回未完成。"
                ),
                icon="✅",
                handler=self._tool_confirm,
                input_schema=_CONFIRM_SCHEMA,
                enabled=True,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="meeting_todo_list",
                description="查询当前工作区的待办清单，可按状态（默认待处理）、负责人、会议、关键词和截止日期过滤，结果按负责人分组。",
                icon="📋",
                handler=self._tool_list,
                input_schema=_LIST_SCHEMA,
                enabled=True,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="meeting_todo_update",
                description="手动更新单条待办（todo_id 形如 T-1）：标记完成/重开/取消，修改截止日期、优先级或负责人，并保留修改记录。",
                icon="✏️",
                handler=self._tool_update,
                input_schema=_UPDATE_SCHEMA,
                enabled=True,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="meeting_todo_export",
                description="把待办导出为可下载文件：Markdown 清单、ICS 日历（有截止日期的待办）、CSV 表格或 JSON，返回摘要与文件附件。",
                icon="📤",
                handler=self._tool_export,
                input_schema=_EXPORT_SCHEMA,
                enabled=True,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="meeting_todo_history",
                description="查看最近的同步与变更记录（谁在什么时候同步了哪份纪要、新增/更新了多少待办，以及手动修改记录）。",
                icon="🕘",
                handler=self._tool_history,
                input_schema=_HISTORY_SCHEMA,
                enabled=True,
            ),
        )
        context.register_command(
            CommandSpec(
                name="todos",
                aliases=("todo",),
                handler=self._cmd_todos,
                help_text="查看、确认、更新和导出会议待办：/todos [list|confirm|discard|complete|reopen|cancel|export|history|reset|help]",
                control=False,
            ),
        )
        self._app.register(context)


plugin = Plugin()
