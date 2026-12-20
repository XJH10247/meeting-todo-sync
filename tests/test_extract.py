# -*- coding: utf-8 -*-
"""Unit tests for the deterministic extractor (run: python -m unittest)."""

import unittest
from datetime import date

from extract import extract_items, extract_due, extract_owner, extract_priority

BASE = date(2026, 12, 16)  # Wednesday


def by_title(extraction):
    return {item.title: item for item in extraction.items}


class CheckboxFormatTest(unittest.TestCase):
    def test_chinese_checkbox_items(self):
        notes = (
            "# 产品周会\nDate: 2026-12-16\n\n## 待办事项\n"
            "- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）\n"
            "- [ ] 李四 负责整理测试报告，2026-12-20 前\n"
            "- [ ] 更新部署文档 @王五 2026/12/22\n"
        )
        result = extract_items(notes)
        self.assertEqual(result.meeting_title, "产品周会")
        self.assertEqual(result.base_date, "2026-12-16")
        self.assertEqual(len(result.items), 3)
        first, second, third = result.items
        self.assertEqual(first.title, "完成登录页联调")
        self.assertEqual(first.owner, "张三")
        self.assertEqual(first.due_date, "2026-12-25")
        self.assertEqual(first.priority, "high")
        self.assertEqual(first.source, "checkbox")
        self.assertEqual(second.title, "整理测试报告")
        self.assertEqual(second.owner, "李四")
        self.assertEqual(second.due_date, "2026-12-20")
        self.assertEqual(second.priority, "none")
        self.assertEqual(third.title, "更新部署文档")
        self.assertEqual(third.owner, "王五")
        self.assertEqual(third.due_date, "2026-12-22")

    def test_checked_checkbox_is_done(self):
        result = extract_items("# 会\n- [x] 完成发布说明 @张三 2026-12-18\n", today=BASE)
        self.assertEqual(result.items[0].status, "done")


class TableFormatTest(unittest.TestCase):
    def test_markdown_table_with_all_columns(self):
        notes = (
            "# 迭代规划会\n日期：2026-12-16\n\n"
            "| 事项 | 负责人 | 截止时间 | 优先级 | 状态 |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| 完成登录页联调 | 张三 | 2026-12-25 | 高 | 进行中 |\n"
            "| 整理测试报告 | 李四 | 12月20日 | 中 | 已完成 |\n"
            "| 更新部署文档 | 王五 | 下周三 | 低 | 待开始 |\n"
        )
        result = extract_items(notes)
        self.assertEqual(len(result.items), 3)
        t1, t2, t3 = result.items
        self.assertEqual((t1.title, t1.owner, t1.due_date, t1.priority, t1.status), ("完成登录页联调", "张三", "2026-12-25", "high", "open"))
        self.assertEqual((t2.title, t2.owner, t2.due_date, t2.priority, t2.status), ("整理测试报告", "李四", "2026-12-20", "medium", "done"))
        self.assertEqual((t3.title, t3.owner, t3.due_date, t3.priority), ("更新部署文档", "王五", "2026-12-23", "low"))

    def test_english_table(self):
        notes = (
            "# Release planning\nDate: 2026-12-16\n\n"
            "| Task | Owner | Due | Priority |\n"
            "|------|-------|-----|----------|\n"
            "| Prepare release notes | Alice | 2026-12-18 | high |\n"
            "| Fix login timeout | Bob | 12/24 | medium |\n"
        )
        result = extract_items(notes)
        self.assertEqual([i.title for i in result.items], ["Prepare release notes", "Fix login timeout"])
        self.assertEqual(result.items[0].owner, "Alice")
        self.assertEqual(result.items[1].due_date, "2026-12-24")

    def test_unparseable_due_adds_note(self):
        notes = "# 会\n日期：2026-12-16\n\n| 事项 | 负责人 | 截止 |\n|---|---|---|\n| 写总结 | 张三 | 遥遥无期 |\n"
        result = extract_items(notes)
        self.assertEqual(len(result.items), 1)
        self.assertEqual(result.items[0].due_date, "")
        self.assertTrue(any("无法解析截止时间" in note for note in result.notes))


