/**
 * 会后待办协同助手 — Meeting Todo Sync console page.
 *
 * Runtime-loaded plugin module (no bundler): React and antd come from
 * window.QwenPaw.host. Self-registers the route /apps/meeting-todo-sync and
 * talks to the plugin's PawApp routes under /api/meeting-todo-sync/*.
 */
(function () {
  var QwenPaw = window.QwenPaw;
  if (!QwenPaw || !QwenPaw.host || !QwenPaw.registerRoutes) {
    console.error("[meeting-todo-sync] window.QwenPaw not ready");
    return;
  }

  var host = QwenPaw.host;
  var React = host.React;
  var antd = host.antd;
  var h = React.createElement;

  var Button = antd.Button;
  var Tag = antd.Tag;
  var Tabs = antd.Tabs;
  var Input = antd.Input;
  var Select = antd.Select;
  var Checkbox = antd.Checkbox;
  var Empty = antd.Empty;
  var Spin = antd.Spin;
  var Alert = antd.Alert;
  var Modal = antd.Modal;
  var message = antd.message;
  var Popconfirm = antd.Popconfirm;
  var Radio = antd.Radio;
  var Tooltip = antd.Tooltip;

  var PLUGIN_ID = "meeting-todo-sync";
  var API = "/meeting-todo-sync";
  var TextArea = Input.TextArea;

  var useHostLocale = typeof host.useLocale === "function" ? host.useLocale : function () { return "zh"; };
  var useAntToken =
    antd.theme && typeof antd.theme.useToken === "function"
      ? antd.theme.useToken
      : function () { return { token: null }; };

  // ------------------------------------------------------------------ i18n

  var TEXT = {
    zh: {
      title: "会后待办协同助手",
      subtitle: "把会议纪要变成可追踪的待办：先预览、再确认、幂等同步，改版只更新变更项",
      refresh: "刷新",
      loading: "加载中…",
      loadFailed: "加载数据失败：{error}",
      statOpen: "待处理",
      statOverdue: "已逾期",
      statSoon: "3 天内到期",
      statDone: "已完成",
      tabBoard: "待办清单",
      tabSync: "从纪要同步",
      tabHistory: "同步记录",
      filterAll: "全部",
      filterOpen: "待处理",
      filterDone: "已完成",
      filterCancelled: "已取消",
      filterOwnerAll: "全部负责人",
      searchPlaceholder: "搜索待办标题…",
      exportMd: "导出 Markdown",
      exportIcs: "导出 ICS 日历",
      exportCsv: "导出 CSV",
      exportJson: "导出 JSON",
      exportScopeHint: "导出范围：{scope}",
      scopeOpen: "待处理",
      scopeAll: "全部",
      emptyTitle: "还没有待办",
      emptyHint: "把会议纪要粘贴到「从纪要同步」，或直接在对话框里把纪要发给助手。",
      goSync: "去粘贴会议纪要",
      noMatch: "没有符合筛选条件的待办",
      markDone: "标记完成",
      reopen: "重开",
      cancelTodo: "取消",
      cancelConfirm: "确定取消这条待办吗？",
      cancelledTag: "已取消",
      overdue: "已逾期",
      duePrefix: "截止",
      ownerNone: "未指派",
      priorityHigh: "高优先级",
      priorityMedium: "中优先级",
      priorityLow: "低优先级",
      quotePrefix: "纪要原文",
      todoUpdated: "已更新 {id}",
      statusOpen: "待处理",
      statusDone: "已完成",
      statusCancelled: "已取消",
      // sync tab
      syncIntro: "粘贴会议纪要，自动提取待办并与现有待办比对。生成预览后不会写入任何数据，确认后才会同步。",
      meetingTitlePh: "会议标题（可选，默认取纪要中的一级标题）",
      meetingDatePh: "会议日期（用于解析“下周三”“明天”，可留空）",
      meetingIdPh: "会议编号（可选；同一会议的不同版本请保持一致，留空按标题+会议日期自动生成）",
      notesPh: "在这里粘贴会议纪要…\n\n支持：Markdown 表格（事项 | 负责人 | 截止时间 | 优先级）、\n- [ ] 复选框清单、“负责人：张三”、张三负责……截止 12月25日、\n以及“标题 - 负责人 - 日期”分段写法。",
      fillSample: "填入示例纪要",
      sampleTitle: "产品周会",
      sampleNotes: "# 产品周会\n日期：2026-12-16\n\n## 待办事项\n- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）\n- [ ] 李四 负责整理测试报告，2026-12-20 前\n- [ ] 更新部署文档 @王五 2026/12/22\n",
      useModel: "使用模型辅助提取（适合自由叙述的纪要，需要已配置对话模型）",
      generatePreview: "生成预览",
      previewing: "解析中…",
      notesRequired: "请先粘贴会议纪要",
      pendingTitle: "待确认的同步草稿",
      pendingMeta: "会议：{meeting} · 草稿 {id} · {time}",
      extractorRules: "规则解析",
      extractorModel: "模型解析",
      cancelMissingLabel: "同时取消本次纪要中未出现的 {n} 条待办（默认保留）",
      confirmSync: "确认同步",
      discardDraft: "丢弃草稿",
      discardConfirm: "确定丢弃这份草稿吗？待办库不会发生变化。",
      confirmed: "同步完成",
      discarded: "已丢弃草稿",
      reportTitle: "处理结果",
      secNew: "新增",
      secUpdated: "更新",
      secUnchanged: "无变化",
      secMissing: "本次纪要未出现（保留原任务）",
      secNone: "本次没有需要同步的变更",
      missingHint: "这些历史待办没有出现在本次纪要中，将保留原任务，不会自动删除。",
      draftMetaLine: "草稿 {id} 尚未写入，确认后才会同步到待办库。",
      // history tab
      historyEmpty: "暂无同步记录",
      meetingsTitle: "已同步的会议",
      draftsTitle: "最近草稿",
      auditSync: "同步写入",
      auditUpdate: "更新待办",
      auditDiscard: "丢弃草稿",
      auditNew: "新增 {n}",
      auditUpdated: "更新 {n}",
      auditUnchanged: "无变化 {n}",
      auditMissing: "未出现保留 {n}",
      auditCancelled: "取消 {n}",
      resetBtn: "清空当前工作区数据",
      resetHint: "演示或复现案例前可先清空本工作区的待办、草稿与同步记录；此操作不可恢复。",
      resetConfirmTitle: "清空当前工作区的全部待办数据？",
      resetConfirmOk: "确认清空",
      resetConfirmCancel: "取消",
      resetDone: "已清空当前工作区数据",
      draftStatusPending: "待确认",
      draftStatusApplied: "已写入",
      draftStatusDiscarded: "已丢弃",
      draftStatusSuperseded: "已被取代",
      meetingRevision: "已同步 {n} 次",
      lastSynced: "最近同步 {time}",
      sampleConfirmedHint: "提示：再次点击「生成预览」并确认同一份纪要，不会重复创建待办。",
    },
    en: {
      title: "Meeting Todo Sync",
      subtitle: "Turn meeting notes into tracked todos: preview, confirm, idempotent sync — revisions only update what changed",
      refresh: "Refresh",
      loading: "Loading…",
      loadFailed: "Failed to load: {error}",
      statOpen: "Open",
      statOverdue: "Overdue",
      statSoon: "Due in 3 days",
      statDone: "Done",
      tabBoard: "Todos",
      tabSync: "Sync from notes",
      tabHistory: "History",
      filterAll: "All",
      filterOpen: "Open",
      filterDone: "Done",
      filterCancelled: "Cancelled",
      filterOwnerAll: "All owners",
      searchPlaceholder: "Search todo titles…",
      exportMd: "Export Markdown",
      exportIcs: "Export ICS",
      exportCsv: "Export CSV",
      exportJson: "Export JSON",
      exportScopeHint: "Export scope: {scope}",
      scopeOpen: "open",
      scopeAll: "all",
      emptyTitle: "No todos yet",
      emptyHint: "Paste meeting notes in “Sync from notes”, or send them to the assistant in chat.",
      goSync: "Paste meeting notes",
      noMatch: "No todos match the current filters",
      markDone: "Mark done",
      reopen: "Reopen",
      cancelTodo: "Cancel",
      cancelConfirm: "Cancel this todo?",
      cancelledTag: "Cancelled",
      overdue: "Overdue",
      duePrefix: "Due",
      ownerNone: "Unassigned",
      priorityHigh: "High",
      priorityMedium: "Medium",
      priorityLow: "Low",
      quotePrefix: "From notes",
      todoUpdated: "Updated {id}",
      statusOpen: "Open",
      statusDone: "Done",
      statusCancelled: "Cancelled",
      // sync tab
      syncIntro: "Paste meeting notes to extract action items and diff them against existing todos. Nothing is written until you confirm the preview.",
      meetingTitlePh: "Meeting title (optional; defaults to the first heading)",
      meetingDatePh: "Meeting date (resolves “next Friday”, “tomorrow”; optional)",
      meetingIdPh: "Meeting id (optional; keep it stable across revisions; derived from the title + meeting date when empty)",
      notesPh: "Paste meeting notes here…\n\nSupports: Markdown tables (Item | Owner | Due | Priority),\n- [ ] checklists, “Owner: Alice”, “Alice to … by 2026-12-25”,\nand “title - owner - date” segments.",
      fillSample: "Fill sample notes",
      sampleTitle: "Weekly sync",
      sampleNotes: "# Weekly sync\nDate: 2026-12-16\n\n## Action Items\n- [ ] 完成登录页联调 - 张三 - 2026-12-25 - high\n- [ ] 整理测试报告 - 李四 - 2026-12-20\n- [ ] 更新部署文档 - 王五 - 2026-12-22\n",
      useModel: "Use the configured model to assist extraction (for free-form notes)",
      generatePreview: "Generate preview",
      previewing: "Parsing…",
      notesRequired: "Paste meeting notes first",
      pendingTitle: "Pending sync draft",
      pendingMeta: "Meeting: {meeting} · Draft {id} · {time}",
      extractorRules: "rules",
      extractorModel: "model",
      cancelMissingLabel: "Also cancel {n} todo(s) missing from this revision (kept by default)",
      confirmSync: "Confirm sync",
      discardDraft: "Discard draft",
      discardConfirm: "Discard this draft? The todo store will not change.",
      confirmed: "Sync complete",
      discarded: "Draft discarded",
      reportTitle: "Result",
      secNew: "New",
      secUpdated: "Updated",
      secUnchanged: "Unchanged",
      secMissing: "Missing from this revision (kept)",
      secNone: "Nothing to sync in this revision",
      missingHint: "These existing todos were not found in the revised notes. They are kept as-is and never deleted automatically.",
      draftMetaLine: "Draft {id} is not written yet. Confirm to apply it to the todo store.",
      // history tab
      historyEmpty: "No sync history yet",
      meetingsTitle: "Synced meetings",
      draftsTitle: "Recent drafts",
      auditSync: "Sync applied",
      auditUpdate: "Todo updated",
      auditDiscard: "Draft discarded",
      auditNew: "new {n}",
      auditUpdated: "updated {n}",
      auditUnchanged: "unchanged {n}",
      auditMissing: "missing kept {n}",
      auditCancelled: "cancelled {n}",
      resetBtn: "Clear workspace data",
      resetHint: "Reset todos, drafts and history for this workspace before a demo or a reproducible case. This cannot be undone.",
      resetConfirmTitle: "Clear all meeting-todo data in this workspace?",
      resetConfirmOk: "Clear",
      resetConfirmCancel: "Cancel",
      resetDone: "Workspace data cleared",
      draftStatusPending: "pending",
      draftStatusApplied: "applied",
      draftStatusDiscarded: "discarded",
      draftStatusSuperseded: "superseded",
      meetingRevision: "synced {n}×",
      lastSynced: "last sync {time}",
      sampleConfirmedHint: "Tip: generating a preview for the same notes again will not create duplicates.",
    },
  };

  function makeT(lang) {
    var dict = TEXT[lang] || TEXT.zh;
    return function (key, values) {
      var text = dict[key];
      if (text === undefined) return key;
      if (values) {
        text = text.replace(/\{(\w+)\}/g, function (_, name) {
          return values[name] !== undefined ? String(values[name]) : "{" + name + "}";
        });
      }
      return text;
    };
  }

  // ---------------------------------------------------------------- tokens

  var FALLBACK = {
    colorText: "#1f2328",
    colorTextSecondary: "#6b7280",
    colorTextTertiary: "#9ca3af",
    colorBgContainer: "#ffffff",
    colorBgLayout: "#f6f7f9",
    colorFillTertiary: "#f3f4f6",
    colorBorderSecondary: "#e5e7eb",
    colorPrimary: "#1677ff",
    colorPrimaryBg: "#e6f4ff",
    colorSuccess: "#389e0d",
    colorSuccessBg: "#f6ffed",
    colorWarning: "#d48806",
    colorWarningBg: "#fffbe6",
    colorError: "#cf1322",
    colorErrorBg: "#fff1f0",
  };

  function useTokens() {
    var tk = null;
    try {
      tk = useAntToken().token;
    } catch (err) {
      tk = null;
    }
    if (!tk) return FALLBACK;
    return {
      colorText: tk.colorText || FALLBACK.colorText,
      colorTextSecondary: tk.colorTextDescription || tk.colorTextSecondary || FALLBACK.colorTextSecondary,
      colorTextTertiary: tk.colorTextTertiary || FALLBACK.colorTextTertiary,
      colorBgContainer: tk.colorBgContainer || FALLBACK.colorBgContainer,
      colorBgLayout: tk.colorBgLayout || FALLBACK.colorBgLayout,
      colorFillTertiary: tk.colorFillTertiary || FALLBACK.colorFillTertiary,
      colorBorderSecondary: tk.colorBorderSecondary || tk.colorBorder || FALLBACK.colorBorderSecondary,
      colorPrimary: tk.colorPrimary || FALLBACK.colorPrimary,
      colorPrimaryBg: tk.colorPrimaryBg || FALLBACK.colorPrimaryBg,
      colorSuccess: tk.colorSuccess || FALLBACK.colorSuccess,
      colorSuccessBg: tk.colorSuccessBg || FALLBACK.colorSuccessBg,
      colorWarning: tk.colorWarning || FALLBACK.colorWarning,
      colorWarningBg: tk.colorWarningBg || FALLBACK.colorWarningBg,
      colorError: tk.colorError || FALLBACK.colorError,
      colorErrorBg: tk.colorErrorBg || FALLBACK.colorErrorBg,
    };
  }

  // ------------------------------------------------------------------- api

  function apiFetch(path, options) {
    options = options || {};
    var init = { method: options.method || "GET", headers: {} };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    var doFetch = typeof host.fetch === "function"
      ? function (p, i) { return host.fetch(p, i); }
      : function (p, i) {
          var token = typeof host.getApiToken === "function" ? host.getApiToken() : "";
          if (token) i.headers.Authorization = "Bearer " + token;
          return fetch(host.getApiUrl(p), i);
        };
    return doFetch(API + path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        if (text) {
          try { data = JSON.parse(text); } catch (err) { data = text; }
        }
        if (!res.ok) {
          var detail = data && data.detail !== undefined ? data.detail : data;
          var msg = typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : "HTTP " + res.status;
          throw new Error(msg);
        }
        return data;
      });
    });
  }

  // ------------------------------------------------------------- utilities

  function priorityLabel(p, t) {
    if (p === "high") return t("priorityHigh");
    if (p === "medium") return t("priorityMedium");
    if (p === "low") return t("priorityLow");
    return "";
  }

  function priorityColor(p) {
    if (p === "high") return "red";
    if (p === "medium") return "orange";
    if (p === "low") return "blue";
    return "default";
  }

  var FIELD_NAMES = {
    title: { zh: "标题", en: "Title" },
    owner: { zh: "负责人", en: "Owner" },
    due_date: { zh: "截止", en: "Due" },
    priority: { zh: "优先级", en: "Priority" },
    status: { zh: "状态", en: "Status" },
  };

  function fieldDisplay(field, value, t) {
    if (field === "priority") return priorityLabel(value, t) || "—";
    if (field === "status") {
      if (value === "done") return t("statusDone");
      if (value === "cancelled") return t("statusCancelled");
      return t("statusOpen");
    }
    if (field === "owner") return value || t("ownerNone");
    if (field === "due_date") return value || "—";
    return value === undefined || value === null || value === "" ? "—" : String(value);
  }

  function statusLabel(s, t) {
    if (s === "done") return t("statusDone");
    if (s === "cancelled") return t("statusCancelled");
    return t("statusOpen");
  }

  function shortTime(value) {
    if (!value) return "";
    return String(value).replace("T", " ").replace(/\+08:00$/, "");
  }

  function downloadExport(fmt, status, t) {
    var path = API + "/export/" + fmt + "?status=" + encodeURIComponent(status || "open");
    var doFetch = typeof host.fetch === "function"
      ? function (p) { return host.fetch(p, {}); }
      : function (p) {
          var token = typeof host.getApiToken === "function" ? host.getApiToken() : "";
          return fetch(host.getApiUrl(p), { headers: token ? { Authorization: "Bearer " + token } : {} });
        };
    doFetch(path)
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.blob();
      })
      .then(function (blob) {
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = "meeting-todos-" + (status || "open") + "." + (fmt === "markdown" ? "md" : fmt);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        setTimeout(function () { URL.revokeObjectURL(url); }, 3000);
      })
      .catch(function (err) {
        if (message) message.error(String(err && err.message ? err.message : err));
      });
  }

  // ------------------------------------------------------------- components

  function DiffView(props) {
    var draft = props.draft;
    var t = props.t;
    var tk = props.tk;
    var changes = (draft && draft.changes_preview) || {};
    var newItems = changes["new"] || [];
    var updated = changes.updated || [];
    var unchanged = changes.unchanged || [];
    var missing = changes.missing || [];

    function sectionShell(title, count, color, children, hint) {
      return h(
        "div",
        { style: { marginTop: 14 } },
        h(
          "div",
          { style: { display: "flex", alignItems: "center", gap: 8, marginBottom: 8 } },
          h("span", { style: { fontWeight: 600, fontSize: 14 } }, title),
          h(Tag, { color: color, style: { marginRight: 0 } }, String(count)),
        ),
        hint ? h("div", { style: { fontSize: 12, color: tk.colorTextTertiary, marginBottom: 6 } }, hint) : null,
        children,
      );
    }

    function quoteLine(quote) {
      if (!quote) return null;
      return h(
        "div",
        {
          style: {
            fontSize: 12,
            color: tk.colorTextTertiary,
            marginTop: 2,
            paddingLeft: 8,
            borderLeft: "2px solid " + tk.colorBorderSecondary,
            whiteSpace: "pre-wrap",
            wordBreak: "break-word",
          },
        },
        quote,
      );
    }

    var blocks = [];

    if (newItems.length) {
      blocks.push(
        h(
          React.Fragment,
          { key: "new" },
          sectionShell(
            t("secNew"),
            newItems.length,
            "green",
            newItems.map(function (item, index) {
              return h(
                "div",
                {
                  key: "n" + index,
                  style: {
                    background: tk.colorSuccessBg,
                    border: "1px solid " + tk.colorBorderSecondary,
                    borderRadius: 10,
                    padding: "10px 12px",
                    marginBottom: 8,
                  },
                },
                h(
                  "div",
                  { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 } },
                  h("span", { style: { fontWeight: 600 } }, item.title),
                  item.owner ? h(Tag, { style: { marginRight: 0 } }, item.owner) : null,
                  item.due_date ? h(Tag, { color: "blue", style: { marginRight: 0 } }, t("duePrefix") + " " + item.due_date) : null,
                  item.priority && item.priority !== "none"
                    ? h(Tag, { color: priorityColor(item.priority), style: { marginRight: 0 } }, priorityLabel(item.priority, t))
                    : null,
                  item.status === "done" ? h(Tag, { color: "green", style: { marginRight: 0 } }, t("statusDone")) : null,
                ),
                quoteLine(item.quote),
              );
            }),
          ),
        ),
      );
    }

    if (updated.length) {
      blocks.push(
        h(
          React.Fragment,
          { key: "upd" },
          sectionShell(
            t("secUpdated"),
            updated.length,
            "blue",
            updated.map(function (entry, index) {
              var diffKeys = Object.keys(entry.changes || {});
              return h(
                "div",
                {
                  key: "u" + index,
                  style: {
                    background: tk.colorPrimaryBg,
                    border: "1px solid " + tk.colorBorderSecondary,
                    borderRadius: 10,
                    padding: "10px 12px",
                    marginBottom: 8,
                  },
                },
                h(
                  "div",
                  { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 } },
                  h(Tag, { color: "default", style: { marginRight: 0 } }, entry.todo_id),
                  h("span", { style: { fontWeight: 600 } }, entry.title),
                ),
                h(
                  "div",
                  { style: { marginTop: 6, display: "flex", flexDirection: "column", gap: 4 } },
                  diffKeys.map(function (field) {
                    var change = entry.changes[field] || {};
                    var label = FIELD_NAMES[field] ? FIELD_NAMES[field][props.lang] : field;
                    return h(
                      "div",
                      { key: field, style: { fontSize: 13, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 } },
                      h("span", { style: { color: tk.colorTextSecondary } }, label + "："),
                      h("span", { style: { textDecoration: "line-through", color: tk.colorTextTertiary } }, fieldDisplay(field, change.from, t)),
                      h("span", { style: { color: tk.colorTextTertiary } }, "→"),
                      h("span", { style: { fontWeight: 600, color: tk.colorText } }, fieldDisplay(field, change.to, t)),
                    );
                  }),
                ),
                quoteLine(entry.quote),
              );
            }),
          ),
        ),
      );
    }

    if (unchanged.length) {
      blocks.push(
        h(
          React.Fragment,
          { key: "same" },
          sectionShell(
            t("secUnchanged"),
            unchanged.length,
            "default",
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: 6 } },
              unchanged.map(function (entry) {
                return h(Tag, { key: entry.todo_id, style: { marginRight: 0 } }, entry.todo_id + " " + entry.title);
              }),
            ),
          ),
        ),
      );
    }

    if (missing.length) {
      blocks.push(
        h(
          React.Fragment,
          { key: "miss" },
          sectionShell(
            t("secMissing"),
            missing.length,
            "gold",
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: 6 } },
              missing.map(function (entry) {
                return h(Tag, { key: entry.todo_id, color: "gold", style: { marginRight: 0 } }, entry.todo_id + " " + entry.title);
              }),
            ),
            t("missingHint"),
          ),
        ),
      );
    }

    if (!blocks.length) {
      blocks.push(
        h("div", { key: "none", style: { marginTop: 12, color: tk.colorTextSecondary, fontSize: 13 } }, t("secNone")),
      );
    }

    return h("div", null, blocks);
  }

  function TodoCard(props) {
    var todo = props.todo;
    var today = props.today;
    var t = props.t;
    var tk = props.tk;
    var onUpdate = props.onUpdate;
    var done = todo.status === "done";
    var cancelled = todo.status === "cancelled";
    var overdue = todo.status === "open" && todo.due_date && todo.due_date < today;
    var dotColor = done ? tk.colorSuccess : cancelled ? tk.colorTextTertiary : overdue ? tk.colorError : tk.colorPrimary;

    return h(
      "div",
      {
        style: {
          background: tk.colorBgContainer,
          border: "1px solid " + tk.colorBorderSecondary,
          borderRadius: 12,
          padding: "12px 14px",
          marginBottom: 10,
          display: "flex",
          gap: 12,
          alignItems: "flex-start",
          opacity: cancelled ? 0.65 : 1,
        },
      },
      h(
        "div",
        { style: { paddingTop: 2 } },
        h(Checkbox, {
          checked: done,
          disabled: cancelled,
          onChange: function (event) {
            onUpdate(todo.id, { status: event.target.checked ? "done" : "open" });
          },
        }),
      ),
      h(
        "div",
        { style: { flex: 1, minWidth: 0 } },
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 } },
          h("span", { style: { width: 8, height: 8, borderRadius: "50%", background: dotColor, display: "inline-block" } }),
          h(
            "span",
            { style: { fontSize: 12, color: tk.colorTextTertiary, fontVariantNumeric: "tabular-nums" } },
            todo.id,
          ),
          h(
            "span",
            {
              style: {
                fontWeight: 600,
                fontSize: 15,
                textDecoration: done || cancelled ? "line-through" : "none",
                color: cancelled ? tk.colorTextTertiary : tk.colorText,
                wordBreak: "break-word",
              },
            },
            todo.title,
          ),
          todo.priority && todo.priority !== "none"
            ? h(Tag, { color: priorityColor(todo.priority), style: { marginRight: 0 } }, priorityLabel(todo.priority, t))
            : null,
          overdue ? h(Tag, { color: "error", style: { marginRight: 0 } }, t("overdue")) : null,
          cancelled ? h(Tag, { style: { marginRight: 0 } }, t("cancelledTag")) : null,
        ),
        h(
          "div",
          { style: { marginTop: 6, display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" } },
          h(Tag, { style: { marginRight: 0 } }, "👤 " + (todo.owner || t("ownerNone"))),
          todo.due_date
            ? h(Tag, { color: overdue ? "error" : "blue", style: { marginRight: 0 } }, "📅 " + t("duePrefix") + " " + todo.due_date)
            : null,
          todo.meeting_title
            ? h(Tag, { color: "purple", style: { marginRight: 0 } }, "🗂 " + todo.meeting_title)
            : null,
        ),
        todo.source_quote
          ? h(
              "div",
              {
                style: {
                  marginTop: 8,
                  fontSize: 12,
                  color: tk.colorTextTertiary,
                  paddingLeft: 8,
                  borderLeft: "2px solid " + tk.colorBorderSecondary,
                  whiteSpace: "pre-wrap",
                  wordBreak: "break-word",
                },
              },
              t("quotePrefix") + "：" + todo.source_quote,
            )
          : null,
      ),
      h(
        "div",
        { style: { display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" } },
        done || cancelled
          ? h(
              Button,
              { size: "small", type: "link", onClick: function () { onUpdate(todo.id, { status: "open" }); } },
              t("reopen"),
            )
          : h(
              Button,
              { size: "small", type: "link", onClick: function () { onUpdate(todo.id, { status: "done" }); } },
              t("markDone"),
            ),
        !cancelled && !done
          ? h(
              Popconfirm,
              {
                title: t("cancelConfirm"),
                onConfirm: function () { onUpdate(todo.id, { status: "cancelled" }); },
              },
              h(Button, { size: "small", type: "link", danger: true }, t("cancelTodo")),
            )
          : null,
      ),
    );
  }

  function StatChip(props) {
    var tk = props.tk;
    return h(
      "div",
      {
        style: {
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          minWidth: 86,
          padding: "8px 12px",
          borderRadius: 12,
          background: props.bg || tk.colorFillTertiary,
          border: "1px solid " + tk.colorBorderSecondary,
        },
      },
      h("span", { style: { fontSize: 20, fontWeight: 700, color: props.color || tk.colorText, lineHeight: 1.2 } }, String(props.value)),
      h("span", { style: { fontSize: 12, color: tk.colorTextSecondary } }, props.label),
    );
  }

  function plainReport(text) {
    return String(text || "")
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/^#{1,6}\s*/gm, "")
      .replace(/^```.*$/gm, "")
      .trim();
  }

  function ReportBox(props) {
    var tk = props.tk;
    return h(
      Alert,
      {
        type: props.type || "info",
        showIcon: true,
        style: { marginBottom: 16, whiteSpace: "pre-wrap", wordBreak: "break-word" },
        message: props.title || null,
        description: h("div", { style: { fontSize: 13, lineHeight: 1.7, color: tk.colorText } }, plainReport(props.text)),
      },
    );
  }

  function HistoryView(props) {
    var data = props.data;
    var t = props.t;
    var tk = props.tk;
    var history = (data && data.history) || [];
    var meetings = (data && data.meetings) || [];
    var drafts = (data && data.recent_drafts) || [];

    function auditLine(entry) {
      var label = entry.action === "sync_applied" ? t("auditSync") : entry.action === "todo_updated" ? t("auditUpdate") : entry.action === "draft_discarded" ? t("auditDiscard") : entry.action;
      var detail = "";
      if (entry.action === "sync_applied") {
        var auditParts = [t("auditNew", { n: entry["new"] || 0 }), t("auditUpdated", { n: entry.updated || 0 })];
        if (entry.cancelled) auditParts.push(t("auditCancelled", { n: entry.cancelled }));
        auditParts.push(t("auditUnchanged", { n: entry.unchanged || 0 }), t("auditMissing", { n: entry.missing_kept || 0 }));
        detail = "「" + (entry.meeting_title || entry.meeting_id || "") + "」（" + (entry.draft_id || "") + "）· " + auditParts.join(" · ");
      } else if (entry.action === "todo_updated") {
        var parts = [];
        var changes = entry.changes || {};
        Object.keys(changes).forEach(function (field) {
          var label2 = FIELD_NAMES[field] ? FIELD_NAMES[field][props.lang] : field;
          parts.push(label2 + " " + fieldDisplay(field, changes[field].from, t) + " → " + fieldDisplay(field, changes[field].to, t));
        });
        detail = (entry.todo_id || "") + "「" + (entry.title || "") + "」" + parts.join("；");
      } else if (entry.action === "draft_discarded") {
        detail = (entry.draft_id || "") + " · " + (entry.meeting_id || "");
      }
      return h(
        "div",
        {
          key: entry.seq,
          style: {
            display: "flex",
            gap: 10,
            padding: "10px 0",
            borderBottom: "1px solid " + tk.colorBorderSecondary,
            fontSize: 13,
            alignItems: "baseline",
          },
        },
        h("span", { style: { color: tk.colorTextTertiary, fontVariantNumeric: "tabular-nums", minWidth: 34 } }, "#" + entry.seq),
        h(Tag, { style: { marginRight: 0 } }, label),
        h("span", { style: { flex: 1, wordBreak: "break-word" } }, detail),
        h("span", { style: { color: tk.colorTextTertiary, fontSize: 12, whiteSpace: "nowrap" } }, shortTime(entry.at)),
      );
    }

    function card(title, children, extra) {
      return h(
        "div",
        {
          style: {
            background: tk.colorBgContainer,
            border: "1px solid " + tk.colorBorderSecondary,
            borderRadius: 14,
            padding: "14px 16px",
            marginBottom: 16,
          },
        },
        h(
          "div",
          { style: { display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 } },
          h("div", { style: { fontWeight: 600, fontSize: 15 } }, title),
          extra || null,
        ),
        children,
      );
    }

    return h(
      "div",
      null,
      card(
        t("tabHistory"),
        history.length
          ? h("div", null, history.map(auditLine))
          : h("div", { style: { color: tk.colorTextTertiary, fontSize: 13, padding: "8px 0" } }, t("historyEmpty")),
      ),
      card(
        t("meetingsTitle"),
        meetings.length
          ? meetings.map(function (meeting) {
              return h(
                "div",
                {
                  key: meeting.id,
                  style: {
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 8,
                    alignItems: "center",
                    padding: "8px 0",
                    borderBottom: "1px solid " + tk.colorBorderSecondary,
                    fontSize: 13,
                  },
                },
                h("span", { style: { fontWeight: 600 } }, meeting.title || meeting.id),
                h(Tag, { style: { marginRight: 0 } }, meeting.id),
                h(Tag, { color: "green", style: { marginRight: 0 } }, t("meetingRevision", { n: meeting.revision || 0 })),
                h("span", { style: { color: tk.colorTextTertiary, fontSize: 12 } }, t("lastSynced", { time: shortTime(meeting.last_synced_at) })),
              );
            })
          : h("div", { style: { color: tk.colorTextTertiary, fontSize: 13, padding: "8px 0" } }, t("historyEmpty")),
      ),
      card(
        t("draftsTitle"),
        drafts.length
          ? drafts.map(function (draft) {
              var statusText =
                draft.status === "applied" ? t("draftStatusApplied") :
                draft.status === "discarded" ? t("draftStatusDiscarded") :
                draft.status === "superseded" ? t("draftStatusSuperseded") : t("draftStatusPending");
              var color = draft.status === "applied" ? "green" : draft.status === "pending" ? "orange" : "default";
              return h(
                "div",
                {
                  key: draft.id,
                  style: {
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 8,
                    alignItems: "center",
                    padding: "8px 0",
                    borderBottom: "1px solid " + tk.colorBorderSecondary,
                    fontSize: 13,
                  },
                },
                h("span", { style: { fontWeight: 600 } }, draft.id),
                h("span", null, draft.meeting_title || draft.meeting_id),
                h(Tag, { color: color, style: { marginRight: 0 } }, statusText),
                h("span", { style: { color: tk.colorTextTertiary, fontSize: 12 } }, shortTime(draft.created_at)),
              );
            })
          : h("div", { style: { color: tk.colorTextTertiary, fontSize: 13, padding: "8px 0" } }, t("historyEmpty")),
      ),
      card(
        t("resetBtn"),
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", justifyContent: "space-between" } },
          h("span", { style: { fontSize: 13, color: tk.colorTextSecondary, maxWidth: 620 } }, t("resetHint")),
          h(
            Button,
            {
              danger: true,
              onClick: function () {
                Modal.confirm({
                  title: t("resetConfirmTitle"),
                  okText: t("resetConfirmOk"),
                  okButtonProps: { danger: true },
                  cancelText: t("resetConfirmCancel"),
                  onOk: function () {
                    return apiFetch("/reset", { method: "POST", body: { confirm: true } })
                      .then(function () {
                        if (message) message.success(t("resetDone"));
                        props.onChanged();
                      })
                      .catch(function (err) {
                        if (message) message.error(String(err && err.message ? err.message : err));
                        throw err;
                      });
                  },
                });
              },
            },
            t("resetBtn"),
          ),
        ),
      ),
    );
  }

  // ------------------------------------------------------------------- main

  function MeetingTodoApp() {
    var locale = useHostLocale();
    var lang = String(locale || "zh").toLowerCase().indexOf("en") === 0 ? "en" : "zh";
    var t = React.useMemo(function () { return makeT(lang); }, [lang]);
    var tk = useTokens();

    var tabState = React.useState("board");
    var tab = tabState[0], setTab = tabState[1];
    var dataState = React.useState(null);
    var data = dataState[0], setData = dataState[1];
    var loadingState = React.useState(true);
    var loading = loadingState[0], setLoading = loadingState[1];
    var errorState = React.useState("");
    var error = errorState[0], setError = errorState[1];

    var statusFilterState = React.useState("open");
    var statusFilter = statusFilterState[0], setStatusFilter = statusFilterState[1];
    var ownerFilterState = React.useState("");
    var ownerFilter = ownerFilterState[0], setOwnerFilter = ownerFilterState[1];
    var searchState = React.useState("");
    var search = searchState[0], setSearch = searchState[1];

    var notesState = React.useState("");
    var notes = notesState[0], setNotes = notesState[1];
    var meetingTitleState = React.useState("");
    var meetingTitle = meetingTitleState[0], setMeetingTitle = meetingTitleState[1];
    var meetingDateState = React.useState("");
    var meetingDate = meetingDateState[0], setMeetingDate = meetingDateState[1];
    var meetingIdState = React.useState("");
    var meetingId = meetingIdState[0], setMeetingId = meetingIdState[1];
    var useModelState = React.useState(false);
    var useModel = useModelState[0], setUseModel = useModelState[1];
    var busyState = React.useState("");
    var busy = busyState[0], setBusy = busyState[1];
    var reportState = React.useState(null);
    var report = reportState[0], setReport = reportState[1];
    var cancelMissingState = React.useState(false);
    var cancelMissing = cancelMissingState[0], setCancelMissing = cancelMissingState[1];

    var load = React.useCallback(function () {
      setLoading(true);
      return apiFetch("/state", { method: "GET" })
        .then(function (snapshot) {
          setData(snapshot);
          setError("");
        })
        .catch(function (err) {
          setError(t("loadFailed", { error: String(err && err.message ? err.message : err) }));
        })
        .then(function () { setLoading(false); });
    }, [t]);

    React.useEffect(function () {
      load();
    }, [load]);

    function notifyError(err) {
      var text = String(err && err.message ? err.message : err);
      if (message) message.error(text);
      return text;
    }

    function updateTodo(todoId, patch) {
      return apiFetch("/todos/" + encodeURIComponent(todoId), { method: "POST", body: patch })
        .then(function (res) {
          if (message) message.success(t("todoUpdated", { id: todoId }));
          return load();
        })
        .catch(notifyError);
    }

    function submitPreview() {
      if (!notes.trim()) {
        if (message) message.warning(t("notesRequired"));
        return;
      }
      setBusy("extract");
      setReport(null);
      apiFetch("/extract", {
        method: "POST",
        body: {
          notes: notes,
          meeting_title: meetingTitle || undefined,
          meeting_date: meetingDate || undefined,
          meeting_id: meetingId || undefined,
          use_model: !!useModel,
        },
      })
        .then(function (res) {
          if (!res.created) {
            setReport({ type: "info", text: res.report });
          }
          return load();
        })
        .catch(notifyError)
        .then(function () { setBusy(""); });
    }

    function confirmDraft(draftId, alsoCancelMissing) {
      setBusy("confirm");
      apiFetch("/confirm", { method: "POST", body: { draft_id: draftId || undefined, cancel_missing: !!alsoCancelMissing } })
        .then(function (res) {
          if (message) message.success(t("confirmed"));
          setReport({ type: "success", text: res.report, hint: t("sampleConfirmedHint") });
          return load();
        })
        .catch(notifyError)
        .then(function () { setBusy(""); });
    }

    function discardDraft(draftId) {
      setBusy("discard");
      apiFetch("/discard", { method: "POST", body: { draft_id: draftId || undefined } })
        .then(function () {
          if (message) message.success(t("discarded"));
          return load();
        })
        .catch(notifyError)
        .then(function () { setBusy(""); });
    }

    function fillSample() {
      setNotes(t("sampleNotes"));
      setMeetingTitle(t("sampleTitle"));
      setMeetingDate("2026-12-16");
      setMeetingId("");
    }

    var pendingDraft = data && data.pending_draft ? data.pending_draft : null;
    var pendingDraftId = pendingDraft ? pendingDraft.id : "";
    React.useEffect(function () { setCancelMissing(false); }, [pendingDraftId]);
    var stats = (data && data.stats) || { open: 0, done: 0, overdue: 0, due_soon: 0, total: 0 };
    var allTodos = (data && data.todos) || [];

    var owners = [];
    allTodos.forEach(function (todo) {
      if (todo.owner && owners.indexOf(todo.owner) < 0) owners.push(todo.owner);
    });

    var filtered = allTodos.filter(function (todo) {
      if (statusFilter !== "all" && todo.status !== statusFilter) return false;
      if (ownerFilter && todo.owner !== ownerFilter) return false;
      if (search.trim()) {
        var key = search.trim().toLowerCase();
        var hay = (todo.title + " " + (todo.owner || "") + " " + todo.id + " " + (todo.meeting_title || "")).toLowerCase();
        if (hay.indexOf(key) < 0) return false;
      }
      return true;
    });

    var exportStatus = statusFilter === "open" ? "open" : "all";

    var header = h(
      "div",
      { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12, marginBottom: 6 } },
      h(
        "div",
        { style: { display: "flex", alignItems: "center", gap: 10, flex: "1 1 320px", minWidth: 0 } },
        h(
          "div",
          {
            style: {
              width: 40,
              height: 40,
              borderRadius: 12,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 22,
              background: tk.colorPrimaryBg,
            },
          },
          "✅",
        ),
        h(
          "div",
          { style: { minWidth: 0 } },
          h("div", { style: { fontSize: 18, fontWeight: 700, color: tk.colorText } }, t("title")),
          h("div", { style: { fontSize: 12.5, color: tk.colorTextSecondary } }, t("subtitle")),
        ),
      ),
      h(
        "div",
        { style: { display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" } },
        h(StatChip, { value: stats.open, label: t("statOpen"), tk: tk, color: tk.colorPrimary }),
        h(StatChip, { value: stats.overdue, label: t("statOverdue"), tk: tk, color: stats.overdue ? tk.colorError : tk.colorText, bg: stats.overdue ? tk.colorErrorBg : tk.colorFillTertiary }),
        h(StatChip, { value: stats.due_soon, label: t("statSoon"), tk: tk, color: stats.due_soon ? tk.colorWarning : tk.colorText }),
        h(StatChip, { value: stats.done, label: t("statDone"), tk: tk, color: tk.colorSuccess }),
        h(Button, { onClick: load, loading: loading && !data }, t("refresh")),
      ),
    );

    var pendingBanner = pendingDraft
      ? h(
          "div",
          {
            style: {
              background: tk.colorWarningBg,
              border: "1px solid " + tk.colorBorderSecondary,
              borderRadius: 14,
              padding: "12px 16px",
              margin: "14px 0 4px",
            },
          },
          h(
            "div",
            { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, justifyContent: "space-between" } },
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" } },
              h("span", { style: { fontWeight: 700, fontSize: 14 } }, "⏳ " + t("pendingTitle")),
              h(Tag, { color: "orange", style: { marginRight: 0 } }, pendingDraft.id),
              h("span", { style: { fontSize: 13, color: tk.colorTextSecondary } },
                t("pendingMeta", { meeting: pendingDraft.meeting_title || pendingDraft.meeting_id, id: pendingDraft.id, time: shortTime(pendingDraft.created_at) }),
              ),
            ),
            h(
              "div",
              { style: { display: "flex", gap: 8 } },
              h(
                Button,
                { size: "small", onClick: function () { setTab("sync"); } },
                t("tabSync"),
              ),
              h(
                Popconfirm,
                {
                  title: t("discardConfirm"),
                  onConfirm: function () { discardDraft(pendingDraft.id); },
                },
                h(Button, { size: "small", loading: busy === "discard" }, t("discardDraft")),
              ),
              h(
                Button,
                { size: "small", type: "primary", loading: busy === "confirm", onClick: function () { confirmDraft(pendingDraft.id); } },
                t("confirmSync"),
              ),
            ),
          ),
        )
      : null;

    // ---- board tab
    var boardTab = h(
      "div",
      null,
      h(
        "div",
        {
          style: {
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            alignItems: "center",
            justifyContent: "space-between",
            marginBottom: 14,
          },
        },
        h(
          Radio.Group,
          {
            value: statusFilter,
            onChange: function (event) { setStatusFilter(event.target.value); },
            optionType: "button",
            buttonStyle: "solid",
          },
          h(Radio.Button, { value: "open" }, t("filterOpen") + " (" + stats.open + ")"),
          h(Radio.Button, { value: "done" }, t("filterDone") + " (" + stats.done + ")"),
          h(Radio.Button, { value: "cancelled" }, t("filterCancelled")),
          h(Radio.Button, { value: "all" }, t("filterAll")),
        ),
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" } },
          h(Select, {
            value: ownerFilter || "__all__",
            style: { minWidth: 140 },
            onChange: function (value) { setOwnerFilter(value === "__all__" ? "" : value); },
            options: [{ value: "__all__", label: t("filterOwnerAll") }].concat(
              owners.map(function (owner) { return { value: owner, label: owner }; }),
            ),
          }),
          h(Input, {
            value: search,
            allowClear: true,
            style: { width: 190 },
            placeholder: t("searchPlaceholder"),
            onChange: function (event) { setSearch(event.target.value); },
          }),
        ),
      ),
      h(
        "div",
        {
          style: {
            display: "flex",
            flexWrap: "wrap",
            gap: 8,
            alignItems: "center",
            marginBottom: 14,
            padding: "8px 12px",
            borderRadius: 12,
            background: tk.colorFillTertiary,
          },
        },
        h("span", { style: { fontSize: 12.5, color: tk.colorTextSecondary } },
          "📤 " + t("exportScopeHint", { scope: exportStatus === "open" ? t("scopeOpen") : t("scopeAll") }),
        ),
        h(Button, { size: "small", onClick: function () { downloadExport("markdown", exportStatus, t); } }, t("exportMd")),
        h(Button, { size: "small", onClick: function () { downloadExport("ics", exportStatus, t); } }, t("exportIcs")),
        h(Button, { size: "small", onClick: function () { downloadExport("csv", exportStatus, t); } }, t("exportCsv")),
        h(Button, { size: "small", onClick: function () { downloadExport("json", exportStatus, t); } }, t("exportJson")),
      ),
      filtered.length
        ? h(
            "div",
            null,
            filtered.map(function (todo) {
              return h(TodoCard, {
                key: todo.id,
                todo: todo,
                today: (data && data.today) || "",
                t: t,
                tk: tk,
                onUpdate: updateTodo,
              });
            }),
          )
        : allTodos.length
          ? h("div", { style: { padding: "40px 0" } }, h(Empty, { description: t("noMatch") }))
          : h(
              "div",
              { style: { padding: "40px 0" } },
              h(Empty, {
                description: h(
                  "div",
                  null,
                  h("div", { style: { fontWeight: 600, marginBottom: 4 } }, t("emptyTitle")),
                  h("div", { style: { fontSize: 13, color: tk.colorTextSecondary } }, t("emptyHint")),
                ),
              }, h(Button, { type: "primary", onClick: function () { setTab("sync"); } }, t("goSync"))),
            ),
    );

    // ---- sync tab
    var draftForDiff = pendingDraft;
    var draftMissing = (draftForDiff && draftForDiff.changes_preview && draftForDiff.changes_preview.missing) || [];
    var syncTab = h(
      "div",
      null,
      h("div", { style: { fontSize: 13.5, color: tk.colorTextSecondary, marginBottom: 12 } }, t("syncIntro")),
      h(
        "div",
        {
          style: {
            background: tk.colorBgContainer,
            border: "1px solid " + tk.colorBorderSecondary,
            borderRadius: 14,
            padding: "14px 16px",
          },
        },
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 10 } },
          h(Input, {
            value: meetingTitle,
            onChange: function (event) { setMeetingTitle(event.target.value); },
            placeholder: t("meetingTitlePh"),
            style: { flex: "1 1 220px", minWidth: 180 },
          }),
          h(Input, {
            value: meetingDate,
            type: "date",
            onChange: function (event) { setMeetingDate(event.target.value); },
            style: { width: 170 },
            title: t("meetingDatePh"),
          }),
          h(Input, {
            value: meetingId,
            onChange: function (event) { setMeetingId(event.target.value); },
            placeholder: t("meetingIdPh"),
            style: { flex: "1 1 240px", minWidth: 180 },
          }),
        ),
        h(TextArea, {
          value: notes,
          onChange: function (event) { setNotes(event.target.value); },
          placeholder: t("notesPh"),
          rows: 10,
          style: { fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", fontSize: 13 },
        }),
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center", justifyContent: "space-between", marginTop: 12 } },
          h(
            "div",
            { style: { display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" } },
            h(Button, { size: "small", onClick: fillSample }, t("fillSample")),
            h(
              Checkbox,
              { checked: useModel, onChange: function (event) { setUseModel(event.target.checked); } },
              t("useModel"),
            ),
          ),
          h(
            Button,
            { type: "primary", loading: busy === "extract", onClick: submitPreview },
            busy === "extract" ? t("previewing") : t("generatePreview"),
          ),
        ),
      ),
      report
        ? h(
            "div",
            { style: { marginTop: 16 } },
            h(ReportBox, {
              type: report.type || "info",
              title: t("reportTitle"),
              text: report.text,
              tk: tk,
            }),
          )
        : null,
      draftForDiff
        ? h(
            "div",
            {
              style: {
                marginTop: 16,
                background: tk.colorBgContainer,
                border: "1px solid " + tk.colorPrimary,
                borderRadius: 14,
                padding: "14px 16px",
              },
            },
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center", justifyContent: "space-between" } },
              h(
                "div",
                null,
                h("div", { style: { fontWeight: 700, fontSize: 15 } }, "⏳ " + t("pendingTitle") + " · " + draftForDiff.id),
                h("div", { style: { fontSize: 12.5, color: tk.colorTextSecondary } },
                  t("pendingMeta", { meeting: draftForDiff.meeting_title || draftForDiff.meeting_id, id: draftForDiff.id, time: shortTime(draftForDiff.created_at) }) + " · " +
                  (draftForDiff.extractor === "model" ? t("extractorModel") : t("extractorRules")),
                ),
              ),
              h(
                "div",
                { style: { display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" } },
                draftMissing.length
                  ? h(
                      Checkbox,
                      { checked: cancelMissing, onChange: function (event) { setCancelMissing(event.target.checked); } },
                      t("cancelMissingLabel", { n: draftMissing.length }),
                    )
                  : null,
                h(
                  Popconfirm,
                  { title: t("discardConfirm"), onConfirm: function () { discardDraft(draftForDiff.id); } },
                  h(Button, { loading: busy === "discard" }, t("discardDraft")),
                ),
                h(
                  Button,
                  { type: "primary", loading: busy === "confirm", onClick: function () { confirmDraft(draftForDiff.id, cancelMissing); } },
                  t("confirmSync"),
                ),
              ),
            ),
            h("div", { style: { fontSize: 12.5, color: tk.colorTextTertiary, marginTop: 6 } }, t("draftMetaLine", { id: draftForDiff.id })),
            h(DiffView, { draft: draftForDiff, t: t, tk: tk, lang: lang }),
          )
        : null,
    );

    // ---- tabs
    var tabs = h(Tabs, {
      activeKey: tab,
      onChange: setTab,
      items: [
        { key: "board", label: t("tabBoard"), children: boardTab },
        { key: "sync", label: t("tabSync") + (pendingDraft ? " (" + pendingDraft.id + ")" : ""), children: syncTab },
        {
          key: "history",
          label: t("tabHistory"),
          children: data ? h(HistoryView, { data: data, t: t, tk: tk, lang: lang, onChanged: load }) : null,
        },
      ],
    });

    return h(
      "div",
      {
        style: {
          minHeight: "100%",
          padding: "18px 22px 40px",
          background: tk.colorBgLayout,
          color: tk.colorText,
          boxSizing: "border-box",
        },
      },
      h("div", { style: { maxWidth: 1120, margin: "0 auto" } }, header, error ? h("div", { style: { marginTop: 12 } }, h(Alert, { type: "error", showIcon: true, message: error })) : null, pendingBanner, h("div", { style: { marginTop: 10 } }, loading && !data ? h("div", { style: { padding: 60, textAlign: "center" } }, h(Spin, { tip: t("loading") }, h("div", { style: { height: 24 } }))) : tabs)),
    );
  }

  QwenPaw.registerRoutes(PLUGIN_ID, [
    {
      path: "/apps/meeting-todo-sync",
      component: MeetingTodoApp,
      label: "会后待办",
      icon: "✅",
    },
  ]);
  console.info("[meeting-todo-sync] registered route /apps/meeting-todo-sync");
})();
