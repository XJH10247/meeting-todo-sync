# -*- coding: utf-8 -*-
"""Deterministic action-item extraction from meeting notes.

Pure standard-library module: no host imports, so it can be unit-tested
standalone and reused by the plugin entry, PawApp routes and exporters.

Supported note shapes (Chinese and English):
  * Markdown tables with an item column and optional owner/due/priority/status
  * Markdown checkboxes (``- [ ] ...``; ``- [x] ...`` imports as done)
  * Bullet / numbered lists, preferably below a section such as ``## 待办事项``
  * Inline sentences such as ``张三负责完成联调，截止 12月25日（高优先级）``
"""

from __future__ import annotations

import bisect
import calendar
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

PRIORITY_NONE = "none"


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def norm_key(text: str) -> str:
    """Normalise identifiers for comparison (case, width, punctuation)."""
    value = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"[\W_]+", "", value)


@dataclass
class ExtractedItem:
    title: str
    owner: str = ""
    due_date: str = ""
    priority: str = "none"
    status: str = "open"
    quote: str = ""
    line_no: int = 0
    source: str = "rule"

    def as_dict(self) -> dict:
        return {
            "title": self.title,
            "owner": self.owner,
            "due_date": self.due_date,
            "priority": self.priority,
            "status": self.status,
            "quote": self.quote,
            "line_no": self.line_no,
            "source": self.source,
        }


@dataclass
class Extraction:
    meeting_title: str = ""
    base_date: str = ""
    base_date_source: str = "today"
    items: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    extractor: str = "rules"


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_FULL_DATE_RE = re.compile(
    r"(?<!\d)(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*[日号]?(?!\d)",
)
_CN_MD_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")
_MD_CTX_BEFORE_RE = re.compile(
    r"(?:截止|截至|期限|到期|@|(?<![A-Za-z])(?:due|deadline|by)(?![A-Za-z]))"
    r"\s*(?:时间|日期|为|是)?\s*[:：]?\s*"
    r"(?<!\d)(\d{1,2})\s*[/\-]\s*(\d{1,2})(?!\d)",
    re.IGNORECASE,
)
_MD_CTX_AFTER_RE = re.compile(
    r"(?<![\d.\-/])(\d{1,2})\s*[/\-]\s*(\d{1,2})\s*(?:之前|以前|前|截止|为止)",
)
_REL_DAY_RE = re.compile(
    r"(大后天|今天|今日|明天|明日|后天|today|tomorrow)",
    re.IGNORECASE,
)
_WEEKDAY_CN_RE = re.compile(r"(下下|本|这|下)?(?:周|星期|礼拜)([一二三四五六日天])")
_WEEKDAY_EN_RE = re.compile(
    r"\b(?:(next|this|coming)\s+)?"
    r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"mon|tues|tue|wed|thurs|thur|thu|fri|sat|sun)\b",
    re.IGNORECASE,
)
_MONTH_END_RE = re.compile(r"(?<![\d年])(本|这个|这|下个|下)?(?:个)?月(?:底|末)")

_WEEKDAY_CN = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
}
_WEEKDAY_EN = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}

_CUE_BEFORE_RE = re.compile(
    r"(?:截止|截至|期限|到期|不晚于|最晚|最迟|"
    r"(?<![A-Za-z])(?:due|deadline|by)(?![A-Za-z]))\s*"
    r"(?:时间|日期|为|是)?\s*[:：]?\s*$",
    re.IGNORECASE,
)
_CUE_AFTER_RE = re.compile(
    r"^\s*(?:之前|以前|前|为止|截止|内完成|"
    r"(?<![A-Za-z])(?:by|before|due)(?![A-Za-z]))",
    re.IGNORECASE,
)
_PREP_BEFORE_RE = re.compile(r"(?:在|于)\s*$")


@dataclass
class _DateCandidate:
    iso: str
    start: int
    end: int
    has_cue: bool
    rank: int


def _safe_date(year: int, month: int, day: int):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _nearest_year(base: date, month: int, day: int) -> date | None:
    """Pick the year that keeps a month/day closest to the meeting date."""
    chosen = None
    for year in (base.year - 1, base.year, base.year + 1):
        candidate = _safe_date(year, month, day)
        if candidate is None:
            continue
        if candidate < base - timedelta(days=45):
            continue
        chosen = candidate
        break
    if chosen is None:
        chosen = _safe_date(base.year + 1, month, day)
    return chosen


def _last_day_of_month(base: date, month_offset: int = 0) -> date:
    year = base.year + (base.month - 1 + month_offset) // 12
    month = (base.month - 1 + month_offset) % 12 + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def _resolve_weekday(base: date, target: int, qualifier: str | None, english: bool) -> date:
    weekday = base.weekday()
    if english:
        if qualifier == "next":
            delta = (7 - weekday) + target
        else:
            delta = (target - weekday) % 7
    else:
        if qualifier in ("本", "这"):
            delta = target - weekday
            if delta < 0:
                delta += 7
        elif qualifier == "下":
            delta = (7 - weekday) + target
        elif qualifier == "下下":
            delta = (7 - weekday) + target + 7
        else:
            delta = (target - weekday) % 7
    return base + timedelta(days=delta)


