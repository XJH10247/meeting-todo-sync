# -*- coding: utf-8 -*-
"""Unit tests for diff/sync state logic and exporters."""

import json
import unittest

import exporters
import store


def make_items(*entries):
    items = []
    for entry in entries:
        base = {"title": "", "owner": "", "due_date": "", "priority": "none", "status": "open", "quote": "", "line_no": 0, "source": "rule"}
        base.update(entry)
        items.append(base)
    return items


def preview_and_apply(state, meeting_id, title, items):
    changes = store.compute_changes(state, meeting_id, items)
    draft = None
    if store.has_changes(changes):
        draft = store.create_draft(
            state, meeting_id=meeting_id, meeting_title=title, meeting_date="2026-12-16",
            source_hash_value=store.source_hash(json.dumps(items, sort_keys=True, ensure_ascii=False)),
            items=items, changes=changes,
        )
    return changes, draft


class ComputeChangesTest(unittest.TestCase):
    def test_first_sync_creates_all(self):
        state = store.new_state()
        items = make_items(
            {"title": "完成登录页联调", "owner": "张三", "due_date": "2026-12-25", "priority": "high", "quote": "q1"},
            {"title": "整理测试报告", "owner": "李四", "due_date": "2026-12-20", "quote": "q2"},
            {"title": "更新部署文档", "owner": "王五", "due_date": "2026-12-22", "quote": "q3"},
        )
        changes = store.compute_changes(state, "weekly", items)
        self.assertEqual(len(changes["new"]), 3)
        self.assertEqual(changes["updated"], [])
        self.assertEqual(changes["unchanged"], [])
        self.assertEqual(changes["missing"], [])

    def test_reimport_same_items_has_no_changes(self):
        state = store.new_state()
        items = make_items({"title": "完成登录页联调", "owner": "张三", "due_date": "2026-12-25"})
        _, draft = preview_and_apply(state, "weekly", "产品周会", items)
        store.apply_draft(state, draft)
        changes = store.compute_changes(state, "weekly", items)
        self.assertFalse(store.has_changes(changes))
        self.assertEqual(len(changes["unchanged"]), 1)

    def test_revision_updates_only_changed_field(self):
        state = store.new_state()
        items = make_items(
            {"title": "完成登录页联调", "owner": "张三", "due_date": "2026-12-25", "priority": "high"},
            {"title": "整理测试报告", "owner": "李四", "due_date": "2026-12-20"},
            {"title": "更新部署文档", "owner": "王五", "due_date": "2026-12-22"},
        )
        _, draft = preview_and_apply(state, "weekly", "产品周会", items)
        store.apply_draft(state, draft)

        revised = make_items(
            {"title": "完成登录页联调", "owner": "张三", "due_date": "2026-12-28", "priority": "high"},
            {"title": "整理测试报告", "owner": "李四", "due_date": "2026-12-20"},
            {"title": "更新部署文档", "owner": "王五", "due_date": "2026-12-22"},
        )
        changes = store.compute_changes(state, "weekly", revised)
        self.assertEqual(changes["new"], [])
        self.assertEqual(len(changes["updated"]), 1)
        self.assertEqual(changes["updated"][0]["todo_id"], "T-1")
        self.assertEqual(changes["updated"][0]["changes"], {"due_date": {"from": "2026-12-25", "to": "2026-12-28"}})
        self.assertEqual(len(changes["unchanged"]), 2)
        self.assertEqual(changes["missing"], [])

        _, draft2 = preview_and_apply(state, "weekly", "产品周会", revised)
        result = store.apply_draft(state, draft2)
        self.assertEqual(len(result["new"]), 0)
        self.assertEqual(len(result["updated"]), 1)
        self.assertEqual(len(state["todos"]), 3)
        self.assertEqual(state["todos"]["T-1"]["due_date"], "2026-12-28")
        self.assertEqual(state["todos"]["T-2"]["due_date"], "2026-12-20")
        self.assertEqual(result["total_open"], 3)

    def test_missing_items_are_kept(self):
        state = store.new_state()
        items = make_items(
            {"title": "任务一", "owner": "张三", "due_date": "2026-12-20"},
            {"title": "任务二", "owner": "李四", "due_date": "2026-12-21"},
        )
        _, draft = preview_and_apply(state, "m1", "会议", items)
        store.apply_draft(state, draft)

        revised = make_items({"title": "任务一", "owner": "张三", "due_date": "2026-12-20"})
        changes = store.compute_changes(state, "m1", revised)
        self.assertEqual([entry["todo_id"] for entry in changes["missing"]], ["T-2"])
        self.assertFalse(store.has_changes(changes))

    def test_fuzzy_title_match_updates_fields(self):
        state = store.new_state()
        items = make_items({"title": "整理测试报告", "owner": "李四", "due_date": "2026-12-20"})
        _, draft = preview_and_apply(state, "m1", "会议", items)
        store.apply_draft(state, draft)

        revised = make_items({"title": "整理测试报告文档", "owner": "李四", "due_date": "2026-12-21"})
        changes = store.compute_changes(state, "m1", revised)
        self.assertEqual(changes["new"], [])
        self.assertEqual(len(changes["updated"]), 1)
        changes_map = changes["updated"][0]["changes"]
        self.assertEqual(changes_map["due_date"], {"from": "2026-12-20", "to": "2026-12-21"})
        self.assertEqual(changes_map["title"], {"from": "整理测试报告", "to": "整理测试报告文档"})

    def test_same_title_different_owners_are_distinct(self):
        state = store.new_state()
        items = make_items(
            {"title": "整理测试报告", "owner": "张三", "due_date": "2026-12-20"},
            {"title": "整理测试报告", "owner": "李四", "due_date": "2026-12-21"},
        )
        _, draft = preview_and_apply(state, "m1", "会议", items)
        store.apply_draft(state, draft)
        self.assertEqual(len(state["todos"]), 2)
        changes = store.compute_changes(state, "m1", items)
        self.assertFalse(store.has_changes(changes))
        self.assertEqual(len(changes["unchanged"]), 2)

    def test_done_status_marked_in_notes(self):
        state = store.new_state()
        items = make_items({"title": "任务一", "owner": "张三"})
        _, draft = preview_and_apply(state, "m1", "会议", items)
        store.apply_draft(state, draft)
        revised = make_items({"title": "任务一", "owner": "张三", "status": "done"})
        changes = store.compute_changes(state, "m1", revised)
        self.assertEqual(changes["updated"][0]["changes"], {"status": {"from": "open", "to": "done"}})

    def test_large_store_diff_counts(self):
        state = store.new_state()
        base_items = make_items(*[
            {"title": f"任务编号 {index}", "owner": f"成员{index % 7}", "due_date": "2026-12-25"}
            for index in range(120)
        ])
        _, draft = preview_and_apply(state, "big", "大会议", base_items)
        store.apply_draft(state, draft)
        self.assertEqual(len(state["todos"]), 120)

        revised = []
        for index, item in enumerate(base_items):
            item = dict(item)
            if index < 10:
                item["due_date"] = "2026-12-28"
            elif index < 15:
                item["title"] = f"新增子项 {index}"
            revised.append(item)
        changes = store.compute_changes(state, "big", revised)
        self.assertEqual(len(changes["updated"]), 10)
        self.assertEqual(len(changes["new"]), 5)
        self.assertEqual(len(changes["unchanged"]), 105)
        # The five renamed items no longer match their old titles: the old
        # todos are kept as "missing" instead of being dropped or merged.
        self.assertEqual(len(changes["missing"]), 5)
        self.assertEqual(sorted(entry["todo_id"] for entry in changes["missing"]), [f"T-{n}" for n in range(11, 16)])