class NaturalLanguageTest(unittest.TestCase):
    def test_natural_sentences(self):
        notes = (
            "# 项目例会纪要\n日期：2026-12-16\n参会人：张三、李四、王五\n\n"
            "1. 张三负责完成登录页联调，12月25日前交付。\n"
            "2. 请李四在周五前整理测试报告。\n"
            "3. Action item: Bob to update deployment docs by 2026-12-22 (high priority)\n"
            "4. 由王五跟进接口评审 @ 12/23\n"
            "5. 大家讨论了明年的产品方向。\n"
        )
        result = extract_items(notes)
        titles = [item.title for item in result.items]
        self.assertEqual(titles, ["完成登录页联调", "整理测试报告", "update deployment docs", "跟进接口评审"])
        first, second, third, fourth = result.items
        self.assertEqual((first.owner, first.due_date), ("张三", "2026-12-25"))
        self.assertEqual((second.owner, second.due_date), ("李四", "2026-12-18"))
        self.assertEqual((third.owner, third.due_date, third.priority), ("Bob", "2026-12-22", "high"))
        self.assertEqual((fourth.owner, fourth.due_date), ("王五", "2026-12-23"))

    def test_action_section_segmented_and_plain(self):
        notes = (
            "# 周会\n日期：2026-12-16\n\n## 行动项\n"
            "- 完成登录页联调 - 张三 - 2026-12-25 - 高\n"
            "- 整理测试报告 - 李四 - 12月20日\n"
            "- 评估灰度方案\n"
            "- 张三 - 修复导出乱码 - P1 - 12/24\n\n"
            "## 其他讨论\n"
            "- 大家认为这个方向可行\n"
            "- 上线时间推迟到明年\n"
        )
        result = extract_items(notes)
        titles = [item.title for item in result.items]
        self.assertEqual(titles, ["完成登录页联调", "整理测试报告", "评估灰度方案", "修复导出乱码"])
        self.assertEqual(result.items[0].owner, "张三")
        self.assertEqual(result.items[0].priority, "high")
        self.assertEqual(result.items[1].owner, "李四")
        self.assertEqual(result.items[3].owner, "张三")
        self.assertEqual(result.items[3].due_date, "2026-12-24")
        self.assertEqual(result.items[3].priority, "high")

    def test_nested_field_bullets(self):
        notes = (
            "# 复盘会\n日期：2026-12-16\n\n## 待办\n"
            "- 完成登录页联调\n  - 负责人：张三\n  - 截止：12月25日\n  - 优先级：高\n"
            "- 修复支付回调问题\n  - 负责人：李四\n  - 截止：明天\n"
        )
        result = extract_items(notes)
        self.assertEqual(len(result.items), 2)
        first, second = result.items
        self.assertEqual((first.title, first.owner, first.due_date, first.priority), ("完成登录页联调", "张三", "2026-12-25", "high"))
        self.assertEqual((second.title, second.owner, second.due_date), ("修复支付回调问题", "李四", "2026-12-17"))

    def test_plain_line_with_owner_prefix_outside_section(self):
        notes = "# 周会\n日期：2026-12-16\n\n张三：完成登录页联调，12月25日前交付\n"
        result = extract_items(notes)
        self.assertEqual(len(result.items), 1)
        item = result.items[0]
        self.assertEqual((item.title, item.owner, item.due_date), ("完成登录页联调", "张三", "2026-12-25"))

    def test_english_action_items(self):
        notes = (
            "# Sprint Planning\nDate: 2026-12-16\n\n## Action Items\n"
            "- Alice will prepare release notes by Friday (high)\n"
            "- Bob to fix login timeout by 2026-12-24\n"
            "- Review API docs - Carol - 12/21\n"
            "- [x] Update changelog - Dave - 2026-12-17\n"
        )
        result = extract_items(notes)
        self.assertEqual(len(result.items), 4)
        first, second, third, fourth = result.items
        self.assertEqual((first.title, first.owner, first.due_date, first.priority), ("prepare release notes", "Alice", "2026-12-18", "high"))
        self.assertEqual((second.title, second.owner, second.due_date), ("fix login timeout", "Bob", "2026-12-24"))
        self.assertEqual((third.title, third.owner, third.due_date), ("Review API docs", "Carol", "2026-12-21"))
        self.assertEqual((fourth.status, fourth.owner), ("done", "Dave"))