def _cue_lookaround(text: str, start: int, end: int) -> tuple[bool, int]:
    """Return (has_cue, slice_start) and extend ``end`` in place conceptually."""
    has_cue = False
    slice_start = start
    before = text[max(0, start - 14):start]
    match = _CUE_BEFORE_RE.search(before)
    if match:
        has_cue = True
        slice_start = max(0, start - 14) + match.start()
    prep = _PREP_BEFORE_RE.search(text[max(0, slice_start - 3):slice_start])
    if prep and not match:
        slice_start = max(0, slice_start - 3) + prep.start()
    return has_cue, slice_start


def _collect_date_candidates(text: str, base: date) -> list[_DateCandidate]:
    found: list[_DateCandidate] = []

    def add(iso_date: date, start: int, end: int, rank: int, forced_cue: bool = False) -> None:
        has_cue, slice_start = _cue_lookaround(text, start, end)
        tail = text[end:end + 10]
        after = _CUE_AFTER_RE.match(tail)
        full_end = end + (after.end() if after else 0)
        found.append(
            _DateCandidate(
                iso_date.isoformat(), slice_start, full_end,
                forced_cue or has_cue or bool(after), rank,
            ),
        )

    for match in _FULL_DATE_RE.finditer(text):
        parsed = _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if parsed:
            add(parsed, match.start(), match.end(), 0)

    full_spans = [(c.start, c.end) for c in found]
    for match in _CN_MD_RE.finditer(text):
        if any(match.start() >= s and match.end() <= e for s, e in full_spans):
            continue
        parsed = _nearest_year(base, int(match.group(1)), int(match.group(2)))
        if parsed:
            add(parsed, match.start(), match.end(), 1)

    for match in _MD_CTX_BEFORE_RE.finditer(text):
        parsed = _nearest_year(base, int(match.group(1)), int(match.group(2)))
        if parsed:
            tail = text[match.end():match.end() + 10]
            after = _CUE_AFTER_RE.match(tail)
            full_end = match.end() + (after.end() if after else 0)
            found.append(_DateCandidate(parsed.isoformat(), match.start(), full_end, True, 1))

    for match in _MD_CTX_AFTER_RE.finditer(text):
        if any(match.start() >= c.start and match.end() <= c.end for c in found):
            continue
        parsed = _nearest_year(base, int(match.group(1)), int(match.group(2)))
        if parsed:
            add(parsed, match.start(), match.end(), 1, forced_cue=True)

    rel_offsets = {"大后天": 3, "今天": 0, "今日": 0, "明天": 1, "明日": 1,
                   "后天": 2, "today": 0, "tomorrow": 1}
    for match in _REL_DAY_RE.finditer(text):
        token = match.group(1).lower()
        add(base + timedelta(days=rel_offsets[token]), match.start(), match.end(), 2)

    for match in _WEEKDAY_CN_RE.finditer(text):
        target = _WEEKDAY_CN[match.group(2)]
        add(_resolve_weekday(base, target, match.group(1), False),
            match.start(), match.end(), 3)

    for match in _WEEKDAY_EN_RE.finditer(text):
        target = _WEEKDAY_EN[match.group(2).lower()]
        add(_resolve_weekday(base, target, (match.group(1) or "").lower() or None, True),
            match.start(), match.end(), 3)

    for match in _MONTH_END_RE.finditer(text):
        offset = 1 if (match.group(1) or "").startswith("下") else 0
        add(_last_day_of_month(base, offset), match.start(), match.end(), 4)

    # Drop overlapping candidates, preferring higher-rank (longer/more explicit).
    # Kept intervals stay disjoint and sorted by start, so only the neighbours
    # around the insertion point can overlap a new candidate (O(n log n)).
    ordered = sorted(found, key=lambda c: (c.rank, c.start, -(c.end - c.start)))
    kept: list[_DateCandidate] = []
    starts: list[int] = []
    for candidate in ordered:
        index = bisect.bisect_left(starts, candidate.start)
        if index > 0 and kept[index - 1].end > candidate.start:
            continue
        if index < len(kept) and kept[index].start < candidate.end:
            continue
        starts.insert(index, candidate.start)
        kept.insert(index, candidate)
    kept.sort(key=lambda c: c.start)
    return kept


def find_due_date(text: str, base: date):
    """Return ``(iso_or_empty, start, end)`` for the best due-date mention."""
    candidates = _collect_date_candidates(text, base)
    if not candidates:
        return "", -1, -1
    cued = [c for c in candidates if c.has_cue]
    chosen = cued[0] if cued else candidates[0]
    return chosen.iso, chosen.start, chosen.end


