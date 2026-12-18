# 会后待办协同助手 · Meeting Todo Sync

> QwenPaw 功能扩展插件（SDK 1.2.0 · QwenPaw ≥ 2.3.1）  
> 把会议纪要变成可追踪的待办：**先预览、再确认、幂等同步；纪要改版只更新变更项。**

会议开完，待办散落在纪要里：谁负责、什么时候截止、优先级是什么，然后被人工一条条抄进任务工具；纪要改了一版截止日期，又要全部重新核对。  
这个插件把这条链路放进 QwenPaw：从纪要中**提取**待办 → 与现有待办**比对并预览差异** → 经你**确认**后**幂等写入**工作区待办库 → 改版纪要**只更新变化的字段**，并在控制台提供可视化待办面板与 Markdown / ICS / CSV / JSON 导出。

- 纯本地规则解析，**零外部依赖、零 API Key、无需联网**即可完成全部核心流程，结果确定、可复现。
- 可选开启「模型辅助提取」（`use_model=true`），复用 QwenPaw 当前工作区已配置的对话模型处理自由叙述的纪要；模型失败自动回退到规则解析。

---

## 功能一览

| 能力 | 说明 |
| --- | --- |
| 纪要提取 | 支持 Markdown 表格、`- [ ]` 复选框清单、项目符号/编号列表、自然语言句子（中英文），自动识别**事项标题、负责人、截止日期、优先级、状态**并保留纪要原文出处 |
| 差异预览 | 每次同步先生成草稿：列出**新增 / 更新（字段级 from → to）/ 无变化 / 本次纪要未出现**，**确认之前不写入任何数据** |
| 幂等确认 | 同一草稿重复确认不会重复写入；同一份纪要再次导入直接提示「无需重复导入」；改版纪要只更新发生变化的字段，待办总数不变 |
| 修订版处理 | 通过 `meeting_id`（默认按纪要标题推导）把同一会议的不同版本关联起来；对标题做规范化/相似匹配，能识别「改期」「换负责人」「改优先级」「标记完成」；**历史上存在但新版本未提到的待办会保留，不会自动删除** |
| 待办管理 | 查询（状态/负责人/会议/关键词/截止日期）、标记完成/重开/取消、改期、改优先级、改负责人，每次修改都留痕 |
| 多格式导出 | Markdown 清单、ICS 日历（RFC 5545，可导入系统日历/Outlook/Google Calendar）、CSV（UTF-8 BOM，Excel 可直接打开）、JSON |
| 6 个 Agent 工具 | 在对话里直接说「把这份纪要里的待办同步一下」「把 T-2 标记完成」「导出 ICS」即可由助手调用 |
| `/todos` 斜杠命令 | 不经过模型即可查看/确认/丢弃/完成/导出/查看记录/重置 |
| 控制台面板 | 应用中心 → 会后待办：贴纪要、看差异、确认同步、筛选待办、导出下载、查看同步记录，全图形化操作 |
| 审计记录 | 每次同步写入、手动修改、草稿丢弃都有带时间戳的记录 |
| 工作区隔离 | 每个 QwenPaw 工作区的数据独立存放于插件私有存储目录；不访问网络、不读取其它插件数据 |


---

## 安装

前置条件：**QwenPaw ≥ 2.3.1**（公共插件 SDK 1.2.0，`python -c "import qwenpaw.plugins.sdk_version as v; print(v.SDK_VERSION)"` 应输出 `1.2.0`）。

任选一种方式：

```bash
# 方式一：从本地插件目录安装（适用于源码目录或解压后的包）
qwenpaw plugin install /path/to/meeting-todo-sync

# 方式二：从 ZIP 的 URL 安装（适用于 AgentScope Platform 插件市场提供的下载地址/自建静态地址）
qwenpaw plugin install https://example.com/meeting-todo-sync-1.0.0.zip

# 查看与启用
qwenpaw plugin list
qwenpaw plugin info meeting-todo-sync
```

也可以在 QwenPaw Console 的插件管理中直接安装/启用（上传 ZIP 或插件市场一键安装）。  
说明：QwenPaw 2.3.1 的 CLI 对**本地 ZIP 文件路径**不会自动解压（仅 URL 形式的 ZIP 会解压），本地 ZIP 请先解压后用目录安装，或改用 Console / 插件市场安装。安装后：