class DateResolutionTest(unittest.TestCase):
    def test_relative_and_weekday_dates(self):
        self.assertEqual(extract_due("明天前完成", BASE)[0], "2026-12-17")
        self.assertEqual(extract_due("后天交", BASE)[0], "2026-12-18")
        self.assertEqual(extract_due("本周五前", BASE)[0], "2026-12-18")
        self.assertEqual(extract_due("周五前", BASE)[0], "2026-12-18")
        self.assertEqual(extract_due("下周一前", BASE)[0], "2026-12-21")
        self.assertEqual(extract_due("下周三", BASE)[0], "2026-12-23")
        self.assertEqual(extract_due("下下周二", BASE)[0], "2026-12-29")
        self.assertEqual(extract_due("本月底前", BASE)[0], "2026-12-31")
        self.assertEqual(extract_due("下月底", BASE)[0], "2027-01-31")
        self.assertEqual(extract_due("2027年1月5日前", BASE)[0], "2027-01-05")
        self.assertEqual(extract_due("1月10日前交付", BASE)[0], "2027-01-10")
        self.assertEqual(extract_due("截止 12-25", BASE)[0], "2026-12-25")
        self.assertEqual(extract_due("12/25 前", BASE)[0], "2026-12-25")

    def test_english_weekdays(self):
        self.assertEqual(extract_due("by Friday", BASE)[0], "2026-12-18")
        self.assertEqual(extract_due("by next Friday", BASE)[0], "2026-12-25")
        self.assertEqual(extract_due("due 2026-12-24", BASE)[0], "2026-12-24")

    def test_invalid_dates_are_ignored(self):
        self.assertEqual(extract_due("2月30日之前", BASE)[0], "")
        # A bare number pair without a due cue is not a date.
        self.assertEqual(extract_due("版本 12-25 发布说明", BASE)[0], "")

    def test_meeting_date_argument_controls_relative_dates(self):
        notes = "# 周会\n## 待办\n- 修复问题 截止明天\n"
        result = extract_items(notes, meeting_date="2027-03-01")
        self.assertEqual(result.items[0].due_date, "2027-03-02")
        self.assertEqual(result.base_date_source, "argument")


class FieldHelpersTest(unittest.TestCase):
    def test_priority_variants(self):
        self.assertEqual(extract_priority("完成联调（高优先级）")[0], "high")
        self.assertEqual(extract_priority("完成联调 [P0]")[0], "high")
        self.assertEqual(extract_priority("优先级：中等")[0], "medium")
        self.assertEqual(extract_priority("优先级：中等")[1].strip(), "")
        self.assertEqual(extract_priority("优先级：中")[0], "medium")
        self.assertEqual(extract_priority("priority: low")[0], "low")
        self.assertEqual(extract_priority("紧急：修复线上问题")[0], "high")

    def test_owner_variants(self):
        self.assertEqual(extract_owner("负责人：张三、李四；整理测试报告")[0], "张三、李四")
        self.assertEqual(extract_owner("请王五在周五前整理报告")[0], "王五")
        self.assertEqual(extract_owner("由赵六负责接口联调")[0], "赵六")
        self.assertEqual(extract_owner("更新部署文档 @孙七 2026-12-22")[0], "孙七")
        self.assertEqual(extract_owner("Product team: update docs")[0], "Product team")
        # A non-person prefix must not become an owner.
        self.assertEqual(extract_owner("注意：周五前完成测试")[0], "")
        self.assertEqual(extract_owner("Action items: ship the beta")[0], "")

    def test_duplicate_items_are_deduplicated(self):
        notes = (
            "# 会\n日期：2026-12-16\n\n## 待办\n"
            "- 完成登录页联调 - 张三 - 2026-12-25\n"
            "- 完成登录页联调 - 张三 - 2026-12-25\n"
        )
        result = extract_items(notes)
        self.assertEqual(len(result.items), 1)

    def test_empty_notes(self):
        result = extract_items("")
        self.assertEqual(result.items, [])
        self.assertEqual(result.meeting_title, "未命名会议")