def _cleanup_residue(text: str) -> str:
    value = re.sub(r"[\(（\[【]\s*[\)）\]】]", " ", text)
    value = re.sub(r"\s*([，,；;])(?=\s*[，,；;。])", "", value)
    value = re.sub(r"[ \t]{2,}", " ", value)
    return value.strip()


def _strip_span(text: str, start: int, end: int) -> str:
    if start < 0 or end < 0:
        return text
    return _cleanup_residue(text[:start] + " " + text[end:])


def extract_due(text: str, base: date) -> tuple[str, str]:
    iso, start, end = find_due_date(text, base)
    if not iso:
        return "", text
    return iso, _strip_span(text, start, end)


def parse_iso_flexible(value: str) -> date | None:
    raw = (value or "").strip()
    if not raw:
        return None
    match = _FULL_DATE_RE.search(raw)
    if match:
        return _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return None


# ---------------------------------------------------------------------------
# Priority
# ---------------------------------------------------------------------------

_PRIORITY_VALUE = {
    "高": "high", "高优先级": "high", "高优": "high", "紧急": "high",
    "加急": "high", "最高": "high", "最高优先级": "high", "urgent": "high",
    "critical": "high", "high": "high", "p0": "high", "p1": "high",
    "中": "medium", "中优先级": "medium", "中优": "medium", "普通": "medium",
    "中等": "medium",
    "medium": "medium", "normal": "medium", "p2": "medium",
    "低": "low", "低优先级": "low", "低优": "low", "low": "low", "p3": "low",
}
_PRIO_TOKEN = (
    r"高优先级|中优先级|低优先级|最高优先级|高优|中优|低优|最高|紧急|加急|"
    r"中等|高|中|低|urgent|critical|high|medium|normal|low|[pP][0-3]"
)
_PRIO_PATTERNS = [
    re.compile(
        r"(?:优先级|priority)\s*(?:为|是)?\s*[:：=]?\s*(" + _PRIO_TOKEN + r")",
        re.IGNORECASE,
    ),
    re.compile(
        r"[\[\(（【]\s*(" + _PRIO_TOKEN + r")\s*(?:优先级|priority)?\s*[\]\)）】]",
        re.IGNORECASE,
    ),
    re.compile(r"(最高优先级|高优先级|中优先级|低优先级|高优|中优|低优|紧急|加急)"),
    re.compile(r"(?<![A-Za-z0-9])([pP][0-3])(?![A-Za-z0-9])"),
]


def parse_priority_word(text: str) -> str:
    value = _compact(text).lower().strip("[]（）()【】 ")
    return _PRIORITY_VALUE.get(value, PRIORITY_NONE)


def extract_priority(text: str) -> tuple[str, str]:
    for pattern in _PRIO_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        value = _PRIORITY_VALUE.get(match.group(1).lower(), PRIORITY_NONE)
        if value == PRIORITY_NONE:
            continue
        return value, _strip_span(text, match.start(), match.end())
    return PRIORITY_NONE, text


# ---------------------------------------------------------------------------
# Owner
# ---------------------------------------------------------------------------

_OWNER_BLACKLIST = {
    "待办", "todo", "to-do", "行动项", "action", "actionitem", "ai",
    "备注", "note", "notes", "说明", "注意", "结论", "决定", "决议",
    "主题", "标题", "时间", "日期", "地点", "参会人", "参会人员", "参会",
    "与会人", "与会人员", "记录人", "记录", "主持", "主持人", "会议",
    "议题", "目标", "进展", "风险", "问题", "下一步", "结果", "产出",
    "参考", "链接", "优先级", "priority", "截止", "截止日期", "截止时间",
    "负责人", "责任人", "owner", "assignee", "due", "deadline", "status",
    "状态", "背景", "讨论", "方案", "计划", "总结", "其他", "附件",
    "参会者", "列席", "http", "https", "www", "mailto", "file", "info",
    "next", "followup", "follow-up", "update", "summary", "decision",
    "actionitems", "actionitem", "actionitemlist", "nextsteps", "todos",
}
# Words that are usually verbs/pronouns before "负责" and not people.
_VERB_STOP = {
    "需要", "我们", "大家", "团队", "有关", "相关", "并且", "然后", "这个",
    "那个", "所有", "每个", "各方", "双方", "后续", "尽快", "今天", "明天",
    "本周", "下周", "这周", "目前", "当前", "同时", "另外", "此外", "首先",
    "其次", "最后", "负责", "牵头", "专人", "安排", "组织", "推动", "落实",
    "确保", "继续", "主要", "统一", "集中", "及时", "按时", "一起", "共同",
    "自己", "本人", "各位", "同学", "同事", "领导", "公司", "部门", "项目",
    "产品", "研发", "测试", "运营", "设计", "前端", "后端", "市场", "销售",
    "客服", "行政", "财务", "法务", "人事", "技术", "业务", "工作", "任务",
}
_NAME_CN = r"[\u4e00-\u9fff]{2,4}?"
_NAME_EN = r"[A-Z][a-zA-Z]+"

