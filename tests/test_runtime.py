# -*- coding: utf-8 -*-
"""Runtime integration tests against the real QwenPaw PluginTestHost.

Requires QwenPaw >= 2.3.1 with SDK 1.2.0 (``pip install qwenpaw``).
Run with:  python -X utf8 -m unittest tests.test_runtime -v
"""

import tempfile
import unittest
from pathlib import Path

try:
    from qwenpaw.plugins.testing import PluginTestHost
except Exception:  # pragma: no cover - host not installed in this interpreter
    PluginTestHost = None

PLUGIN_DIR = Path(__file__).resolve().parent.parent

NOTES_V1 = """# 产品周会
日期：2026-12-16

## 待办事项
- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）
- [ ] 李四 负责整理测试报告，2026-12-20 前
- [ ] 更新部署文档 @王五 2026/12/22
"""

NOTES_V2 = """# 产品周会
日期：2026-12-16

## 待办事项
- [ ] 张三：完成登录页联调，截止 12月28日（高优先级）
- [ ] 李四 负责整理测试报告，2026-12-20 前
- [ ] 更新部署文档 @王五 2026/12/22
"""

NOTES_TABLE = """# 迭代规划会
日期：2026-12-16

| 事项 | 负责人 | 截止时间 | 优先级 |
| --- | --- | --- | --- |
| 完成登录页联调 | 张三 | 2026-12-25 | 高 |
| 整理测试报告 | 李四 | 12月20日 | 中 |
| 更新部署文档 | 王五 | 下周三 | 低 |
"""

NOTES_REVISED_WITH_NEW = """# 迭代规划会
日期：2026-12-16

| 事项 | 负责人 | 截止时间 | 优先级 |
| --- | --- | --- | --- |
| 完成登录页联调 | 张三 | 2026-12-25 | 高 |
| 补充回归测试用例 | 赵六 | 2026-12-26 | 中 |
"""


@unittest.skipIf(PluginTestHost is None, "QwenPaw host is not installed in this interpreter")
class RuntimeBase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.host = PluginTestHost(Path(self._tmp.name))
        await self.host.__aenter__()
        self.ctx = await self.host.load(PLUGIN_DIR)
        self.plugin_id = self.ctx.plugin_id
        self._unloaded = False

    async def asyncTearDown(self):
        try:
            if not self._unloaded:
                try:
                    await self.host.unload(self.plugin_id)
                except Exception:
                    pass
        finally:
            await self.host.__aexit__(None, None, None)
            self._tmp.cleanup()

    async def tool(self, name, arguments, workspace_id="test"):
        result = await self.host.call_tool(name, arguments, workspace_id=workspace_id)
        text = "\n".join(block.text for block in result.content if block.type == "text")
        return result, text