- 对话框中出现 6 个 `meeting_todo_*` 工具和 `/todos` 斜杠命令；
- 控制台「应用中心」出现 **会后待办** 应用（页面路由 `/apps/meeting-todo-sync`）。

> 插件不需要任何配置项或 API Key。依赖列表为空（纯 Python 标准库，复用宿主自带的 `qwenpaw.plugins` 公共 SDK）。

---

## 三步上手

### 1. 控制台方式（最直观）

1. 打开控制台 → 应用中心 → **会后待办**（`/apps/meeting-todo-sync`）。
2. 切到 **从纪要同步**，把会议纪要粘贴进文本框；可点「填入示例纪要」快速体验。
3. 点击 **生成预览**：下方出现待确认草稿卡片（新增/更新/无变化/未出现），**此时待办清单仍是空的**。
4. 点击 **确认同步**：写入待办库并给出结果摘要；切到 **待办清单** 查看、勾选完成、筛选与导出。

### 2. 对话方式（让助手干活）

新建会话，把纪要原文发给助手并说明要同步，例如：

> 这是我们产品周会的纪要，帮我整理待办并同步到待办清单（会议日期 2026-12-16）：
> ……（粘贴纪要全文）

助手会调用 `meeting_todo_preview` 返回差异预览并展示给你；你回复「确认」后它再调用 `meeting_todo_confirm` 写入。之后可以直接追问：

- 「把 T-2 标记完成」→ `meeting_todo_update`
- 「这周还有哪些待办？按负责人列出来」→ `meeting_todo_list`
- 「把待办导出成 ICS 日历」→ `meeting_todo_export`
- 「最近同步过哪些纪要？」→ `meeting_todo_history`

> 工具设计上刻意把「预览」和「确认」拆开，并要求助手先展示差异再写入；未经你确认不会改动待办库。

### 3. 斜杠命令方式（不消耗模型）

```
/todos                       查看待处理待办（按负责人分组）
/todos list done             查看已完成（open / done / cancelled / all）
/todos confirm [D-1]         确认最近或指定草稿
/todos discard [D-1]         丢弃草稿
/todos complete T-2          标记完成（reopen / cancel 同理）
/todos export ics [all]      导出文件（md / ics / csv / json；第二个参数默认 open）
/todos history 5             查看最近记录
/todos reset confirm         清空当前工作区数据（不可恢复，用于复现案例）
/todos help                  帮助
```

---

## 支持的会议纪要格式

插件内置确定性的规则解析器（`extract.py`，中英文均支持）。以下写法可以混用：

### Markdown 表格（自动识别表头列）

```markdown
| 事项 | 负责人 | 截止时间 | 优先级 | 状态 |
| --- | --- | --- | --- | --- |
| 完成登录页联调 | 张三 | 2026-12-25 | 高 | 进行中 |
| 整理测试报告 | 李四 | 12月20日 | 中 | 已完成 |
| 更新部署文档 | 王五 | 下周三 | 低 | 待开始 |
```

列名可识别：`事项/任务/待办/行动项/内容/工作项/action/task/item`、`负责人/责任人/执行人/owner/assignee`、`截止/截止时间/期限/完成时间/due/deadline/date`、`优先级/priority/紧急程度`、`状态/进度/status`；英文表头同样支持。

### 复选框清单（`- [x]` 会作为「已完成」导入）

```markdown
## 待办事项
- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）
- [ ] 李四 负责整理测试报告，2026-12-20 前
- [ ] 更新部署文档 @王五 2026/12/22
```

### 列表 + 自然语言 / 分段写法

```markdown
## 行动项
- 完成登录页联调 - 张三 - 2026-12-25 - 高
- 张三 - 修复导出乱码 - P1 - 12/24
- 评估灰度方案
```

```markdown
1. 张三负责完成登录页联调，12月25日前交付。
2. 请李四在周五前整理测试报告。
3. Action item: Bob to update deployment docs by 2026-12-22 (high priority)
4. 由王五跟进接口评审 @ 12/23
```

### 子条目字段

```markdown
## 待办
- 完成登录页联调
  - 负责人：张三
  - 截止：12月25日
  - 优先级：高
```

### 负责人写法

`负责人：张三`、`张三：……`、`@王五`、`由赵六负责……`、`请李四……`、`…… 李四 负责……`、`Alice will …` / `Bob to …`、表格「负责人」列；支持多人 `张三、李四`。未识别到负责人时记为「未指派」。

