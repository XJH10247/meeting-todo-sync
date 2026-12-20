# Meeting Todo Sync · 会后待办协同助手

> QwenPaw feature-extension plugin (public SDK 1.2.0 · QwenPaw ≥ 2.3.1)  
> Turn meeting notes into tracked todos: **preview first, confirm to write, idempotent sync; revisions only update what changed.**

After a meeting, action items are buried in the notes: who owns what, by when, how important. People copy them into a task tool by hand — and when the notes are revised (one deadline changes), they reconcile everything again. This plugin puts that loop inside QwenPaw: extract action items → diff against existing todos and **preview** → write only after **confirmation** → **idempotently** sync into a workspace todo store → **revised notes update only the changed fields**. It also ships a console board and Markdown / ICS / CSV / JSON export.

- Deterministic local rule parser: **no external dependencies, no API keys, no network** needed for the whole core flow — reproducible results.
- Optional model-assisted extraction (`use_model=true`) reuses the workspace's configured chat model for free-form notes; any failure falls back to rule parsing.

## Features

| Capability | Details |
| --- | --- |
| Extraction | Markdown tables, `- [ ]` checklists, bullet/numbered lists, segmented `title - owner - date - priority` lines, nested field bullets, natural Chinese/English sentences. Captures title, owner, due date, priority, status and keeps the source quote. |
| Diff preview | Every sync first creates a draft: **new / updated (field-level from → to) / unchanged / missing from this revision**. Nothing is written before confirmation. |
| Idempotent confirm | Re-confirming a draft never writes twice; re-importing identical notes reports “already synced”; revised notes only update changed fields and keep the total count. |
| Revisions | Notes are grouped into one meeting by meeting id (derived from the title + meeting date by default, so same-title weekly meetings on different dates stay separate); normalized + fuzzy title matching detects deadline changes, reassignment, priority changes and completed flags; **existing todos missing from a revision are kept by default, never auto-deleted**, and can be cancelled at confirmation time with `cancel_missing`. |
| Todo management | List (status/owner/meeting/keyword/due-before), mark done / reopen / cancel, change due date, priority, owner — every change is recorded. |
| Export | Markdown checklist, ICS calendar (RFC 5545: escaping + 75-octet folding), CSV (UTF-8 BOM), JSON. |
| 6 agent tools | `meeting_todo_preview`, `meeting_todo_confirm`, `meeting_todo_list`, `meeting_todo_update`, `meeting_todo_export`, `meeting_todo_history`. |
| `/todos` command | list / confirm / discard / complete / reopen / cancel / export / history / reset / help — no model call needed. |
| Console page | App Center → 会后待办 (`/apps/meeting-todo-sync`): paste notes, review diff cards, confirm, filter todos, export, view history and reset the workspace. |
| Audit trail | Every sync, manual update and discarded draft is appended with timestamps. |
| Workspace isolation | State lives in plugin-private storage per workspace; no network access, no access to other plugins' data. |


## Install

Requirement: **QwenPaw ≥ 2.3.1** (SDK 1.2.0).

```bash
qwenpaw plugin install /path/to/meeting-todo-sync        # from a directory
qwenpaw plugin install /path/to/meeting-todo-sync-1.1.0.zip  # or from a ZIP
qwenpaw plugin list
```

No configuration or API key is required. After enabling, the 6 tools and `/todos` command appear in chat, and the **会后待办** app appears in the Console App Center.

## Quick start

1. Console: `/apps/meeting-todo-sync` → **Sync from notes** → paste notes (or click *Fill sample notes*) → **Generate preview** → review the diff card → **Confirm sync** → see the todo board.
2. Chat: send the notes to the assistant and ask to sync them. The assistant calls `meeting_todo_preview`, shows the diff, and calls `meeting_todo_confirm` only after you confirm.
3. Slash command: `/todos confirm`, `/todos complete T-2`, `/todos export ics`, `/todos history`, `/todos reset confirm`, …

### Supported note syntax

- **Markdown tables** with recognizable headers: `事项/任务/待办/action/task/item`, `负责人/责任人/owner/assignee`, `截止/截止时间/期限/due/deadline/date`, `优先级/priority`, `状态/status`.
- **Checkboxes**: `- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）`; `- [x]` imports as done.
- **Segmented lists**: `- 完成登录页联调 - 张三 - 2026-12-25 - 高`, `- 张三 - 修复导出乱码 - P1 - 12/24`.
- **Natural sentences**: `张三负责完成登录页联调，12月25日前交付。`, `请李四在周五前整理测试报告。`, `Action item: Bob to update deployment docs by 2026-12-22 (high priority)`, `由王五跟进接口评审 @ 12/23`.
- **Nested fields**: a bullet followed by indented `负责人：张三` / `截止：12月25日` / `优先级：高`.
- **Dates**: absolute (`2026-12-25`, `2026/12/25`, `12月25日`), cued (`截止 12-25`, `12/25 前`, `@ 12/23`, `by Friday`), relative to the meeting date (`明天`, `周五`, `本周五`, `下周三`, `本月底`, `tomorrow`, `next Friday`).
- **Meeting identity**: meeting title from `meeting_title` → first H1 heading → `会议主题：/Title:`; meeting id from `meeting_id` → hash of the normalized title + meeting date (when known). Same-title meetings on different dates (e.g. a weekly “产品周会”) stay separate; revisions of one meeting with the same title and date (or the same explicit `meeting_id`) map to the same meeting. Meetings synced by 1.0.0 under the title-only id keep that legacy id for the same date (or unknown date), so existing data is not duplicated.

## Sync semantics