_OWNER_KV_RE = re.compile(
    r"(?:负责人|责任人|owner|assignee)\s*[:：]\s*"
    r"(?P<name>[^\s，,。;；:：(（\[]+(?:\s*[、和&/]\s*[^\s，,。;；:：(（\[]+)*)",
    re.IGNORECASE,
)
_PREFIX_OWNER_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff·]{0,9}"
    r"(?:\s+[A-Za-z][A-Za-z]{1,15})?)\s*[:：]\s*(?P<rest>\S.*)$",
)
_MENTION_RE = re.compile(r"@(?P<name>[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_.\-\u4e00-\u9fff]{0,19})")
_BY_RE = re.compile(
    r"(?:由|指派给|交给|安排)\s*(?P<name>" + _NAME_CN + r"|" + _NAME_EN + r")"
    r"\s*(?:来)?(?:负责|牵头)?"
    r"(?=\s*(?:负责|牵头|跟进|完成|处理|整理|准备|确认|更新|同步|输出|对接|"
    r"推进|组织|编写|撰写|提供|评审|把|将|在|于|前|，|,|。|；|;|、|\s|$))",
)
_QING_RE = re.compile(
    r"请\s*(?P<name>" + _NAME_CN + r"|" + _NAME_EN + r")"
    r"\s*(?:来)?(?:负责|牵头)?"
    r"(?=\s*(?:在|于|负责|牵头|完成|跟进|处理|整理|准备|确认|更新|同步|输出|"
    r"对接|推进|组织|编写|撰写|提供|评审|把|将|尽快|务必|今天|明天|后天|"
    r"本周|下周|这周|周|星期|，|,|。|；|;|、|\s|$))",
)
_FUZE_RE = re.compile(
    r"(?<![\u4e00-\u9fff])(?P<name>[\u4e00-\u9fff]{2,4}?)\s*(?:来)?负责(?![责人])",
)
_EN_OWNER_RE = re.compile(
    r"^\s*(?P<name>[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?:will|to|should|shall|is to)\s+(?P<rest>\S.*)$",
)


def _clean_owner_name(raw: str) -> str:
    name = (raw or "").strip().lstrip("@").strip()
    name = re.sub(r"[，,。.;；:：、]+$", "", name)
    name = re.sub(r"\s*[、和&/]\s*", "、", name)
    return name.strip()


_BAD_NAME_TAIL_RE = re.compile(r"[了的和与及或是把将被已在]$")


def _is_plausible_owner(name: str, strict: bool = False) -> bool:
    key = norm_key(name)
    if not name or not key:
        return False
    if key in _OWNER_BLACKLIST:
        return False
    if strict and (name in _VERB_STOP or key in _VERB_STOP_KEYS):
        return False
    if _BAD_NAME_TAIL_RE.search(name):
        return False
    if len(name) > 24 or len(name) < 2:
        return False
    return True


def extract_owner(text: str) -> tuple[str, str]:
    # 1) explicit key-value anywhere
    match = _OWNER_KV_RE.search(text)
    if match:
        name = _clean_owner_name(match.group("name"))
        if _is_plausible_owner(name):
            return name, _strip_span(text, match.start(), match.end())
    # 2) "Name：rest" prefix
    match = _PREFIX_OWNER_RE.match(text)
    if match:
        name = match.group("name").strip()
        if _is_plausible_owner(name) and name not in _VERB_STOP:
            return name, match.group("rest").strip()
    # 3) @mention
    match = _MENTION_RE.search(text)
    if match:
        name = _clean_owner_name(match.group("name"))
        if _is_plausible_owner(name):
            return name, _strip_span(text, match.start(), match.end())
    # 4) 由/指派给/交给/安排 X
    match = _BY_RE.search(text)
    if match:
        name = _clean_owner_name(match.group("name"))
        if _is_plausible_owner(name, strict=True):
            return name, _strip_span(text, match.start(), match.end())
    # 5) 请 X
    match = _QING_RE.search(text)
    if match:
        name = _clean_owner_name(match.group("name"))
        if _is_plausible_owner(name, strict=True):
            return name, _strip_span(text, match.start(), match.end())
    # 6) X 负责
    match = _FUZE_RE.search(text)
    if match:
        name = _clean_owner_name(match.group("name"))
        if _is_plausible_owner(name, strict=True):
            return name, _strip_span(text, match.start(), match.end())
    # 7) English "Alice will ..."
    match = _EN_OWNER_RE.match(text)
    if match:
        name = match.group("name").strip()
        if _is_plausible_owner(name):
            return name, match.group("rest").strip()
    return "", text


# ---------------------------------------------------------------------------
# Title & free-text parsing
# ---------------------------------------------------------------------------