### 日期写法

- 绝对日期：`2026-12-25`、`2026/12/25`、`2026.12.25`、`2026年12月25日`、`12月25日`（按会议日期就近取年份）
- 带引导词/后缀：`截止 12-25`、`12/25 前`、`@ 12/23`、`by Friday`、`before 2026-12-22`
- 相对日期（以**会议日期**为基准）：`今天/明天/后天/大后天`、`本周五/周五`、`下周三`、`下下周二`、`本月底/下月底`、`today/tomorrow`、`Friday`、`next Friday`
- 会议日期来源优先级：显式参数 `meeting_date` → 纪要中的 `日期：/时间：/Date:` 或前几行出现的完整日期 → 当天日期
- 无法解析或缺失截止日期时留空（不编造）

### 标题与会议标识

- 会议标题：显式 `meeting_title` 参数 → 纪要第一个一级标题（`# 产品周会`）→ `会议主题：/主题：/Title:` → 「未命名会议」
- 会议 ID：显式 `meeting_id` 参数 → 否则由标题规范化后的哈希得到（如 `m-3f9a2c1b`）。**同一份纪要的不同版本只要标题相同（或传入相同 `meeting_id`）就会归到同一会议**，从而只更新变更项。

> 自由叙述、格式混乱的纪要可开启 `use_model=true`（控制台有对应勾选项；对话中助手可自行决定）。它会把纪要发给当前工作区已配置的默认模型，要求返回严格 JSON，并由插件逐字段校验；模型不可用、超时或输出不合法时自动回退到规则解析并在预览中注明。

---

## 同步语义（预览 → 确认 → 幂等）

1. **提取**：`meeting_todo_preview`（或控制台「生成预览」）解析纪要得到待办条目，并计算纪要内容指纹。
2. **幂等快速路径**：若该会议上次已同步的纪要指纹与本次完全相同 → 直接返回「内容一致，无需重复导入」，不生成草稿。
3. **比对**：与该会议已有的待办逐条匹配：
   - 标题规范化后相同优先匹配（同负责人优先）；否则在负责人兼容时做标题相似度匹配（≥ 0.82）。
   - 命中后只比较发生变化且**新值非空**的字段：标题、负责人、截止日期、优先级、状态（纪要明确标完成时）。
   - 未命中 → 新增；该会议已有但本次纪要未出现且仍待处理的 → 列入「未出现（保留）」。
4. **草稿**：只有存在新增或更新时才生成草稿（`D-编号`）。同一会议的新草稿会把旧的未确认草稿标记为「已被取代」。
5. **确认**：`meeting_todo_confirm` 在确认时**重新计算差异**并应用（避免预览后状态被手动修改导致的错位）：
   - 新增待办分配稳定递增编号 `T-1`、`T-2`…（永不重用）；
   - 更新只改动有变化的字段并写入历史；
   - 「未出现」的待办保持原样，**不会删除**；
   - 草稿标记为已应用并保存结果；再次确认同一草稿直接返回原结果并注明「未重复写入」。
6. **留痕**：每次同步写入 / 手动更新 / 丢弃草稿都会追加到同步记录（时间、涉及待办、字段变化）。

示例：第一次导入生成 3 条待办；第二版纪要只改了其中一条的截止日期 → 预览显示「更新 1（截止：A → B）/ 无变化 2」，确认后仍为 3 条待办。

---

## 工具（Agent Tools）

| 工具 | 作用 | 关键参数 |
| --- | --- | --- |
| `meeting_todo_preview` | 提取待办并生成待确认草稿（只预览，不写入） | `notes`（必填）、`meeting_id?`、`meeting_title?`、`meeting_date?`（YYYY-MM-DD）、`use_model?` |
| `meeting_todo_confirm` | 确认并写入草稿（幂等） | `draft_id?`（默认最近一份待确认草稿；也接受 `D2`、`2` 等写法） |
| `meeting_todo_list` | 查询待办，按负责人分组 | `status?`（open/done/cancelled/all）、`owner?`、`meeting_id?`、`query?`、`due_before?` |
| `meeting_todo_update` | 手动更新单条待办 | `todo_id`（必填，如 `T-1`）、`status?`、`due_date?`、`priority?`、`owner?`、`note?` |
| `meeting_todo_export` | 导出文件并返回文本 + 文件附件 | `format`（markdown/md/ics/csv/json）、`status?` |
| `meeting_todo_history` | 查看最近同步与变更记录 | `limit?`（1–50，默认 10） |

