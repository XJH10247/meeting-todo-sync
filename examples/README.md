# 三个可复现案例

> 通用准备（每个案例开始前）
>
> 1. 安装并启动 QwenPaw（≥ 2.3.1），在插件管理中安装本插件 `meeting-todo-sync` 并启用。
> 2. 打开控制台左侧「应用中心 → 会后待办」（路由 `/apps/meeting-todo-sync`），在「同步记录」页底部点击 **清空当前工作区数据**，确保从空工作区开始。
> 3. 若使用对话方式，请开启一个新的会话；若使用控制台方式，直接粘贴下面给出的纪要到「从纪要同步」页。
> 4. 本插件默认使用**本地规则解析**（`use_model=false`），结果完全确定、可离线复现，不依赖任何外部 API Key。
>
> 下文的「实际运行结果」来自本仓库 `tests/test_runtime.py` 在 QwenPaw 2.3.1（Windows 11，Python 3.12）下通过官方 `PluginTestHost` 的实测输出，以及控制台 `/state`、`/extract`、`/confirm`、`/export/*` 接口的真实返回。

---

## 案例 1：会议纪要 → 待办同步，改版纪要只更新变更项（幂等）

**要解决的问题**：会后把纪要里的待办人工录入任务工具，重复、易漏；纪要改版（只改了一个截止日期）后，又要人工比对、逐条修改。本案例验证「先预览、再确认、幂等同步、只更新变更项」。

**输入**：

- 第一版纪要：`case1-weekly-v1.md`

  ```markdown
  # 产品周会
  日期：2026-12-16

  ## 待办事项
  - [ ] 张三：完成登录页联调，截止 12月25日（高优先级）
  - [ ] 李四 负责整理测试报告，2026-12-20 前
  - [ ] 更新部署文档 @王五 2026/12/22
  ```

- 第二版纪要（只改了第一项的截止日期 12月25日 → 12月28日）：`case1-weekly-v2.md`

**操作步骤（任选其一）**：

- 对话方式：新建会话，把 `case1-weekly-v1.md` 全文发给助手，说「把这份会议纪要里的待办同步一下」。助手会调用 `meeting_todo_preview` 返回差异预览；你回复「确认」后，助手调用 `meeting_todo_confirm` 写入。随后把 `case1-weekly-v2.md` 全文发给助手，同样预览并确认。
- 控制台方式：打开 `/apps/meeting-todo-sync` → 「从纪要同步」→ 粘贴 v1 纪要，会议日期填 `2026-12-16`（或直接保留纪要中的「日期：2026-12-16」）→ 点击 **生成预览** → 检查差异卡片 → 点击 **确认同步**。然后粘贴 v2 纪要，重复「生成预览 → 确认同步」。
- 斜杠命令方式：先按对话/控制台方式生成预览，然后输入 `/todos confirm D-1`；v2 为 `/todos confirm D-2`。

**预期结果**：

| 步骤 | 预期 |
| --- | --- |
| 预览 v1 | 新增 3 条：完成登录页联调（张三 / 2026-12-25 / 高优先级）、整理测试报告（李四 / 2026-12-20）、更新部署文档（王五 / 2026-12-22）；生成草稿 `D-1`，**此时待办清单仍为空** |
| 确认 D-1 | 新增 T-1、T-2、T-3；待处理待办共 3 条 |
| 再次确认 D-1 | 提示「此前已确认同步，本次未重复写入」，待办总数仍为 3 |
| 再次预览 v1 | 提示「该版本纪要已同步过，无需重复导入」「未生成草稿」，无任何写入 |
| 预览 v2 | **更新（1）**：T-1 完成登录页联调 · 截止 2026-12-25 → 2026-12-28；**无变化（2）**：T-2、T-3；草稿 `D-2` |
| 确认 D-2 | 更新 1 条；待办总数仍为 3；T-1 截止变为 2026-12-28，T-2、T-3 不变 |

**实际运行结果**（实测）：

- 预览 v1 输出 `### 新增（3）`、`草稿 D-1 已生成，尚未写入待办库`；确认前 `meeting_todo_list` 返回「暂无符合条件的待办」。
- 确认 D-1 输出 `新增 3 条｜更新 0 条｜无变化 0 条｜未出现保留 0 条`，生成 `T-1 完成登录页联调`、`T-2 整理测试报告`、`T-3 更新部署文档`，`当前待处理待办共 3 条`。
- 重复确认 D-1：首行提示 `草稿 D-1 此前已确认同步，本次未重复写入`；再次预览 v1 输出 `这份纪要的内容与上次已同步版本一致，无需重复导入`，草稿未生成、待办仍为 3 条。
- 预览 v2 输出 `### 更新（1）` + `- T-1「完成登录页联调」  - 截止：2026-12-25 → 2026-12-28`，`### 无变化（2）`；确认 D-2 后输出 `更新 1 条｜…`，`当前待处理待办共 3 条`，清单中只有 T-1 的截止变为 2026-12-28。
- 对应自动化验证：`tests/test_runtime.py::CaseOneExtractConfirmIdempotent::test_case1_sync_revision_and_idempotency`、`tests/test_runtime.py::CaseTwoConsoleRoutes::test_case2_console_board_flow`（前六步）。