class DraftLifecycleTest(unittest.TestCase):
    def test_apply_is_idempotent(self):
        state = store.new_state()
        items = make_items({"title": "任务一", "owner": "张三"})
        _, draft = preview_and_apply(state, "m1", "会议", items)
        first = store.apply_draft(state, draft)
        second = store.apply_draft(state, draft)
        self.assertEqual(first["new"][0]["todo_id"], "T-1")
        self.assertEqual(second["new"][0]["todo_id"], "T-1")
        self.assertEqual(len(state["todos"]), 1)
        self.assertEqual(state["counter"], 1)

    def test_new_preview_supersedes_old_pending_draft(self):
        state = store.new_state()
        items1 = make_items({"title": "任务一", "owner": "张三", "due_date": "2026-12-20"})
        _, draft1 = preview_and_apply(state, "m1", "会议", items1)
        items2 = make_items({"title": "任务一", "owner": "张三", "due_date": "2026-12-21"})
        _, draft2 = preview_and_apply(state, "m1", "会议", items2)
        self.assertEqual(draft1["status"], "superseded")
        self.assertEqual(draft1["superseded_by"], draft2["id"])
        with self.assertRaises(store.StateError):
            store.apply_draft(state, draft1)
        result = store.apply_draft(state, draft2)
        self.assertEqual(result["new"][0]["due_date"], "2026-12-21")

    def test_discarded_draft_cannot_be_applied(self):
        state = store.new_state()
        items = make_items({"title": "任务一"})
        _, draft = preview_and_apply(state, "m1", "会议", items)
        store.discard_draft(state, draft)
        with self.assertRaises(store.StateError):
            store.apply_draft(state, draft)
        self.assertEqual(state["todos"], {})

    def test_find_draft_normalizes_ids(self):
        state = store.new_state()
        items = make_items({"title": "任务一"})
        _, draft = preview_and_apply(state, "m1", "会议", items)
        self.assertIs(store.find_draft(state, "d-1"), draft)
        self.assertIs(store.find_draft(state, "D1"), draft)
        self.assertIs(store.find_draft(state, "1"), draft)
        self.assertIs(store.find_draft(state, "#1"), draft)
        self.assertIsNone(store.find_draft(state, "#nope"))
        self.assertIs(store.latest_pending_draft(state), draft)