_MARKER_RE = re.compile(
    r"^\s*(?:TODO|TO-DO|待办事项|待办|行动项|Action\s*item|Action|Next\s*step|"
    r"Follow[-\s]?up|跟进事项|AI)\s*[:：]\s*",
    re.IGNORECASE,
)
_ACTION_CUE_RE = re.compile(
    r"负责|完成|提交|整理|准备|确认|更新|修复|撰写|编写|输出|评审|跟进|推进|"
    r"对接|联调|上线|发布|安排|联系|通知|同步|补充|汇总|检查|梳理|设计|开发|"
    r"测试|讨论|交付|提供|收集|排期|复盘|归档|审批|签署|回复|发送|分享|调研|"
    r"优化|重构|排查|定位|验证|补全|修订|起草|落实|推动|协调|沟通|发布|"
    r"(?<![A-Za-z])(?:prepare|update|finish|complete|submit|review|follow|send|"
    r"share|draft|write|fix|deploy|release|check|confirm|schedule|organi[sz]e|"
    r"sync|deliver|finali[sz]e|document|test|create|build|set\s*up|reach\s*out|"
    r"collect|verify|clean|migrate|publish|plan|research|design|implement)",
    re.IGNORECASE,
)
_RESIDUAL_KV_RE = re.compile(
    r"(?:负责人|责任人|截止时间|截止日期|截止|期限|优先级|priority|owner|due|deadline)"
    r"\s*[:：]",
    re.IGNORECASE,
)
_LEADING_FILLER_RE = re.compile(
    r"^(?:请|由|让|需要|务必|尽快|应该|负责)\s*(?=\S{2,})",
)
_PLACEHOLDER_TITLES = {
    "", "无", "暂无", "暂无待办", "无待办", "无待办事项", "略", "待定", "tbd",
    "n/a", "na", "none", "null", "-", "—", "--", "/", "…", "待补充",
}
_PLACEHOLDER_KEYS = frozenset(norm_key(x) for x in _PLACEHOLDER_TITLES if x)
_VERB_STOP_KEYS = frozenset(norm_key(x) for x in _VERB_STOP)


def clean_md(text: str) -> str:
    value = (text or "").replace("**", "").replace("__", "").replace("`", "")
    return value.strip()


_TITLE_PUNCT = " \t，,。.；;：:、-—–~!！?？|/\"'“”‘’()（）[]【】"
_BRACKET_PAIRS = {"(": ")", "[": "]", "（": "）", "【": "】"}
_CLOSE_TO_OPEN = {close: open_ for open_, close in _BRACKET_PAIRS.items()}


def _trim_title(value: str, chars: str) -> str:
    """Strip edge punctuation but keep brackets that form a matched pair.

    ``（前端）`` or ``=SUM(A1)`` must stay intact; a stray trailing ``)`` or
    ``）`` without an opener is still removed.
    """
    while value:
        head = value[0]
        if head not in chars:
            break
        if head in _BRACKET_PAIRS and _BRACKET_PAIRS[head] in value[1:]:
            break
        value = value[1:]
    while value:
        tail = value[-1]
        if tail not in chars:
            break
        if tail in _CLOSE_TO_OPEN and _CLOSE_TO_OPEN[tail] in value[:-1]:
            break
        value = value[:-1]
    return value


def _finalize_title(text: str) -> str:
    value = clean_md(text)
    value = _RESIDUAL_KV_RE.sub(" ", value)
    value = _cleanup_residue(value)
    value = _trim_title(value, _TITLE_PUNCT)
    value = re.sub(r"[，,]\s*(?:交付|完成|提交|搞定|结束|截止)\s*$", "", value)
    for _ in range(3):
        match = _LEADING_FILLER_RE.match(value)
        if not match:
            break
        value = value[match.end():]
    value = _trim_title(value, _TITLE_PUNCT)
    value = _compact(value)
    if len(value) > 120:
        value = value[:117].rstrip() + "…"
    return value


def _is_placeholder_title(title: str) -> bool:
    return norm_key(title) in _PLACEHOLDER_KEYS


def _remove_marker(text: str) -> tuple[str, bool]:
    match = _MARKER_RE.match(text)
    if match:
        return text[match.end():].strip(), True
    return text, False


def _date_from_segment(piece: str, base: date) -> str:
    """A standalone ``M/D`` or ``M-D`` segment in a ``title - owner - date`` item."""
    match = re.fullmatch(r"(\d{1,2})\s*[/\-]\s*(\d{1,2})", piece.strip())
    if not match:
        return ""
    parsed = _nearest_year(base, int(match.group(1)), int(match.group(2)))
    return parsed.isoformat() if parsed else ""