---

## 案例 2：自然语言纪要 + 相对日期解析 + 分组清单与多格式导出

**要解决的问题**：真实纪要多为自然句式（「请李四在周五前整理测试报告」），负责人和截止日期藏在句子里；整理完还需要把待办带到日历 / 表格 / 文档里。本案例验证自然语言与相对日期解析、手动更新状态，以及 Markdown / ICS / CSV / JSON 导出。

**输入**：`case2-project-meeting.md`

```markdown
# 项目例会纪要
日期：2026-12-16
参会人：张三、李四、王五、赵六

1. 张三负责完成登录页联调，12月25日前交付。
2. 请李四在周五前整理测试报告。
3. 由王五跟进接口评审 @ 12/23
4. 赵六负责输出回归测试方案（高优先级），下周三前提交。
```

**操作步骤**：

1. 控制台「从纪要同步」粘贴纪要（会议日期可留空，纪要中的「日期：2026-12-16」会被识别为基准日期）→ **生成预览** → **确认同步**。
2. 切到「待办清单」：勾选 T-1「完成登录页联调」的复选框标记完成；在筛选栏切换「已完成 / 全部」、按负责人 `李四` 过滤、搜索 `测试`。
3. 取消勾选 T-1 重新打开（或保持完成均可），分别点击 **导出 Markdown / ICS 日历 / CSV / JSON** 下载文件。
4. 也可在对话中让助手调用 `meeting_todo_export`（如「把待办导出为 ICS」），或在控制台输入 `/todos export ics`。

**预期结果**：

- 识别 4 条待办，相对日期以 2026-12-16（周三）为基准解析：
  - 完成登录页联调 / 张三 / 2026-12-25
  - 整理测试报告 / 李四 / 2026-12-18（周五）
  - 跟进接口评审 / 王五 / 2026-12-23（`@ 12/23`）
  - 输出回归测试方案 / 赵六 / 2026-12-23（下周三）/ 高优先级
- 确认后 T-1 ~ T-4；清单按负责人分组：张三、李四、王五、赵六各 1 条。
- 标记 T-1 完成后：待处理 3 条、已完成 1 条；筛选「已完成」仅显示 T-1；搜索 `测试` 命中 T-2。
- 导出（`status=open` 时不含已完成的 T-1；`/todos export ics` 默认只导出待处理）：
  - Markdown：`# 会后待办清单`，含 `- [x] **T-1** 完成登录页联调（张三 · 截止 2026-12-25 · 产品周会）` 等条目（导出范围 all 时）；
  - ICS：`BEGIN:VCALENDAR` … 每条待处理且有截止日期的待办一个 `BEGIN:VEVENT`，`DTSTART;VALUE=DATE:20261225`、`SUMMARY:[待办] 完成登录页联调（张三）`；
  - CSV：UTF-8 带 BOM，表头 `id,title,owner,due_date,priority,status,meeting_id,meeting_title,source_quote,created_at,updated_at`；
  - JSON：`{"exported_at": …, "count": N, "todos": [...]}`。

**实际运行结果**（实测）：

- 解析结果与上表 4 条完全一致（`周五` → 2026-12-18，`@ 12/23` → 2026-12-23，`下周三` → 2026-12-23）。
- 控制台路由 `/extract` 返回 `item_count: 4`，`/state` 返回 4 条待办且 `stats.open = 4`；`POST /todos/T-1 {"status":"done"}` 返回 200 并把状态改为 `done`。
- `/export/ics?status=all` 返回 `text/calendar; charset=utf-8`，`Content-Disposition: attachment; filename="meeting-todos-all.ics"`，正文含 4 个 `BEGIN:VEVENT`；`/export/csv?status=all` 表头与上一致；`/todos export ics` 返回文本 + `text/calendar` 文件附件。
- 对应自动化验证：`tests/test_runtime.py::CaseTwoConsoleRoutes::test_case2_console_board_flow`、`CaseThreeCommandAndTools::test_case3_tools_update_export_history` 及 `tests/test_extract.py::NaturalLanguageTest`、`tests/test_store.py::ExporterTest`。

---

## 案例 3：表格纪要、修订版「新增 + 未出现保留（可确认取消）」、斜杠命令与审计

**要解决的问题**：迭代规划会用表格维护待办，修订后有的条目被删掉、有的新增；误删的历史任务不应被自动清掉。本案例验证表格解析、修订版差异（新增 / 无变化 / 未出现默认保留、可在确认时取消）、`/todos` 斜杠命令、同步记录审计与数据重置。

**输入**：

- 第一版（表格）：`case3-sprint-planning.md`

  ```markdown
  # 迭代规划会
  日期：2026-12-16

  | 事项 | 负责人 | 截止时间 | 优先级 |
  | --- | --- | --- | --- |
  | 完成登录页联调 | 张三 | 2026-12-25 | 高 |
  | 整理测试报告 | 李四 | 12月20日 | 中 |
  | 更新部署文档 | 王五 | 下周三 | 低 |
  ```