class ManualUpdateTest(unittest.TestCase):
    def setUp(self):
        self.state = store.new_state()
        items = make_items(
            {"title": "任务一", "owner": "张三", "due_date": "2026-12-20", "priority": "high", "quote": "原文"},
            {"title": "任务二", "owner": "李四"},
        )
        _, draft = preview_and_apply(self.state, "m1", "会议", items)
        store.apply_draft(self.state, draft)

    def test_update_status_and_due(self):
        todo, changes = store.update_todo(self.state, "t-1", status="done", due_date="2026-12-22", note="test")
        self.assertEqual(todo["status"], "done")
        self.assertEqual(todo["due_date"], "2026-12-22")
        self.assertEqual(changes["status"], {"from": "open", "to": "done"})
        self.assertEqual(changes["due_date"], {"from": "2026-12-20", "to": "2026-12-22"})
        self.assertEqual(todo["history"][-1]["event"], "manual_update")
        self.assertEqual(self.state["audit"][-1]["action"], "todo_updated")

    def test_update_without_changes_returns_empty_diff(self):
        _, changes = store.update_todo(self.state, "T-1", status="open")
        self.assertEqual(changes, {})

    def test_invalid_values_raise_state_error(self):
        with self.assertRaises(store.StateError):
            store.update_todo(self.state, "T-1", due_date="2026/12/22")
        with self.assertRaises(store.StateError):
            store.update_todo(self.state, "T-1", priority="urgent")
        with self.assertRaises(store.StateError):
            store.update_todo(self.state, "T-1", status="archived")
        with self.assertRaises(store.StateError):
            store.update_todo(self.state, "T-99", status="done")

    def test_list_filters_and_sorting(self):
        store.update_todo(self.state, "T-2", status="done")
        opened = store.list_todos(self.state, status="open")
        self.assertEqual([todo["id"] for todo in opened], ["T-1"])
        done = store.list_todos(self.state, status="done")
        self.assertEqual([todo["id"] for todo in done], ["T-2"])
        by_owner = store.list_todos(self.state, status="all", owner="张")
        self.assertEqual([todo["id"] for todo in by_owner], ["T-1"])
        by_query = store.list_todos(self.state, status="all", query="任务二")
        self.assertEqual([todo["id"] for todo in by_query], ["T-2"])
        due_before = store.list_todos(self.state, status="all", due_before="2026-12-21")
        self.assertEqual([todo["id"] for todo in due_before], ["T-1"])
        everything = store.list_todos(self.state, status="all")
        self.assertEqual([todo["id"] for todo in everything], ["T-1", "T-2"])

    def test_stats(self):
        result = store.stats(self.state, today="2026-12-20")
        self.assertEqual(result["open"], 2)
        self.assertEqual(result["done"], 0)
        self.assertEqual(result["due_soon"], 1)  # 2026-12-20 is due today (open), 任务二 has no due date
        result2 = store.stats(self.state, today="2026-12-25")
        self.assertEqual(result2["overdue"], 1)


class RobustnessTest(unittest.TestCase):
    def test_normalize_state_tolerates_corrupt_numbers(self):
        state = store.normalize_state({"counter": "abc", "draft_counter": None, "audit_seq": [], "todos": {"T-1": {"id": "T-1"}}})
        self.assertEqual(state["counter"], 0)
        self.assertEqual(state["draft_counter"], 0)
        self.assertEqual(state["audit_seq"], 0)
        self.assertIn("T-1", state["todos"])
        self.assertEqual(store.normalize_state("not-a-dict"), store.new_state())

    def test_normalize_draft_id_bare_number(self):
        self.assertEqual(store.normalize_draft_id("2"), "D-2")
        self.assertEqual(store.normalize_draft_id(" d-02 "), "D-2")
        self.assertEqual(store.normalize_draft_id("custom-id"), "CUSTOM-ID")

    def test_csv_formula_injection_guard(self):
        todos = [
            {"id": "T-1", "title": "=SUM(A1:A9)", "owner": "+cmd", "due_date": "2026-12-25", "priority": "none", "status": "open"},
            {"id": "T-2", "title": "@张三 的任务", "owner": "李四", "due_date": "", "priority": "none", "status": "open"},
            {"id": "T-3", "title": "普通任务", "owner": "-", "due_date": "", "priority": "none", "status": "open"},
        ]
        content = exporters.render_export_csv(todos)
        self.assertIn(",'=SUM(A1:A9),", content)
        self.assertIn(",'+cmd,", content)
        self.assertIn(",'@张三 的任务,", content)
        self.assertIn(",普通任务,", content)

    def test_ics_uid_is_stable_when_title_changes(self):
        base = {"id": "T-1", "owner": "张三", "due_date": "2026-12-25", "priority": "high", "status": "open", "meeting_id": "m1", "meeting_title": "会议"}
        first = exporters.render_export_ics([dict(base, title="旧标题")])
        second = exporters.render_export_ics([dict(base, title="新标题")])
        uid_first = [line for line in first.split("\r\n") if line.startswith("UID:")][0]
        uid_second = [line for line in second.split("\r\n") if line.startswith("UID:")][0]
        self.assertEqual(uid_first, uid_second)