def _owner_from_segment(piece: str) -> str:
    stripped = piece.strip()
    if not re.fullmatch(r"@?(?:[A-Za-z][A-Za-z.\-]{1,19}|[\u4e00-\u9fff·]{2,5})", stripped):
        return ""
    if _ACTION_CUE_RE.search(stripped):
        return ""
    name = _clean_owner_name(stripped)
    return name if _is_plausible_owner(name, strict=True) else ""


def _parse_segmented(text: str, base: date):
    """Parse ``title - owner - 2026-12-25 - high`` style items.

    Returns ``None`` unless at least one segment was recognised as a field,
    so ordinary titles that merely contain `` - `` keep their punctuation.
    """
    parts = re.split(r"\s+[-—–|]\s+", text)
    if len(parts) < 2:
        return None
    due = ""
    owner = ""
    priority = PRIORITY_NONE
    titles = []
    matched_field = False
    for part in parts:
        piece = part.strip()
        if not piece:
            continue
        iso, rest = extract_due(piece, base)
        if iso and not _finalize_title(rest):
            due = due or iso
            matched_field = True
            continue
        seg_date = _date_from_segment(piece, base)
        if seg_date:
            due = due or seg_date
            matched_field = True
            continue
        prio, prest = extract_priority(piece)
        if prio != PRIORITY_NONE and not _finalize_title(prest):
            priority = prio if priority == PRIORITY_NONE else priority
            matched_field = True
            continue
        standalone = parse_priority_word(piece)
        if standalone != PRIORITY_NONE:
            priority = standalone if priority == PRIORITY_NONE else priority
            matched_field = True
            continue
        if not owner:
            candidate = _owner_from_segment(piece)
            if candidate:
                owner = candidate
                matched_field = True
                continue
        titles.append(piece)
    if not titles or not matched_field:
        return None
    return "，".join(titles), owner, due, priority


def _parse_free_item(text: str, base: date, notes: list):
    """Extract fields from one candidate string; returns (ExtractedItem, meta)."""
    raw = _compact(clean_md(text))
    meta = {"had_marker": False, "had_owner": False, "had_due": False}
    value = raw
    value, meta["had_marker"] = _remove_marker(value)

    segmented = _parse_segmented(value, base)
    if segmented is not None:
        title_part, seg_owner, seg_due, seg_priority = segmented
        item = ExtractedItem(title="")
        item.owner, title_part = extract_owner(title_part)
        item.priority, title_part = extract_priority(title_part)
        due, title_part = extract_due(title_part, base)
        item.due_date = seg_due or due
        item.owner = item.owner or seg_owner
        item.priority = seg_priority if seg_priority != PRIORITY_NONE else item.priority
        item.title = _finalize_title(title_part)
        meta["had_owner"] = bool(item.owner)
        meta["had_due"] = bool(item.due_date)
        return item, meta

    owner, value = extract_owner(value)
    priority, value = extract_priority(value)
    due, value = extract_due(value, base)
    title = _finalize_title(value)
    if not title:
        title = _finalize_title(raw)
    item = ExtractedItem(title=title, owner=owner, due_date=due, priority=priority)
    meta["had_owner"] = bool(owner)
    meta["had_due"] = bool(due)
    return item, meta


def _has_action_cue(text: str) -> bool:
    return bool(_ACTION_CUE_RE.search(text or ""))


# ---------------------------------------------------------------------------
# Tables and lists
# ---------------------------------------------------------------------------


def _split_row(line: str) -> list[str]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]
    return [cell.strip() for cell in value.split("|")]


def _is_table_sep(line: str) -> bool:
    value = line.strip()
    if not value or "|" not in value:
        return False
    cells = [c.strip() for c in _split_row(value)]
    if not cells or not any(cells):
        return False
    return all(re.fullmatch(r":?-+:?", cell.replace(" ", "")) for cell in cells if cell)


def _map_columns(cells: list[str]) -> dict:
    cols: dict = {}
    for index, raw in enumerate(cells):
        cell = re.sub(r"\s+", "", raw.lower().strip("*_` "))
        if not cell:
            continue
        if "owner" not in cols and any(
            key in cell for key in (
                "负责人", "责任人", "指派", "执行人", "负责", "owner",
                "assignee", "assign", "responsible", "who",
            )
        ):
            cols["owner"] = index
        elif "priority" not in cols and any(
            key in cell for key in ("优先级", "priority", "紧急程度", "重要程度", "紧急", "重要")
        ):
            cols["priority"] = index
        elif "due" not in cols and any(
            key in cell for key in (
                "截止", "期限", "到期", "完成时间", "完成日期", "due", "deadline",
                "date", "时间", "by",
            )
        ):
            cols["due"] = index
        elif "status" not in cols and any(
            key in cell for key in ("状态", "进度", "status", "state")
        ):
            cols["status"] = index
        elif "title" not in cols and any(
            key in cell for key in (
                "事项", "任务", "待办", "行动", "内容", "工作", "名称", "事情",
                "action", "task", "todo", "to-do", "item", "description",
                "title", "工作项",
            )
        ):
            cols["title"] = index
    return cols