- 修订版（删除两项、新增一项）：`case3-sprint-revised.md`

  ```markdown
  # 迭代规划会
  日期：2026-12-16

  | 事项 | 负责人 | 截止时间 | 优先级 |
  | --- | --- | --- | --- |
  | 完成登录页联调 | 张三 | 2026-12-25 | 高 |
  | 补充回归测试用例 | 赵六 | 2026-12-26 | 中 |
  ```

**操作步骤**：

1. 控制台粘贴第一版表格 → **生成预览** → **确认同步**（或对话方式让助手调用 `meeting_todo_preview` / `meeting_todo_confirm`）。得到 T-1（高风险优先级）、T-2（中）、T-3（低，截止 2026-12-23）。
2. 粘贴修订版 → **生成预览**：差异应显示新增 1 条（补充回归测试用例）、无变化 1 条（T-1）、本次纪要未出现 2 条（T-2、T-3，默认保留）→ **确认同步**（默认保留 T-2、T-3）。
   - 可选：如果确认被删掉的两条待办确实已取消，在控制台草稿卡片勾选「同时取消本次纪要中未出现的 2 条待办（默认保留）」后再点 **确认同步**（或对话/命令里用 `meeting_todo_confirm(draft_id="D-2", cancel_missing=true)` / `/todos confirm D-2 --cancel-missing`）。确认结果会显示「取消 2 条」，T-2、T-3 变为「已取消」；`/todos list cancelled` 可查到它们，取消记录写入同步记录。
3. 在对话框输入斜杠命令（控制台「同步记录」也可看到同步写入记录）：
   - `/todos` 查看待处理清单（应含 T-1、T-2、T-3、T-4 共 4 条）
   - `/todos complete T-2` 标记完成
   - `/todos all` 查看全部
   - `/todos export ics` 导出 ICS 文件
   - `/todos history 5` 查看最近 5 条同步与变更记录
   - `/todos reset confirm` 清空当前工作区数据（用于下次复现）

**预期结果**：

- 第一版解析：完成登录页联调 / 张三 / 2026-12-25 / 高；整理测试报告 / 李四 / 2026-12-20 / 中；更新部署文档 / 王五 / 2026-12-23 / 低。
- 修订版预览：`新增（1）` 补充回归测试用例（赵六 / 2026-12-26 / 中优先级）；`无变化（1）` T-1；`本次纪要未出现（默认保留，可确认取消）（2）` T-2、T-3。确认后待办总数 4（3 条历史全部保留 + 1 条新增 T-4），**没有任何待办被删除**。
- （可选）勾选「同时取消未出现的待办」后确认（或 `cancel_missing=true`）：输出 `新增 1 条｜更新 0 条｜取消 2 条｜无变化 1 条｜未出现保留 0 条`，T-2、T-3 状态变为「已取消」（记录保留，不再出现在待处理与「未出现」中）。
- `/todos complete T-2` 输出状态 `待处理 → 已完成`；`/todos` 不再列出 T-2，`/todos all` 仍可见。
- `/todos export ics` 返回 `已导出 N 条待办为 ICS 格式` 文本 + `meeting-todos-open.ics` 文件附件；`/todos history 5` 依次列出 `同步写入`（两次）、`更新待办`（一次）等记录及时间戳。
- `/todos reset confirm` 后清单为空，已同步的会议与历史记录全部清空。

**实际运行结果**（实测）：

- 修订版预览 `changes_preview` 为：`new = [补充回归测试用例]`、`unchanged = [T-1]`、`missing = [T-2, T-3]`；确认 D-2 后 `/state` 中待办 4 条，`T-4` 为「补充回归测试用例」，`T-2`、`T-3` 原样保留。
- 丢弃草稿（`/discard` 或控制台「丢弃草稿」）后待办库不变（T-1 仍为原截止日期）。
- `/todos complete T-2`、`/todos all`、`/todos reopen T-2`、`/todos export ics`、`/todos help`、`/todos reset confirm` 均返回预期文本/附件；`/todos reset` 不带 `confirm` 时只提示确认、不执行清空。
- 对应自动化验证：`tests/test_runtime.py::CaseTwoConsoleRoutes::test_case2_revision_keeps_missing_and_adds_new`、`CaseTwoConsoleRoutes::test_cancel_missing_flow`（默认保留 / 勾选取消 / 工具 / 命令 / 幂等与参数校验）、`CaseThreeCommandAndTools::test_case3_slash_commands`。

---

## 一键回归全部案例

```bash
# 纯逻辑单元测试（任意 Python 3.10+，无需安装 QwenPaw）
python -X utf8 -m unittest tests.test_extract tests.test_store -v

# 真实宿主集成测试（需要安装 QwenPaw >= 2.3.1）
python -X utf8 -m unittest tests.test_runtime -v
```

> 说明：Windows 中文系统下运行官方检查器/自测时建议加 `-X utf8`，避免默认 GBK 编码读取 UTF-8 源码；Linux/macOS 无需该参数。