class ExporterTest(unittest.TestCase):
    def setUp(self):
        self.state = store.new_state()
        items = make_items(
            {"title": "完成登录页联调", "owner": "张三", "due_date": "2026-12-25", "priority": "high", "quote": "张三：完成联调，截止 12月25日"},
            {"title": "无截止任务", "owner": "", "due_date": ""},
        )
        _, draft = preview_and_apply(self.state, "m1", "产品周会", items)
        store.apply_draft(self.state, draft)
        self.todos = store.sort_todos(list(self.state["todos"].values()))

    def test_markdown_export(self):
        content = exporters.render_export_markdown(self.todos, exported_at="2026-12-18T10:00:00+08:00", today="2026-12-18")
        self.assertIn("# 会后待办清单", content)
        self.assertIn("## 张三", content)
        self.assertIn("## 未指派", content)
        self.assertIn("**T-1** 完成登录页联调", content)
        self.assertIn("截止 2026-12-25", content)
        self.assertIn("高优先级", content)
        self.assertIn("- [ ] **T-2** 无截止任务", content)

    def test_ics_export(self):
        content = exporters.render_export_ics(self.todos, dtstamp=None)
        self.assertTrue(content.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(content.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(content.count("BEGIN:VEVENT"), 1)  # only the todo with a due date
        self.assertIn("DTSTART;VALUE=DATE:20261225", content)
        self.assertIn("DTEND;VALUE=DATE:20261226", content)
        self.assertIn("SUMMARY:[待办] 完成登录页联调（张三）", content)
        self.assertIn("PRIORITY:1", content)
        for line in content.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)

    def test_ics_escapes_special_characters(self):
        todos = [{"id": "T-9", "title": "评审 A, B; C", "owner": "张三", "due_date": "2026-12-25", "priority": "low", "status": "open", "meeting_id": "m1", "meeting_title": "会议", "source_quote": "第一行\n第二行"}]
        content = exporters.render_export_ics(todos)
        joined = content.replace("\r\n ", "")
        self.assertIn("评审 A\\, B\\; C", joined)
        self.assertIn("第一行\\n第二行", joined)

    def test_csv_export(self):
        content = exporters.render_export_csv(self.todos)
        self.assertTrue(content.startswith("\ufeff"))
        self.assertIn("id,title,owner,due_date,priority,status", content)
        self.assertIn("T-1,完成登录页联调,张三,2026-12-25,high,open", content)

    def test_json_export(self):
        content = exporters.render_export_json(self.todos, exported_at="2026-12-18T10:00:00+08:00")
        payload = json.loads(content)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["todos"][0]["id"], "T-1")

    def test_reports(self):
        changes = store.compute_changes(self.state, "m1", make_items({"title": "新任务", "owner": "王五"}))
        preview = exporters.render_preview_report("产品周会", "m1", "2026-12-16", "rules", 1, changes, "D-9")
        self.assertIn("### 新增（1）", preview)
        self.assertIn("D-9", preview)
        self.assertIn("尚未写入待办库", preview)
        confirm = exporters.render_confirm_report({"meeting_title": "产品周会", "draft_id": "D-9", "new": [{"todo_id": "T-3", "title": "新任务", "owner": "王五", "due_date": "2026-12-25", "priority": "high"}], "updated": [], "unchanged": [], "missing": [], "total_open": 3})
        self.assertIn("**T-3**", confirm)
        self.assertIn("当前待处理待办共 3 条", confirm)
        listing = exporters.render_list_report(self.todos, today="2026-12-26")
        self.assertIn("已逾期", listing)
        history = exporters.render_history_report(self.state)
        self.assertIn("同步写入", history)


if __name__ == "__main__":
    unittest.main()
