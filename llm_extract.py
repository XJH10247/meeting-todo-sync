# -*- coding: utf-8 -*-
"""Optional LLM-assisted extraction using the host's configured model.

Only used when a caller passes ``use_model=true``. The model receives the raw
notes and must answer with a JSON array; every field is validated before use.
"""

from __future__ import annotations

import json
import re

from qwenpaw.plugins.messages import ContentBlock, Message

MAX_NOTES_CHARS = 12000

_SYSTEM_PROMPT = (
    "你是一名严谨的会议纪要待办提取器。你只输出 JSON，不输出解释。"
)

_USER_TEMPLATE = """请从下面的会议纪要中提取所有待办/行动项，只输出一个 JSON 数组。
数组每个元素是对象，字段如下：
- "title": 字符串，待办事项本身（去掉负责人、日期、优先级等附加信息，保留动作和对象）
- "owner": 字符串，负责人姓名或团队；未提及时为空字符串
- "due_date": 字符串，截止日期，格式 YYYY-MM-DD；未提及或无法确定时为空字符串
- "priority": "high" | "medium" | "low" | "none"
- "status": "open" 或 "done"（只有原文明确说明已完成时才用 "done"）
- "quote": 字符串，纪要中能证明该待办的原句

规则：
1. 相对日期（如“明天”“下周三”“周五前”）以基准日期 {base_date} 计算。
2. 不要编造纪要中没有的信息；同一件事只输出一次。
3. 若纪要没有任何待办，输出 []。
4. 不要输出 JSON 之外的任何文字。

基准日期：{base_date}
会议纪要：
\"\"\"
{notes}
\"\"\"
"""

_PRIORITY_MAP = {
    "high": "high", "高": "high", "高优先级": "high", "紧急": "high", "urgent": "high",
    "medium": "medium", "中": "medium", "中优先级": "medium", "normal": "medium",
    "low": "low", "低": "low", "低优先级": "low",
    "none": "none", "": "none", "无": "none",
}


def _parse_json_array(text: str):
    value = (text or "").strip()
    value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s*```$", "", value)
    try:
        parsed = json.loads(value)
    except ValueError:
        start = value.find("[")
        end = value.rfind("]")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(value[start:end + 1])
        except ValueError:
            return None
    if isinstance(parsed, dict):
        for key in ("items", "todos", "action_items", "data"):
            if isinstance(parsed.get(key), list):
                parsed = parsed[key]
                break
    return parsed if isinstance(parsed, list) else None


def _normalize_entry(entry) -> dict | None:
    if not isinstance(entry, dict):
        return None
    title = str(entry.get("title") or "").strip()
    if not title:
        return None
    owner = str(entry.get("owner") or entry.get("assignee") or "").strip()
    due = str(entry.get("due_date") or entry.get("due") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        due = ""
    priority_raw = str(entry.get("priority") or "none").strip().lower()
    priority = _PRIORITY_MAP.get(priority_raw, "none")
    status = "done" if str(entry.get("status") or "").strip().lower() in ("done", "completed", "完成", "已完成") else "open"
    quote = str(entry.get("quote") or entry.get("source") or "").strip()
    return {
        "title": title[:120],
        "owner": owner[:40],
        "due_date": due,
        "priority": priority,
        "status": status,
        "quote": quote[:300],
        "line_no": 0,
        "source": "model",
    }


async def extract_with_model(models, notes: str, base_date: str) -> list:
    """Ask the workspace's default model for action items. Raises on failure."""
    text = (notes or "").strip()
    if len(text) > MAX_NOTES_CHARS:
        text = text[:MAX_NOTES_CHARS]
    messages = (
        Message("system", (ContentBlock(text=_SYSTEM_PROMPT),)),
        Message(
            "user",
            (ContentBlock(text=_USER_TEMPLATE.format(base_date=base_date, notes=text)),),
        ),
    )
    answer = await models.complete(
        messages,
        options={"temperature": 0.1},
        timeout=60,
    )
    raw = "".join(block.text for block in answer.content if block.type == "text")
    entries = _parse_json_array(raw)
    if entries is None:
        raise ValueError("模型输出不是有效的 JSON 数组")
    items = []
    for entry in entries[:60]:
        normalized = _normalize_entry(entry)
        if normalized is not None:
            items.append(normalized)
    if not items and entries:
        raise ValueError("模型输出缺少有效的 title 字段")
    return items