所有工具的 `input_schema` 都设置了 `additionalProperties: false`，非法参数会在进入处理器前被宿主校验拒绝；处理器内部对业务错误返回 `ToolResult.is_error=True` 及可读的中文说明。

执行结果示例（节选）：

```markdown
## 待办同步预览 · 产品周会
- 会议 ID：weekly｜基准日期：2026-12-16｜解析方式：规则解析
- 识别到 3 条待办

### 新增（3）
1. 「完成登录页联调」（负责人：张三；截止：2026-12-25；优先级：高）
   原文：- [ ] 张三：完成登录页联调，截止 12月25日（高优先级）
...
草稿 D-1 已生成，**尚未写入待办库**。请先向用户展示以上差异，用户确认后再调用 meeting_todo_confirm（draft_id: D-1）完成同步；如需放弃可让用户忽略该草稿。
```

---

## 控制台页面

路由：`/apps/meeting-todo-sync`（应用中心 → 会后待办，`meta.pawapp.entry_page`）。页面由 `ui/index.js` 提供（无构建步骤，复用宿主 `window.QwenPaw.host` 的 React / antd），调用插件自己的 PawApp 接口 `/api/meeting-todo-sync/*`：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/state` | 当前工作区快照：统计、全部待办（按状态→截止→编号排序）、待确认草稿、会议、最近草稿与记录 |
| POST | `/extract` | `{notes, meeting_id?, meeting_title?, meeting_date?, use_model?}` → 生成预览/草稿 |
| POST | `/confirm` | `{draft_id?}` → 确认写入 |
| POST | `/discard` | `{draft_id?}` → 丢弃草稿 |
| POST | `/todos/{todo_id}` | `{status?, due_date?, priority?, owner?, note?}` → 手动更新 |
| GET | `/export/{fmt}?status=open\|all` | 下载 `md` / `ics` / `csv` / `json` 文件 |
| POST | `/reset` | `{confirm: true}` → 清空当前工作区数据（页面「同步记录」页底部按钮，带二次确认） |

页面特性：

- **待办清单**：状态切换（待处理/已完成/已取消/全部）、负责人筛选、标题搜索；卡片显示编号、优先级、截止（逾期红色标记）、负责人、来源会议与纪要原文；一键标记完成 / 重开 / 取消；导出按钮组（Markdown / ICS / CSV / JSON）。
- **从纪要同步**：会议标题/日期/编号输入、纪要粘贴框、「填入示例纪要」、模型辅助开关；生成预览后展示可读的差异卡片（新增绿色、更新蓝色、无变化灰色、未出现黄色），并提供 **确认同步 / 丢弃草稿**。
- **同步记录**：同步/变更审计列表、已同步会议（同步次数与最近时间）、最近草稿状态；底部为「清空当前工作区数据」。
- 页面顶部常驻待确认草稿横幅与统计（待处理 / 已逾期 / 3 天内到期 / 已完成），中英文跟随控制台语言切换。

### 界面截图（真实 Console 实测）

| 生成预览（差异草稿） | 待办清单 |
| --- | --- |
| ![预览草稿](docs/screenshots/preview-draft.png) | ![待办清单](docs/screenshots/todo-board.png) |

| 改版纪要只更新变更项 | 同步记录与审计 |
| --- | --- |
| ![改版差异](docs/screenshots/revision-diff.png) | ![同步记录](docs/screenshots/sync-history.png) |

---

## 数据与隐私

- **全部数据留在本机 QwenPaw 工作目录**：插件私有存储 `plugin-data/meeting-todo-sync/ws/<工作区键>/state.json`（工作区键 = 安全化的工作区 ID + 哈希），通过公共 SDK 的 `context.storage` 读写（原子写入、路径越界保护）。
- 按工作区隔离：不同工作区（Agent）的待办、草稿、记录互不可见。
- 导出附件写入插件媒体目录并通过宿主受控预览 URL 访问。
- 默认流程**不发起任何网络请求**、不需要任何第三方凭据；只有显式开启 `use_model=true` 时才会调用宿主已配置的模型（请求走宿主模型服务与计量）。
- 文件布局：`main.py`（入口/工具/命令/路由）、`service.py`（业务编排与锁）、`extract.py`（规则解析）、`store.py`（差异/状态）、`exporters.py`（报告与导出）、`llm_extract.py`（可选模型提取）、`ui/index.js`（控制台页面）。

---

## 兼容性与验证范围

- 目标环境：QwenPaw **2.3.1**（插件 SDK **1.2.0**，`qwenpaw_version: >=2.3.1, <2.999.999`）。仅使用公共 SDK：`qwenpaw.plugins`（`PluginContext`）、`tools`、`commands`、`messages`、`apps`、`storage`、`logging`、`models`；无任何宿主内部导入。
- 实测环境：**Windows 11 + Python 3.12 + QwenPaw 2.3.1**，包括：
  - 官方静态检查与运行时检查：`python -X utf8 -m qwenpaw.plugins.check ./meeting-todo-sync --runtime` → `ok: true`、无发现项、`load/activation/cleanup: passed`；
  - 官方 `PluginTestHost` 集成测试：9 项全部通过（工具、斜杠命令、PawApp 路由、导出、重载保留数据、卸载干净、工作区隔离、手动修改后再导入的差异处理、路由输入校验）；
  - 纯逻辑单元测试 53 项全部通过（解析、差异、幂等、导出与安全防护）；
  - 真实 QwenPaw 2.3.1 服务 + Chrome 实测：67 项真实 API 检查（全流程、修订、导出、校验、并发、150 条待办、对抗输入）、18 项英文界面与 7 项中文界面检查全部通过，实测驱动的性能与正确性优化见 [CHANGELOG](CHANGELOG.md)。
- 未在 macOS / Linux 实机运行（代码只用标准库与跨平台路径处理，无平台特定逻辑）；如在这些平台运行，请按下方命令回归。
- 说明：在 Windows 中文区域（默认 GBK）直接运行官方检查器可能因上游 `read_text()` 未指定编码而报 GBK 解码错误，请加 `-X utf8`（插件加载器本身显式使用 UTF-8，不受影响）。

### 本地自测命令

```bash
# 纯逻辑单元测试（任意 Python 3.10+）
python -X utf8 -m unittest tests.test_extract tests.test_store -v