class ParserEdgeCaseTest(unittest.TestCase):
    def test_due_date_inside_task_is_not_a_meeting_date(self):
        notes = "# 周会\n- 完成登录页联调，截止 2026-12-25\n- 明天前提交报告\n"
        result = extract_items(notes, today=date(2026, 12, 16))
        self.assertEqual(result.base_date, "2026-12-16")
        self.assertEqual(result.base_date_source, "today")
        by = {item.title: item for item in result.items}
        self.assertEqual(by["完成登录页联调"].due_date, "2026-12-25")
        self.assertEqual(by["提交报告"].due_date, "2026-12-17")

    def test_leading_date_line_sets_meeting_date(self):
        notes = "2026-12-16 产品周会\n- 完成联调 截止明天\n"
        result = extract_items(notes, today=date(2026, 12, 18))
        self.assertEqual(result.base_date, "2026-12-16")
        self.assertEqual(result.base_date_source, "notes")
        self.assertEqual(result.items[0].due_date, "2026-12-17")

    def test_title_detection_continues_after_action_heading(self):
        notes = "## 待办事项\n- 完成登录页联调 截止明天\n\n会议主题：产品周会\n日期：2026-12-16\n"
        result = extract_items(notes, today=BASE)
        self.assertEqual(result.meeting_title, "产品周会")
        self.assertEqual(len(result.items), 1)

    def test_title_containing_spaced_dash_is_preserved(self):
        notes = "# 会\n日期：2026-12-16\n\n## 待办\n- 修复 A - B 兼容问题\n"
        result = extract_items(notes)
        self.assertEqual(result.items[0].title, "修复 A - B 兼容问题")

    def test_nested_checkbox_items_are_independent(self):
        notes = (
            "# 发布计划\n日期：2026-12-16\n\n## 待办\n"
            "- 发布 2.0\n"
            "  - [ ] 张三：写发布说明 截止 2026-12-20\n"
            "  - [ ] 李四：打标签 截止 2026-12-21\n"
        )
        result = extract_items(notes)
        titles = [item.title for item in result.items]
        self.assertEqual(titles, ["发布 2.0", "写发布说明", "打标签"])
        self.assertEqual((result.items[1].owner, result.items[1].due_date), ("张三", "2026-12-20"))
        self.assertEqual((result.items[2].owner, result.items[2].due_date), ("李四", "2026-12-21"))

    def test_english_cue_words_need_word_boundaries(self):
        self.assertEqual(extract_due("hobby 12/25", BASE)[0], "")
        self.assertEqual(extract_due("standby 12/25", BASE)[0], "")
        self.assertEqual(extract_due("by 12/25", BASE)[0], "2026-12-25")
        # "test" inside "latest" must not count as an action cue.
        self.assertFalse(_has_action_cue_for_test("the latest version is ready"))

    def test_month_end_with_explicit_month_number_is_ignored(self):
        self.assertEqual(extract_due("12月底前", BASE)[0], "")
        self.assertEqual(extract_due("本月底前", BASE)[0], "2026-12-31")

    def test_balanced_brackets_in_titles_are_preserved(self):
        notes = (
            "# 评审会\n日期：2026-12-16\n\n## 待办\n"
            "- 完成接口评审（第二版） 截止 2026-12-20\n"
            "- =SUM(A1) 截止 2026-12-21\n"
            "- 修复导出乱码) 截止 2026-12-22\n"
            "- （草稿）完成回归测试 截止 2026-12-23\n"
        )
        titles = [item.title for item in extract_items(notes).items]
        self.assertEqual(
            titles,
            ["完成接口评审（第二版）", "=SUM(A1)", "修复导出乱码", "（草稿）完成回归测试"],
        )


class TitleDateTest(unittest.TestCase):
    def test_date_in_title_heading_sets_base_date(self):
        notes = "# 产品周会 2026-12-16\n- 完成登录页联调 截止明天\n"
        result = extract_items(notes, today=date(2026, 12, 18))
        self.assertEqual(result.meeting_title, "产品周会 2026-12-16")
        self.assertEqual(result.base_date, "2026-12-16")
        self.assertEqual(result.base_date_source, "notes")
        self.assertEqual(result.items[0].due_date, "2026-12-17")


def _has_action_cue_for_test(text):
    from extract import _has_action_cue

    return _has_action_cue(text)


if __name__ == "__main__":
    unittest.main()