def _cell_placeholder(value: str) -> bool:
    return norm_key(value) in {"", "无", "待定", "tbd", "na", "n/a", "none", "-", "—", "/", "暂无"}


def _parse_table(rows: list, base: date, notes: list) -> list:
    header_cells = _split_row(rows[0][1])
    cols = _map_columns(header_cells)
    if "title" not in cols:
        return []
    items = []
    for line_no, raw in rows[1:]:
        cells = _split_row(raw)
        if not any(cells):
            continue

        def cell(name: str) -> str:
            index = cols.get(name)
            if index is None or index >= len(cells):
                return ""
            return cells[index].strip()

        title_cell = cell("title")
        if not title_cell or _cell_placeholder(title_cell):
            continue
        item, meta = _parse_free_item(title_cell, base, notes)
        owner_cell = cell("owner")
        if owner_cell and not _cell_placeholder(owner_cell):
            cleaned = _clean_owner_name(owner_cell)
            if cleaned:
                item.owner = cleaned
        due_cell = cell("due")
        if due_cell and not _cell_placeholder(due_cell):
            iso, _, _ = find_due_date(due_cell, base)
            if not iso:
                iso = _date_from_segment(due_cell, base)
            if iso:
                item.due_date = iso
            else:
                notes.append(f"第 {line_no + 1} 行：无法解析截止时间「{due_cell}」")
        priority_cell = cell("priority")
        if priority_cell and not _cell_placeholder(priority_cell):
            value = parse_priority_word(priority_cell)
            if value != PRIORITY_NONE:
                item.priority = value
        status_cell = cell("status").lower()
        if cols.get("status") is not None and status_cell:
            if "未完成" not in status_cell and any(
                key in status_cell for key in ("完成", "done", "complete", "finished", "closed", "已关闭")
            ):
                item.status = "done"
        if _is_placeholder_title(item.title):
            continue
        item.quote = raw.strip()
        item.line_no = line_no + 1
        item.source = "table"
        items.append(item)
    return items


_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*\S)\s*$")
_ACTION_HEADING_RE = re.compile(
    r"待办|行动项|行动项?列表|任务|下一步|跟进|后续|todo|to-do|action|next\s*step|"
    r"follow[-\s]?up|assignments?|task",
    re.IGNORECASE,
)
_CHECKBOX_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)、])\s+\[(?P<mark>[ xX✓✔])\]\s*(?P<content>.*)$")
_LIST_RE = re.compile(
    r"^\s*(?:[-*+•]|\d+[.)、]|（\d+）|\(\d+\))\s+(?P<content>\S.*)$",
)


def _is_action_heading(title: str) -> bool:
    clean = clean_md(title).strip("：: ")
    return bool(_ACTION_HEADING_RE.search(clean))


def _is_noise_line(text: str) -> bool:
    value = text.strip()
    if not value or value.startswith("```"):
        return True
    if set(value) <= set("-=_*—– "):
        return True
    if _HEADING_RE.match(value):
        return True
    if value.startswith(">") or value.startswith("|"):
        return True
    if re.match(
        r"^(?:(?:参会人?|与会人员?|记录人?|主持|时间|日期|地点|会议主题|主题|议程)\s*[:：]|"
        r"(?:date|time|location|attendees?|participants?|agenda|title)\s*[:：])",
        value,
        re.IGNORECASE,
    ):
        return True
    return False


def _gather_block(lines: list, index: int, content: str) -> tuple[str, str, int]:
    """Join continuation lines of a list item (indented sub bullets)."""
    line = lines[index]
    base_indent = len(line) - len(line.lstrip())
    parts = [content.strip()]
    quote_parts = [line.strip()]
    cursor = index + 1
    while cursor < len(lines):
        nxt = lines[cursor]
        if not nxt.strip():
            break
        indent = len(nxt) - len(nxt.lstrip())
        if indent <= base_indent:
            break
        stripped = nxt.strip()
        if _HEADING_RE.match(nxt):
            break
        # A nested checkbox is its own task, not a field of the parent item.
        if _CHECKBOX_RE.match(nxt):
            break
        nested = _LIST_RE.match(nxt)
        if nested:
            stripped = nested.group("content").strip()
        parts.append(stripped)
        quote_parts.append(stripped)
        cursor += 1
    return "，".join(part for part in parts if part), " / ".join(quote_parts), cursor - 1


def _detect_title(lines: list) -> str:
    for line in lines[:15]:
        stripped = line.strip()
        if not stripped:
            continue
        match = _HEADING_RE.match(line)
        if match:
            title = clean_md(match.group(2)).strip()
            if title and not _is_action_heading(title):
                return title
            continue
        match = re.match(
            r"^(?:会议主题|会议名称|主题|标题|Title)\s*[:：]\s*(.+)$", stripped, re.IGNORECASE,
        )
        if match:
            return clean_md(match.group(1)).strip()
    for line in lines[:60]:
        match = _HEADING_RE.match(line)
        if match:
            title = clean_md(match.group(2)).strip()
            if title and not _is_action_heading(title):
                return title
    return ""