1. Extract items, compute a content fingerprint.
2. If the fingerprint equals the last synced revision of the meeting → “nothing to import”, no draft.
3. Match against existing todos of the meeting (normalized title first, same owner preferred; otherwise fuzzy title match ≥ 0.82 when owners are compatible). Only non-empty changed fields are proposed; unmatched items are new; open todos absent from the revision are listed as “missing from this revision (kept by default, can be cancelled)”. Status changes are one-way: only `open → done`; done/cancelled todos are never reopened by notes.
4. A draft (`D-n`) is created when there are new/updated items or missing items to potentially cancel; a newer draft supersedes an older pending draft of the same meeting.
5. Confirm recomputes the diff at write time and applies it: new todos get sequential ids `T-1`, `T-2`, …; updates touch only changed fields (done todos may get field updates but keep status done); missing todos are kept unless `cancel_missing=true` is passed (console checkbox, tool argument, or `/todos confirm --cancel-missing`), in which case they are marked cancelled and reported as “取消 N 条”; the draft is marked applied and stores its result. Re-confirming returns the stored result and never writes twice.
6. All syncs / manual updates / discarded drafts are appended to the audit trail.

## Tools

| Tool | Purpose | Key arguments |
| --- | --- | --- |
| `meeting_todo_preview` | Extract action items and stage a confirmation draft (no writes) | `notes` (required), `meeting_id?`, `meeting_title?`, `meeting_date?` (YYYY-MM-DD), `use_model?` |
| `meeting_todo_confirm` | Apply a draft idempotently | `draft_id?` (defaults to the latest pending draft), `cancel_missing?` (`true` cancels todos missing from this revision; default `false` keeps them) |
| `meeting_todo_list` | List todos grouped by owner | `status?`, `owner?`, `meeting_id?`, `query?`, `due_before?` |
| `meeting_todo_update` | Update one todo | `todo_id` (e.g. `T-1`), `status?`, `due_date?`, `priority?`, `owner?`, `note?` |
| `meeting_todo_export` | Export and attach a file | `format` (`markdown`/`md`/`ics`/`csv`/`json`), `status?` |
| `meeting_todo_history` | Recent sync / change records | `limit?` (1–50) |

Console (PawApp) routes under `/api/meeting-todo-sync`: `GET /state`, `POST /extract` (`missing_count` in response), `POST /confirm` (`{draft_id?, cancel_missing?}`), `POST /discard`, `POST /todos/{id}`, `GET /export/{fmt}?status=`, `POST /reset` (`{"confirm": true}`).

## Data & privacy

- All state is stored locally in QwenPaw's plugin data directory: `plugin-data/meeting-todo-sync/ws/<workspace-key>/state.json` (per workspace).
- The default flow makes **no network requests**. Only `use_model=true` calls the workspace's configured model through the host model service.

## Compatibility & verification

- Target: QwenPaw **2.3.1**, plugin SDK **1.2.0** (`qwenpaw_version: >=2.3.1, <2.999.999`). Public SDK imports only.
- Verified on **Windows 11 + Python 3.12 + QwenPaw 2.3.1**:
  - official checker `python -X utf8 -m qwenpaw.plugins.check ./meeting-todo-sync --runtime` → `ok: true`, `load/activation/cleanup: passed`;
  - 13 runtime integration tests against the official `PluginTestHost` (tools, slash command, PawApp routes, exports, reload keeps data, clean unload, workspace isolation, re-import after manual edits, route input validation, cancel missing at confirm, done todos never reopened, same-title/different-date meetings, title date parsing);
  - 71 pure-logic unit tests (parser, diff/idempotency, cancel-missing, meeting id derivation, exporters and safety guards);
  - live field test on a real QwenPaw 2.3.1 server + Chrome: 67/67 real-API checks (flows, revisions, exports, validation, concurrency, 150-item store, adversarial inputs), 18/18 English and 7/7 Chinese browser checks — see [CHANGELOG](CHANGELOG.md) for the optimizations driven by it.
- Not executed on macOS/Linux hardware (standard library only, no platform-specific code). On Windows with a GBK locale, pass `-X utf8` to the official checker (upstream `read_text()` defaults to the locale encoding there; the plugin loader itself uses UTF-8).

```bash
python -X utf8 -m unittest tests.test_extract tests.test_store -v   # any Python 3.10+
python -X utf8 -m unittest tests.test_runtime -v                    # needs QwenPaw >= 2.3.1
```

## Reproducible cases

See **[examples/README.md](examples/README.md)** (Chinese, with exact inputs, steps, expected and observed results):

1. Weekly notes → sync 3 todos; revised notes change one deadline → only that field updates; re-confirm / re-import stay idempotent.
2. Natural-language notes with relative dates (`周五`, `下周三`, `@ 12/23`), completion, filters, Markdown / ICS / CSV / JSON export.
3. Table notes → revision with 1 new item and 2 missing items kept; `/todos` slash commands, audit trail and workspace reset.

## Known limitations

- The rule parser targets common Chinese/English note styles; free-form prose may need `use_model=true`.
- Fields absent from a revision never clear existing values (use `meeting_todo_update` with an empty string to clear).
- Todos marked done are never reopened by a revision (status only moves `open → done`, and done todos are not counted as missing); use `/todos reopen T-n` to reopen manually.
- Todos missing from a revision are kept by default; to cancel them, confirm with the “also cancel missing todos” checkbox, `cancel_missing=true`, or `/todos confirm --cancel-missing`. The decision is taken at the first confirmation.
- No built-in write-back into third-party task/calendar services; use ICS / CSV / JSON export instead.
- Audit history keeps the most recent 500 entries.

## License

[Apache License 2.0](LICENSE)