# 真实宿主集成测试（需要安装 QwenPaw >= 2.3.1 的同一 Python 环境）
python -X utf8 -m unittest tests.test_runtime -v

# 官方 SDK 检查器
python -X utf8 -m qwenpaw.plugins.check ./meeting-todo-sync
python -X utf8 -m qwenpaw.plugins.check ./meeting-todo-sync --runtime
```

---

## 三个可复现案例

完整的问题描述、输入文件、操作步骤、预期结果与实测结果见 **[examples/README.md](examples/README.md)**：

1. **案例 1**：会议纪要 → 待办同步；改版纪要只改一个截止日期 → 只更新该字段；重复确认/重复导入幂等不重复（`examples/case1-weekly-v1.md`、`case1-weekly-v2.md`）。
2. **案例 2**：自然语言纪要 + 相对日期（周五 / 下周三 / `@ 12/23`）解析、完成标记、按负责人分组筛选、Markdown / ICS / CSV / JSON 导出（`examples/case2-project-meeting.md`）。
3. **案例 3**：表格纪要 → 修订版「新增 1 条 + 未出现的 2 条保留不删除」、`/todos` 斜杠命令（确认/完成/导出/记录/重置）与审计（`examples/case3-sprint-planning.md`、`case3-sprint-revised.md`）。

---

## 已知限制

- 规则解析面向常见的中英文纪要写法；自然叙述、口语化、跨行的复杂描述可能漏提或需要开启模型辅助提取。
- 优先级/负责人等字段遵循「纪要有才覆盖」策略：新版本纪要里缺失某字段时不会清空已有值；如需清空请用 `meeting_todo_update` 显式传空字符串。
- 已完成的待办不会因为改版纪要再次出现而被自动重开；需要时手动 `/todos reopen T-n`。
- 外部任务/日历工具的写入未内置（避免引入第三方凭据与不可复现依赖）；通过 ICS / CSV / JSON 导出与常见工具互通。
- 模型辅助提取的质量取决于所配置的模型；其输出会经过严格的 JSON 校验，失败自动回退规则解析。
- 同步与更新记录保留最近 500 条。

## 许可证

[Apache License 2.0](LICENSE)