_LEADING_DATE_RE = re.compile(
    r"^\s*(?:(?:会议)?(?:日期|时间)|[Dd]ate)?\s*[:：]?\s*"
    r"(20\d{2}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*[日号]?)(?!\d)",
)


def _resolve_base_date(lines: list, meeting_date, today) -> tuple[date, str]:
    fallback = today or date.today()
    if meeting_date:
        parsed = meeting_date if isinstance(meeting_date, date) else parse_iso_flexible(str(meeting_date))
        if parsed:
            return parsed, "argument"
    for line in lines[:20]:
        match = re.search(r"(?:日期|时间|Date)\s*[:：]\s*([^\n，,；;]{4,28})", line, re.IGNORECASE)
        if match:
            parsed = parse_iso_flexible(match.group(1))
            if parsed:
                return parsed, "notes"
    # A date in the title heading ("# 产品周会 2026-12-16") or a bare leading
    # date ("2026-12-16 产品周会") is accepted, but a date mentioned inside a
    # task sentence is not a meeting date.
    for line in lines[:6]:
        heading = _HEADING_RE.match(line)
        if heading:
            parsed = parse_iso_flexible(heading.group(2))
            if parsed:
                return parsed, "notes"
        match = _LEADING_DATE_RE.match(line)
        if match:
            parsed = parse_iso_flexible(match.group(1))
            if parsed:
                return parsed, "notes"
    return fallback, "today"


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------


def extract_items(
    notes: str,
    meeting_date=None,
    meeting_title: str | None = None,
    *,
    today: date | None = None,
) -> Extraction:
    """Extract action items from meeting notes with rule-based parsing."""
    text = (notes or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    base, date_source = _resolve_base_date(lines, meeting_date, today)

    result = Extraction()
    result.base_date = base.isoformat()
    result.base_date_source = date_source
    title = clean_md(meeting_title or "").strip() or _detect_title(lines)
    result.meeting_title = title or "未命名会议"
    if date_source == "today":
        result.notes.append(f"未提供会议日期，相对日期按 {base.isoformat()} 计算")

    items: list[ExtractedItem] = []

    def accept(item: ExtractedItem, meta: dict, raw_text: str, in_action: bool, is_list: bool) -> bool:
        if not item.title or _is_placeholder_title(item.title):
            return False
        cue = _has_action_cue(raw_text)
        if meta["had_marker"]:
            return True
        if in_action and is_list:
            return True
        if in_action:
            return meta["had_owner"] or meta["had_due"] or cue
        if meta["had_owner"] and (meta["had_due"] or cue):
            return True
        if meta["had_due"] and cue:
            return True
        return False

    index = 0
    total = len(lines)
    in_action = False
    while index < total:
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            in_action = _is_action_heading(heading.group(2))
            index += 1
            continue
        if "|" in line and index + 1 < total and _is_table_sep(lines[index + 1]):
            rows = [(index, line)]
            cursor = index + 2
            while cursor < total and "|" in lines[cursor] and lines[cursor].strip():
                rows.append((cursor, lines[cursor]))
                cursor += 1
            items.extend(_parse_table(rows, base, result.notes))
            index = cursor
            continue
        checkbox = _CHECKBOX_RE.match(line)
        if checkbox:
            content = checkbox.group("content").strip()
            block, quote, end_index = _gather_block(lines, index, content) if content else ("", stripped, index)
            item, meta = _parse_free_item(block, base, result.notes)
            if item.title and not _is_placeholder_title(item.title):
                item.status = "done" if checkbox.group("mark") in "xX✓✔" else "open"
                item.quote = quote
                item.line_no = index + 1
                item.source = "checkbox"
                items.append(item)
            index = end_index + 1
            continue
        listed = _LIST_RE.match(line)
        if listed:
            content = listed.group("content").strip()
            block, quote, end_index = _gather_block(lines, index, content)
            item, meta = _parse_free_item(block, base, result.notes)
            if accept(item, meta, block, in_action, True):
                item.quote = quote
                item.line_no = index + 1
                items.append(item)
            index = end_index + 1
            continue
        if not _is_noise_line(stripped) and len(stripped) >= 4:
            item, meta = _parse_free_item(stripped, base, result.notes)
            if accept(item, meta, stripped, in_action, False):
                item.quote = stripped
                item.line_no = index + 1
                items.append(item)
        index += 1

    # De-duplicate identical titles, keeping the first occurrence.
    seen: set = set()
    deduped: list[ExtractedItem] = []
    for item in items:
        key = (norm_key(item.title), norm_key(item.owner))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    deduped.sort(key=lambda entry: entry.line_no)
    result.items = deduped
    return result