class CaseOneExtractConfirmIdempotent(RuntimeBase):
    async def test_case1_sync_revision_and_idempotency(self):
        ws = "case1"

        # 1) Preview extracts 3 items but writes nothing yet.
        result, text = await self.tool("meeting_todo_preview", {"notes": NOTES_V1, "meeting_id": "weekly"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("### 新增（3）", text)
        self.assertIn("完成登录页联调", text)
        self.assertIn("D-1", text)
        self.assertIn("尚未写入待办库", text)

        _, listing = await self.tool("meeting_todo_list", {}, workspace_id=ws)
        self.assertIn("暂无符合条件的待办", listing)

        # 2) Confirm writes T-1..T-3.
        result, text = await self.tool("meeting_todo_confirm", {"draft_id": "D-1"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("新增 3 条", text)
        self.assertIn("**T-1**「完成登录页联调」", text)
        self.assertIn("**T-3**「更新部署文档」", text)

        # 3) Confirming the same draft again is idempotent.
        result, text = await self.tool("meeting_todo_confirm", {"draft_id": "D-1"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("未重复写入", text)

        # 4) Re-importing identical notes creates no draft and no duplicates.
        result, text = await self.tool("meeting_todo_preview", {"notes": NOTES_V1, "meeting_id": "weekly"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("无需重复导入", text)
        self.assertIn("未生成草稿", text)
        _, listing = await self.tool("meeting_todo_list", {"status": "all"}, workspace_id=ws)
        self.assertEqual(listing.count("**T-"), 3)

        # 5) Revised notes change one deadline -> only that todo is updated.
        result, text = await self.tool("meeting_todo_preview", {"notes": NOTES_V2, "meeting_id": "weekly"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("### 更新（1）", text)
        self.assertIn("T-1", text)
        self.assertIn("2026-12-25 → 2026-12-28", text)
        self.assertIn("### 无变化（2）", text)
        self.assertIn("D-2", text)

        result, text = await self.tool("meeting_todo_confirm", {"draft_id": "D-2"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("更新 1 条", text)
        self.assertIn("当前待处理待办共 3 条", text)

        # 6) Total stays 3, only T-1's due date changed.
        _, listing = await self.tool("meeting_todo_list", {"status": "all"}, workspace_id=ws)
        self.assertEqual(listing.count("**T-"), 3)
        self.assertIn("2026-12-28", listing)
        self.assertNotIn("2026-12-25", listing)

        # 7) Audit trail records both syncs.
        _, history = await self.tool("meeting_todo_history", {"limit": 10}, workspace_id=ws)
        self.assertEqual(history.count("同步写入"), 2)


class CaseTwoConsoleRoutes(RuntimeBase):
    async def test_case2_console_board_flow(self):
        ws = "case2"
        base = "/api/meeting-todo-sync"

        response = await self.host.request("GET", base + "/state", workspace_id=ws)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json()["stats"]["open"], 0)

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={
            "notes": NOTES_TABLE, "meeting_id": "plan", "meeting_title": "迭代规划会", "meeting_date": "2026-12-16",
        })
        self.assertEqual(response.status, 200)
        payload = response.json()
        self.assertTrue(payload["created"])
        self.assertEqual(payload["item_count"], 3)
        self.assertEqual(payload["draft_id"], "D-1")

        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 0)  # still nothing written before confirm
        self.assertEqual(snapshot["pending_draft"]["id"], "D-1")
        preview_changes = snapshot["pending_draft"]["changes_preview"]
        self.assertEqual(len(preview_changes["new"]), 3)

        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-1"})
        self.assertEqual(response.status, 200)
        self.assertEqual(len(response.json()["result"]["new"]), 3)

        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 3)
        self.assertIsNone(snapshot["pending_draft"])
        self.assertEqual(snapshot["stats"]["open"], 3)
        todos_by_id = {todo["id"]: todo for todo in snapshot["todos"]}
        self.assertEqual(todos_by_id["T-1"]["title"], "完成登录页联调")
        self.assertEqual(todos_by_id["T-3"]["due_date"], "2026-12-23")  # 下周三 resolved from 2026-12-16

        # Mark T-1 done from the board.
        response = await self.host.request("POST", base + "/todos/T-1", workspace_id=ws, json={"status": "done"})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json()["todo"]["status"], "done")

        # Invalid mutation returns a readable 400.
        response = await self.host.request("POST", base + "/todos/T-1", workspace_id=ws, json={"due_date": "12/25"})
        self.assertEqual(response.status, 400)
        self.assertIn("YYYY-MM-DD", response.json()["detail"])

        # Exports.
        response = await self.host.request("GET", base + "/export/markdown?status=open", workspace_id=ws)
        self.assertEqual(response.status, 200)
        self.assertIn("meeting-todos-open.md", response.headers.get("content-disposition", ""))
        self.assertIn("# 会后待办清单", response.text)
        self.assertIn("整理测试报告", response.text)

        response = await self.host.request("GET", base + "/export/ics?status=all", workspace_id=ws)
        self.assertEqual(response.status, 200)
        self.assertIn("text/calendar", response.headers.get("content-type", ""))
        self.assertIn("BEGIN:VCALENDAR", response.text)
        self.assertEqual(response.text.count("BEGIN:VEVENT"), 3)

        response = await self.host.request("GET", base + "/export/csv?status=all", workspace_id=ws)
        self.assertEqual(response.status, 200)
        self.assertIn("id,title,owner,due_date", response.text)

        response = await self.host.request("GET", base + "/export/nope", workspace_id=ws)
        self.assertEqual(response.status, 400)

        # Reset requires explicit confirmation.
        response = await self.host.request("POST", base + "/reset", workspace_id=ws, json={})
        self.assertEqual(response.status, 400)
        response = await self.host.request("POST", base + "/reset", workspace_id=ws, json={"confirm": True})
        self.assertEqual(response.status, 200)
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 0)

    async def test_case2_revision_keeps_missing_and_adds_new(self):
        ws = "case2b"
        base = "/api/meeting-todo-sync"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_TABLE, "meeting_id": "plan"})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_REVISED_WITH_NEW, "meeting_id": "plan"})
        payload = response.json()
        self.assertEqual(payload["draft_id"], "D-2")
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        changes = snapshot["pending_draft"]["changes_preview"]
        self.assertEqual([item["title"] for item in changes["new"]], ["补充回归测试用例"])
        self.assertEqual(len(changes["unchanged"]), 1)
        self.assertEqual(sorted(entry["todo_id"] for entry in changes["missing"]), ["T-2", "T-3"])

        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2"})
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 4)  # 3 kept (never deleted) + 1 new
        todos_by_id = {todo["id"]: todo for todo in snapshot["todos"]}
        self.assertEqual(todos_by_id["T-4"]["title"], "补充回归测试用例")
        self.assertEqual(todos_by_id["T-2"]["title"], "整理测试报告")

        # Discarding a pending draft leaves the store untouched.
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={
            "notes": NOTES_TABLE.replace("2026-12-25", "2026-12-29"), "meeting_id": "plan",
        })
        response = await self.host.request("POST", base + "/discard", workspace_id=ws, json={})
        self.assertEqual(response.status, 200)
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertIsNone(snapshot["pending_draft"])
        todo_one = [todo for todo in snapshot["todos"] if todo["id"] == "T-1"][0]
        self.assertEqual(todo_one["due_date"], "2026-12-25")

    async def test_reimport_after_manual_edit_proposes_update(self):
        ws = "case2c"
        base = "/api/meeting-todo-sync"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})

        # Manual edit after syncing: T-1 moves to 2026-12-30.
        response = await self.host.request("POST", base + "/todos/T-1", workspace_id=ws, json={"due_date": "2026-12-30"})
        self.assertEqual(response.status, 200)

        # Re-importing the same notes must NOT short-circuit into a misleading
        # "already synced" no-op: it proposes the diff against the edited store.
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        payload = response.json()
        self.assertTrue(payload["created"])
        self.assertFalse(payload["duplicate"])
        self.assertEqual(payload["draft_id"], "D-2")
        self.assertIn("重新比对后的变更", payload["report"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        updated = snapshot["pending_draft"]["changes_preview"]["updated"]
        self.assertEqual(updated[0]["todo_id"], "T-1")
        self.assertEqual(updated[0]["changes"]["due_date"], {"from": "2026-12-30", "to": "2026-12-25"})

        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2"})
        self.assertEqual(len(response.json()["result"]["updated"]), 1)
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        todo_one = [todo for todo in snapshot["todos"] if todo["id"] == "T-1"][0]
        self.assertEqual(todo_one["due_date"], "2026-12-25")

        # Now identical notes really are a no-op again.
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        payload = response.json()
        self.assertFalse(payload["created"])
        self.assertTrue(payload["duplicate"])
        self.assertIsNone(payload["draft_id"])

    async def test_route_input_validation(self):
        ws = "case2d"
        base = "/api/meeting-todo-sync"

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": "x", "use_model": "yes"})
        self.assertEqual(response.status, 400)
        self.assertIn("use_model", response.json()["detail"])

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": "x", "meeting_id": 123})
        self.assertEqual(response.status, 400)
        self.assertIn("meeting_id", response.json()["detail"])

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": 123})
        self.assertEqual(response.status, 400)

        response = await self.host.request("POST", base + "/todos/T-1", workspace_id=ws, json={"priority": ["high"]})
        self.assertEqual(response.status, 400)

        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_TABLE, "meeting_id": "plan"})
        self.assertEqual(response.status, 200)

        # A non-string draft id is rejected cleanly instead of raising a 500.
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": {"x": 1}})
        self.assertEqual(response.status, 400)
        # A bare numeric draft id is normalised to D-1.
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": 1})
        self.assertEqual(response.status, 200)
        self.assertEqual(len(response.json()["result"]["new"]), 3)

    async def test_cancel_missing_flow(self):
        base = "/api/meeting-todo-sync"
        drop_notes = (
            "# 产品周会\n日期：2026-12-16\n\n## 待办事项\n"
            "- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）\n"
            "- [ ] 李四 负责整理测试报告，2026-12-20 前\n"
        )
        # 1) Default confirm keeps the missing todo.
        ws = "case2e"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": drop_notes, "meeting_id": "weekly"})
        payload = response.json()
        self.assertTrue(payload["created"])  # a missing-only revision still stages a draft
        self.assertEqual(payload["missing_count"], 1)
        self.assertEqual(payload["draft_id"], "D-2")
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2"})
        result = response.json()["result"]
        self.assertEqual(result["cancelled"], [])
        self.assertEqual([m["todo_id"] for m in result["missing"]], ["T-3"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        statuses = {t["id"]: t["status"] for t in snapshot["todos"]}
        self.assertEqual(statuses["T-3"], "open")

        # 2) cancel_missing=True cancels the missing todo via the route.
        ws = "case2f"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": drop_notes, "meeting_id": "weekly"})
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2", "cancel_missing": True})
        self.assertEqual(response.status, 200)
        result = response.json()["result"]
        self.assertEqual([c["todo_id"] for c in result["cancelled"]], ["T-3"])
        self.assertEqual(result["missing"], [])
        self.assertIn("取消 1 条", response.json()["report"])
        self.assertIn("已取消的待办", response.json()["report"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        statuses = {t["id"]: t["status"] for t in snapshot["todos"]}
        self.assertEqual(statuses["T-3"], "cancelled")
        # Repeated confirm stays idempotent and reports the stored result.
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2", "cancel_missing": True})
        self.assertTrue(response.json()["repeated"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 3)
        # A non-boolean flag is rejected cleanly.
        response = await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": "D-2", "cancel_missing": "yes"})
        self.assertEqual(response.status, 400)

        # 3) Tool and slash-command paths.
        ws = "case2g"
        await self.tool("meeting_todo_preview", {"notes": NOTES_V1, "meeting_id": "weekly"}, workspace_id=ws)
        await self.tool("meeting_todo_confirm", {}, workspace_id=ws)
        await self.tool("meeting_todo_preview", {"notes": drop_notes, "meeting_id": "weekly"}, workspace_id=ws)
        result, text = await self.tool("meeting_todo_confirm", {"cancel_missing": True}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("取消 1 条", text)
        self.assertIn("T-3「更新部署文档」", text)
        _, listing = await self.tool("meeting_todo_list", {"status": "cancelled"}, workspace_id=ws)
        self.assertIn("T-3", listing)

        ws = "case2h"
        await self.tool("meeting_todo_preview", {"notes": NOTES_V1, "meeting_id": "weekly"}, workspace_id=ws)
        await self.tool("meeting_todo_confirm", {}, workspace_id=ws)
        await self.tool("meeting_todo_preview", {"notes": drop_notes, "meeting_id": "weekly"}, workspace_id=ws)
        message = await self.host.call_command("/todos confirm D-2 --cancel-missing", workspace_id=ws)
        self.assertIn("取消 1 条", message.content[0].text)
        message = await self.host.call_command("/todos list cancelled", workspace_id=ws)
        self.assertIn("T-3", message.content[0].text)

    async def test_done_todo_is_not_reopened_by_revision(self):
        base = "/api/meeting-todo-sync"
        ws = "case2j"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": NOTES_V1, "meeting_id": "weekly"})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})
        await self.host.request("POST", base + "/todos/T-1", workspace_id=ws, json={"status": "done"})
        # Revision: T-1 deadline changes, T-2 kept, T-3 dropped from the notes.
        revised = (
            "# 产品周会\n日期：2026-12-16\n\n## 待办事项\n"
            "- [ ] 张三：完成登录页联调，截止 12月28日（高优先级）\n"
            "- [ ] 李四 负责整理测试报告，2026-12-20 前\n"
        )
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": revised, "meeting_id": "weekly"})
        payload = response.json()
        self.assertTrue(payload["created"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        changes = snapshot["pending_draft"]["changes_preview"]
        self.assertEqual(len(changes["updated"]), 1)
        self.assertEqual(changes["updated"][0]["changes"], {"due_date": {"from": "2026-12-25", "to": "2026-12-28"}})
        self.assertEqual(sorted(m["todo_id"] for m in changes["missing"]), ["T-3"])  # done T-1 is not "missing"
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": payload["draft_id"]})
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        by_id = {t["id"]: t for t in snapshot["todos"]}
        self.assertEqual(by_id["T-1"]["status"], "done")
        self.assertEqual(by_id["T-1"]["due_date"], "2026-12-28")
        self.assertEqual(by_id["T-2"]["status"], "open")
        self.assertEqual(by_id["T-3"]["status"], "open")

    async def test_same_title_different_dates_are_separate_meetings(self):
        base = "/api/meeting-todo-sync"
        ws = "case2k"
        week1 = "# 产品周会\n日期：2026-12-16\n\n## 待办\n- [ ] 完成登录页联调 截止 12月25日\n"
        week2 = "# 产品周会\n日期：2026-12-23\n\n## 待办\n- [ ] 整理测试报告 截止 12月30日\n"
        await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": week1})
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={})
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": week2})
        payload = response.json()
        self.assertTrue(payload["created"])
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        changes = snapshot["pending_draft"]["changes_preview"]
        self.assertEqual([item["title"] for item in changes["new"]], ["整理测试报告"])
        self.assertEqual(changes["missing"], [])
        await self.host.request("POST", base + "/confirm", workspace_id=ws, json={"draft_id": payload["draft_id"]})
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        self.assertEqual(len(snapshot["todos"]), 2)
        self.assertEqual(len(snapshot["meetings"]), 2)
        self.assertEqual(len({t["meeting_id"] for t in snapshot["todos"]}), 2)
        # A revision of week 2 (same title + date) still maps to the week-2 meeting.
        week2_rev = "# 产品周会\n日期：2026-12-23\n\n## 待办\n- [ ] 整理测试报告 截止 12月31日\n"
        response = await self.host.request("POST", base + "/extract", workspace_id=ws, json={"notes": week2_rev})
        snapshot = (await self.host.request("GET", base + "/state", workspace_id=ws)).json()
        changes = snapshot["pending_draft"]["changes_preview"]
        self.assertEqual(len(changes["updated"]), 1)
        self.assertEqual(changes["updated"][0]["changes"], {"due_date": {"from": "2026-12-30", "to": "2026-12-31"}})
        self.assertEqual(changes["missing"], [])

    async def test_title_with_date_resolves_relative_dates(self):
        ws = "case2l"
        notes = "# 产品周会 2026-12-16\n\n## 待办\n- 完成联调 截止明天\n"
        result, text = await self.tool("meeting_todo_preview", {"notes": notes}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("基准日期：2026-12-16", text)
        self.assertIn("2026-12-17", text)


class CaseThreeCommandAndTools(RuntimeBase):
    async def test_case3_slash_commands(self):
        ws = "case3"
        await self.tool("meeting_todo_preview", {"notes": NOTES_TABLE, "meeting_id": "plan", "meeting_date": "2026-12-16"}, workspace_id=ws)

        message = await self.host.call_command("/todos", workspace_id=ws)
        # Before confirmation the draft is not a todo yet: the list is empty.
        self.assertIn("暂无符合条件的待办", message.content[0].text)
        message = await self.host.call_command("/todos confirm D-1", workspace_id=ws)
        self.assertIn("新增 3 条", message.content[0].text)

        message = await self.host.call_command("/todos complete T-2", workspace_id=ws)
        self.assertIn("已完成", message.content[0].text)

        message = await self.host.call_command("/todos", workspace_id=ws)
        text = message.content[0].text
        self.assertIn("**T-1**", text)
        self.assertIn("**T-3**", text)
        self.assertNotIn("**T-2**", text)

        message = await self.host.call_command("/todos all", workspace_id=ws)
        self.assertIn("**T-2**", message.content[0].text)

        message = await self.host.call_command("/todos export ics", workspace_id=ws)
        block_types = [block.type for block in message.content]
        self.assertIn("file", block_types)
        file_block = [block for block in message.content if block.type == "file"][0]
        self.assertEqual(file_block.attachment.mime_type, "text/calendar")

        message = await self.host.call_command("/todos reopen T-2", workspace_id=ws)
        self.assertIn("待处理", message.content[0].text)

        message = await self.host.call_command("/todos help", workspace_id=ws)
        self.assertIn("/todos confirm", message.content[0].text)

        message = await self.host.call_command("/todos reset", workspace_id=ws)
        self.assertIn("reset confirm", message.content[0].text)
        message = await self.host.call_command("/todos reset confirm", workspace_id=ws)
        self.assertIn("已清空", message.content[0].text)
        message = await self.host.call_command("/todos", workspace_id=ws)
        self.assertIn("暂无符合条件的待办", message.content[0].text)

    async def test_case3_tools_update_export_history(self):
        ws = "case3b"
        await self.tool("meeting_todo_preview", {"notes": NOTES_TABLE, "meeting_id": "plan", "meeting_date": "2026-12-16"}, workspace_id=ws)
        await self.tool("meeting_todo_confirm", {}, workspace_id=ws)

        result, text = await self.tool("meeting_todo_update", {"todo_id": "T-1", "due_date": "2026-12-30", "priority": "low"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("2026-12-25 → 2026-12-30", text)
        self.assertIn("高 → 低", text)

        result, text = await self.tool("meeting_todo_update", {"todo_id": "T-404", "status": "done"}, workspace_id=ws)
        self.assertTrue(result.is_error)
        self.assertIn("未找到待办", text)

        result, text = await self.tool("meeting_todo_update", {"todo_id": "T-1"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        self.assertIn("本次未发生变化", text)

        result, _ = await self.tool("meeting_todo_export", {"format": "csv", "status": "open"}, workspace_id=ws)
        self.assertFalse(result.is_error)
        file_blocks = [block for block in result.content if block.type == "file"]
        self.assertEqual(len(file_blocks), 1)
        self.assertEqual(file_blocks[0].attachment.name, "meeting-todos-open.csv")

        # Invalid enum values are rejected by the host's JSON-schema validation
        # before the handler runs (ToolInputError is a public SDK exception).
        from qwenpaw.plugins import ToolInputError

        with self.assertRaises(ToolInputError):
            await self.tool("meeting_todo_export", {"format": "pdf"}, workspace_id=ws)

        # Business-level errors (valid schema, invalid value) return readable tool errors.
        result, text = await self.tool("meeting_todo_update", {"todo_id": "T-1", "due_date": "12/25"}, workspace_id=ws)
        self.assertTrue(result.is_error)
        self.assertIn("YYYY-MM-DD", text)

        result, text = await self.tool("meeting_todo_history", {"limit": 5}, workspace_id=ws)
        self.assertIn("同步写入", text)
        self.assertIn("更新待办", text)


class LifecycleTest(RuntimeBase):
    async def test_reload_preserves_data_and_unload_is_clean(self):
        ws = "life"
        await self.tool("meeting_todo_preview", {"notes": NOTES_TABLE, "meeting_id": "plan", "meeting_date": "2026-12-16"}, workspace_id=ws)
        await self.tool("meeting_todo_confirm", {}, workspace_id=ws)

        report = await self.host.reload(self.plugin_id)
        self.assertTrue(report.ok)

        _, listing = await self.tool("meeting_todo_list", {"status": "all"}, workspace_id=ws)
        self.assertEqual(listing.count("**T-"), 3)

        report = await self.host.unload(self.plugin_id)
        self._unloaded = True
        self.assertTrue(report.clean)
        self.assertTrue(report.quiescent)

    async def test_workspaces_are_isolated(self):
        await self.tool("meeting_todo_preview", {"notes": NOTES_TABLE, "meeting_id": "plan", "meeting_date": "2026-12-16"}, workspace_id="alpha")
        await self.tool("meeting_todo_confirm", {}, workspace_id="alpha")
        _, alpha = await self.tool("meeting_todo_list", {"status": "all"}, workspace_id="alpha")
        _, beta = await self.tool("meeting_todo_list", {"status": "all"}, workspace_id="beta")
        self.assertEqual(alpha.count("**T-"), 3)
        self.assertIn("暂无符合条件的待办", beta)


if __name__ == "__main__":
    unittest.main()
