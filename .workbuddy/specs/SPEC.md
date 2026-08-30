# Spec - 中集智能审图系统 MVP v1.0

> 生成日期：2026-08-28
> 基于：PRD v1.0（许清楚）+ 架构方案 v1.0（高见远）+ UI/UX 调研 v1.0（颜好看）
> 状态：已确认（用户 2026-08-28 拍板：三文档 OK + 浅色优先 + 已有 DashScope Key）
> 性质：**规格即契约**——本文档锁定后，开发以本文档为唯一依据。变更须走 §13 流程。

---

## 1. 产品定义

- **一句话描述**：对中集集装箱设计文件（说明书 DOCX + 6 套 SolidWorks 装配图三件套 + 商标图 PDF）按 40 条审图规则逐条自动审核，产出「通过/不通过/需人工复核」结论，附证据原文与点击跳转高亮。
- **目标用户**：审图工程师（单人 OPC，本地 Mac 使用者）。
- **核心问题**：40 条规则 × 8 份文件的人工逐条比对耗时以小时计、易漏检（12 个标 * 重点项）、结论无证据留痕导致复核成本高。

## 2. MVP 范围（锁定——不在此列表的功能一律不做）

| 优先级 | 功能 | 验收标准摘要 | RICE |
|--------|------|-------------|------|
| P0 | F1 审图结论列表（40 项三态判定 + 8 域分组 + 重点项警示标签） | 全部 40 项离开 pending，三态明确 | 15.0 |
| P0 | F2 客户输入表单（3 项变更上下文，按次输入不持久化） | 必填校验生效 | 10.0 |
| P0 | F3 规则引擎（JSON/文档字段抽取与比对，覆盖 22 项：doc_compare 12 + spatial 10） | 每项附证据原文 | 7.5 |
| P0 | F4 VLM 云端审核通道（qwen-vl-max，OpenAI 兼容，覆盖 18 项） | 结构化 JSON 输出，失败降级"需人工复核" | 6.4 |
| P0 | F5 证据定位与跳转高亮（PDF 页码+矩形锚点） | 点击证据→左栏跳转+琥珀高亮 | 6.0 |
| P0 | F8 混合规则编排（文档抽字段→图纸 JSON 比对流水线） | 一致性项附双方证据（说明书取值 X / 总图取值 Y） | 5.4（随 F3/F4） |

**40 条规则 8 域分布**（PM 经 docx XML 级解析确认）：

| 域 | 项数 | 类型分布 | 数据源 | 审核路径 |
|---|---|---|---|---|
| 说明书 | 8 | 文档 5 / 文档·通常 2 / 文档·图纸 1 | CIMC20-21A.docx | 规则引擎（抽字段比对） |
| 总图 | 5 | 一致性 5 | 000A22G1G_总装配 三件套 | 规则引擎 |
| 门端图 | 6 | 一致性 3 / 图纸 3 | 000A22G1E_后端装配 三件套 | 混合 |
| 侧板图 | 3 | 图纸 2 / 一致性 1 | 000A22G1S_侧板装配 三件套 | 混合 |
| 前端图 | 4 | 一致性 2 / 图纸 2 | 000A22G1F_前端装配 三件套 | 混合 |
| 底架图 | 4 | 一致性 2 / 图纸 2 | 000A22G1B_底架装配 三件套 | 混合 |
| 顶板图 | 1 | 图纸 1 | 000A22G1R_顶板装配 三件套 | VLM |
| 商标图 | 6 | 图纸 3 / 一致性 3 | CIMC20GP_26A-00-页面.pdf（无 JSON） | 强制 VLM |
| 全局通用 | 3 | 图纸 3 | 全部 6 套装配图 | VLM（钣金厚度/打胶注释/焊接注释完整性；MVP 先做总装配试点） |

**客户输入 3 字段**：

| Label | 类型 | 必填 | 影响 |
|---|---|---|---|
| 技术要求 | 多行长文本 | 是 | 说明书域 5 项 + 总图"客户变更板厚/特殊要求"项 |
| 新材料/新技术/工艺改进 | 多行文本 | 否 | "引用标准最新性" + 打胶/焊接注释类 |
| 常规修改原因 | 枚举（部门要求/标准更新/其他）+ 补充文本 | 是（至少选一） | Revision list、变更点体现、图号版本一致性等变更触发项 |

## 3. 明确不做（Out-of-Scope — 锁定）

| 不做的功能 | 原因 | 何时考虑 |
|---|---|---|
| F6 历史审核记录页 | 仪表盘"最近任务"表格已覆盖查看需求，SQLite 数据已在留 | v2.0 |
| F7 审图报告导出（docx/pdf） | MVP 交付 JSON/Markdown 即可 | v2.0 |
| F9 全局批量检查（跨 6 套） | MVP 先做总装配 1 套试点，验证 VLM 准确率后再扩 | v1.1 |
| F10 规则在线编辑器 | rules_40.json 开发期维护足够 | v2.0 |
| 用户体系/鉴权/多租户 | 单人本地 | 多人时 |
| 规则配置 UI / 主题切换 UI / 设置页 | MVP 用 .env 配置 | v2.0 |
| 多产品线规则集（20GP/40HC 等） | 当前只有 21A 一套数据 | 有新箱型数据后 |

## 4. 技术架构（锁定 — 版本锚定）

| 层 | 技术 | 实际版本 | 锁定原因 |
|----|------|----------|----------|
| 前端框架 | Next.js（App Router） | 14.2.15 | 团队熟悉；layout 承载三栏 |
| 前端语言 | TypeScript | 5.4.5 | 类型安全 |
| UI 样式 | Tailwind CSS + shadcn/ui | tailwindcss 3.4.13 / shadcn CLI 0.8.0 | 快速搭三栏 |
| **图标库（唯一）** | **lucide-react** | **0.454.0** | P0 锁定；16/20/24px、strokeWidth=2；禁 emoji、禁第二套 |
| PDF 渲染 | pdfjs-dist | 4.6.82 | 文本层坐标支撑高亮锚点 |
| 后端框架 | FastAPI + Uvicorn | 0.115.0 / 0.30.6 | Pydantic 原生；异步 VLM 并发 |
| 后端语言 | Python | 3.12.x | 与抽取链路同生态 |
| 校验 | Pydantic | 2.9.2 | schema 即契约 |
| ORM | SQLAlchemy | 2.0.35 | 声明式模型 |
| 数据库 | SQLite（WAL + busy_timeout 5s） | 系统内置 | 单人本地；1 万次任务 2~5GB 远低于舒适区 |
| VLM 主模型 | qwen-vl-max-latest（DashScope compatible-mode） | latest | 国内直连；价格 1/3~1/5；中文图纸 OCR 强 |
| VLM 适配 | openai-python | 1.51.0 | 统一抽象，一键切换 gpt-4o/Claude |
| PDF→PNG | PyMuPDF | 1.24.9 | 150-200 DPI 喂 VLM |
| DOCX 解析 | python-docx | 1.1.2 | 说明书 + 审图清单 |
| 大 JSON 流式 | ijson | 3.3.0 | 23M/16,712 组件绝不整载 |
| 队列 | 进程内 asyncio.Queue + SQLite 任务表（自研~150 行） | — | 不引入 Celery/Redis |
| 实时进度 | SSE | — | 单机单人无需 WebSocket |
| 部署 | 本地 Mac：uvicorn :8000 + next :3000 | — | rewrites 代理避免 CORS |

**分层架构**：表现层（Next.js 三栏）→ 接口层（FastAPI routers 只编排）→ 业务层（services: indexer/rule_engine/rule_dsl/vlm_client/prompts/evidence/aggregator）→ 异步层（worker: asyncio.Queue + Semaphore(3)）→ 数据层（SQLAlchemy→SQLite/ijson/PyMuPDF/python-docx）。

**目录结构**（硬规则：单文件 ≤300 行、入口只装配、原始大 JSON 永不进前端）：

```text
zhongji_v4/
├── backend/
│   ├── pyproject.toml
│   └── app/
│       ├── main.py                # 仅装配
│       ├── core/{config,db,logging}.py
│       ├── api/v1/{projects,rules,files,health}.py
│       ├── models/    # 4 表 SQLAlchemy
│       ├── schemas/   # Pydantic
│       ├── services/{indexer,rule_engine,rule_dsl,vlm_client,prompts,evidence,aggregator}.py
│       ├── workers/{queue,runner}.py
│       └── data/rules_40.json     # 40 项规则声明（source: json_field|spatial|vlm）
├── frontend/
│   ├── package.json
│   ├── app/{layout.tsx,page.tsx,projects/[id]/page.tsx}
│   ├── components/{content-tree,rule-list,evidence-panel,pdf-viewer}/
│   └── lib/api.ts                 # 由 openapi.yaml 生成
├── data/api_json/ ...             # 输入底座（只读引用）
└── .workbuddy/{research,specs,decisions,memory}/
```

**两层状态机**：

- 任务级：`created →(start)→ running →(全部终态)→ aggregating → completed`；`failed`/`interrupted`（重启恢复，允许按项重跑）；`incomplete`（文件缺失/sha256 不匹配）。
- 规则项级：`pending → running(engine=rule|vlm) → pass|fail|warning|skipped|error`；error 重试 ≤2 次（退避 3s/9s），不阻塞其余项。

## 5. API 端点清单（锁定——开发时以此为唯一依据）

> 架构师在 Phase 2 同时产出 `openapi.yaml`，前端据此生成 TS 类型。

统一响应 `{code, data, message}`；错误码：0 成功 / 4001 文件缺失 / 4002 sha256 不匹配 / 4090 状态冲突 / 4290 VLM 限速 / 5001 规则引擎异常 / 5002 VLM 调用失败。MVP 无鉴权。

| # | Method | Path | 功能 | 关键出入参 |
|---|--------|------|------|-----------|
| 1 | GET | /api/v1/health | 存活+依赖检查 | db 可写、VLM key 已配置 |
| 2 | GET | /api/v1/rulesets | 40 项规则清单（含 source 分流） | items[40] |
| 3 | POST | /api/v1/projects | 创建任务（客户输入 3 项+文件引用） | {customer_inputs, files:[{kind,path}]} |
| 4 | GET | /api/v1/projects | 任务列表（分页） | items/total/page/limit/hasMore |
| 5 | GET | /api/v1/projects/{id} | 详情+聚合结论+各域统计 | status, per_domain_summary |
| 6 | POST | /api/v1/projects/{id}/start | 触发审图（幂等：非终态 409） | {task_status} |
| 7 | GET | /api/v1/projects/{id}/rules | 40 项结果（可过滤 ?domain=&verdict=） | verdict/engine/evidence 引用 |
| 8 | GET | /api/v1/projects/{id}/rules/{rule_key} | 单项详情：证据原文+定位锚点+VLM 原始返回 | evidence 含 page/rect/text |
| 9 | POST | /api/v1/projects/{id}/rules/{rule_key}/rerun | 单项重跑 | 幂等键 rule_key |
| 10 | GET | /api/v1/projects/{id}/events | SSE 进度流 | event: rule_done |
| 11 | GET | /api/v1/files/{file_id} | 原始 PDF 流式 | Range 支持 |
| 12 | GET | /api/v1/files/{file_id}/pages/{page} | PDF 页 PNG（VLM 与前端同源） | ?dpi=150 |
| 13 | GET | /api/v1/projects/{id}/report | 导出报告 | ?format=md |

## 6. 数据库表清单（锁定）

| 表 | 核心字段 | 索引 |
|----|----------|------|
| projects | id, name, status, customer_inputs(JSON), created_at, updated_at, finished_at | status, created_at |
| project_files | id, project_id(FK), kind(api_json/spatial/pdf/docx/trademark), path, sha256, size_bytes, indexed_at | project_id, sha256 |
| rule_results | id, project_id(FK), domain, rule_key, verdict(pass/fail/warning/skipped/error), engine(rule/vlm), evidence(JSON: 原文+page+rect+file_id), vlm_raw(JSON), tokens_in/out, cost_cny, latency_ms, status, attempts, error | (project_id, rule_key) 唯一, (project_id, verdict) |
| job_events | id, project_id(FK), rule_key, event_type, payload(JSON), created_at | project_id, created_at |

原始三件套只存路径+sha256 引用不拷贝；PNG 页缓存 LRU 30 天可清理。

## 7. 页面清单（锁定——MVP 仅 3 页）

| 页面 | 路由 | 核心组件 | 对应 API | 备注 |
|------|------|----------|----------|------|
| 仪表盘（任务列表+新建入口） | `/` | KPI 卡片、最近任务表格（行含分段进度条）、空状态引导 | 4, 5 | 历史页 Backlog，本页承担 |
| 任务创建 | Drawer（560px 右滑） | 3 步分步表单：①多文件上传（类型校验标签）②客户输入 3 项 ③确认提交 | 3, 6 | 提交后跳详情自动开审 |
| 审图详情（核心三栏） | `/projects/[id]` | 左·PDF 渲染（页码/缩放/搜索工具栏+高亮 overlay）｜中·8 域 Accordion+全局分段进度条｜右·单条详情+证据区 | 5, 7, 8, 9, 10, 11, 12 | `[`/`]` 折叠、`j/k` 移动、`Cmd+F` 搜索 |

<1280px 时中/右栏收起为抽屉；<768px 不支持完整审图。

## 8. 设计 Token（锁定——浅色优先，设计师 v1.1.0 已回填）

> 主题：**浅色优先**（用户 2026-08-28 拍板）。母版：Linear（浅色模式）+ Bluebeam Revu（领域交互）。深色变体已在 `design-tokens.json` 的 `tokens.color-dark.*` 分组预留，通过 `[data-theme="dark"]` 后续启用，本次不实现。
> **机器可读源**：`/Users/dou/work/zhongji_v4/.workbuddy/research/design-tokens.json`（v1.1.0）——前端实现以该文件为唯一 Token 来源，禁止裸值。

**A1-Identity 浅色基线**：

| Token | 值 | 用途 |
|---|---|---|
| `--bg` | `#F7F8FA` | 页面背景（微冷灰白，与 PDF 白底连续） |
| `--surface` | `#FFFFFF` | 一级面板（中栏/右栏），1px 边框 `#E2E5EA` 分层 |
| `--fg` | `#191D24` | 主文本（14.8:1） |
| `--fg-2` | `#3D4653` | 次级文本（9.1:1） |
| `--muted` | `#6B7280` | 副文本（4.7:1 AA） |
| `--accent` | `#2563EB` | 工业钢蓝（白底 5.2:1 AA；hover `#1D4ED8` / active `#1E40AF`） |

**状态色（两档制：深档文本/图标，亮档进度条填充）**：

| 状态 | 文本色 | 进度条色 | 标签底 |
|---|---|---|---|
| 通过 | `--success #15803D`（5.0:1） | `--success-strong #16A34A` | `rgba(21,128,61,0.10)` |
| 待审 | `--warn #B45309`（5.0:1，原 `#EAB308` 白底 1.9:1 已弃用） | `--warn-strong #D97706` | `rgba(180,83,9,0.10)` |
| 不通过 | `--danger #DC2626`（4.8:1） | 同色 | `rgba(220,38,38,0.10)` |

**证据高亮（白底图纸校准）**：边框 `--highlight-evidence-border #B45309`（amber-700，2px，白纸 5.0:1）+ 填充 `--highlight-evidence rgba(217,119,6,0.14)`。

> 图标：lucide-react@0.454.0，尺寸 16/20/24px，strokeWidth=2，全项目唯一。
> 字体：`--font-display/body`: "Inter","Noto Sans SC",-apple-system,"PingFang SC","Microsoft YaHei"; `--font-mono`: "JetBrains Mono" 等。

间距 4px 基准（4~64 共 10 档）；圆角 6/8/12/9999px；阴影三档+focus-ring 2px 蓝。

**三栏宽度**（1920×1080）：全局左导航 56px 固定｜左栏 `calc(100% - 820px)` 最小 720px 弹性｜中栏 380px（`[` 折叠）｜右栏 420px（`]` 折叠）。2560 下中/右 400/440px。

**证据跳转高亮交互**：跨页 400ms / 同页 300ms `cubic-bezier(0.2,0,0,1)`；高亮框 150ms 入场（opacity+scale 1.02→1），持续 2.5s 淡出留 1px dotted 锚点；多证据 N 个数字角标矩形 + 右栏 (1/3) 切换；`prefers-reduced-motion` 时瞬时跳转。

**状态可视化**：中栏顶部 48px 分段进度条（绿/红/琥珀按比例）；单条标签 4 态（通过 CheckCircle 绿 / 不通过 XCircle 红 / 待审 MinusCircle 琥珀 / 不适用 Slash 灰）；三态文字+颜色双通道（色弱可用，WCAG AA）。

## 9. 验收标准（EARS——QA 与自检唯一依据）

| 编号 | 功能 | 验收标准 | 优先级 |
|------|------|----------|--------|
| AC-01 | 全量判定 | When 用户已载入 8 份文件并填写客户输入后点击开始审核，系统**必须**在 p95<5min 内使 40 项全部到达终态（pass/fail/warning/skipped）且 8 域分组完整展示 | P0 |
| AC-02 | 证据跳转 | When 用户点击某结论的证据原文，系统**必须**跳转到对应 PDF 页并以琥珀边框+填充高亮证据矩形 | P0 |
| AC-03 | 双方证据 | When 引擎执行文档/图纸一致性比对（如净重），结论**必须**附"说明书取值 X / 总图取值 Y"双方证据原文 | P0 |
| AC-04 | VLM 强制路径 | When 审核商标图 6 项，系统**必须**走 VLM 通道且结论附图面原文描述 | P0 |
| AC-05 | VLM 失败降级 | If VLM 返回结构化结果无法解析或调用失败，该单项**必须**降级为"需人工复核"并允许重试，且不阻塞其余 39 项 | P0 |
| AC-06 | 必填校验 | If 客户未选"常规修改原因"任何枚举值，表单**必须**拦截提交并提示必填 | P0 |
| AC-07 | sha256 锚定 | If JSON 与 PDF 的 sha256 不匹配，任务**必须**置 incomplete 并返回 4002，而非产出错误证据 | P0 |
| AC-08 | pairRelations 空 | If 依赖 pairRelations 的规则遇 spatial 为空（如顶板装配），该项**必须**降级 warning（on_missing: warning）而非 fail | P1 |
| AC-09 | 断网可用 | If VLM API 不可达，规则引擎类 24 项**必须**仍可完成（降级可用） | P1 |
| AC-10 | 重启恢复 | When 进程重启，running 中的任务**必须**标记 interrupted 并允许整任务或按项重跑 | P1 |
| AC-11 | 性能 | 规则引擎单项**必须** <2s；前端首屏**必须** <3s | P1 |
| AC-12 | Key 安全 | API key **必须**本地存储不出现在日志；图纸数据不上传（仅 VLM 必要页 PNG 外发） | P0 |
| AC-13 | 重点项警示 | 22 个标 * 项（docx 原文实测）在中栏**必须**显示显著警示标签（文字+颜色双通道），前端直接以 rules_40.json 的 is_starred 字段驱动渲染 | P1 |
| AC-14 | 无 emoji | 全部 UI 图标**必须**来自 lucide-react@0.454.0，禁 emoji、禁第二套图标库 | P0 |

## 10. 边界与约束

- macOS 本地运行；Chrome/Safari 最新 2 版；不支持 IE。
- 响应式断点：<1280px 中/右栏转抽屉；<768px 仅任务列表。
- 大文件：JSON 最大 23M——服务端 ijson 流式，前端永不整包加载。
- 空状态：未载文件时审核按钮禁用+引导文案；加载态：单项目超时 60s 标"需人工复核"。
- 版本号格式差异（21A-00 vs 21A00）需归一化比对。
- 文案集中管理，暂不做 i18n。

## 11. 内嵌已知坑（从架构师实测与经验沉淀）

| 坑 | 技术栈指纹 | 根因 | 修法 |
|----|------------|------|------|
| 23M api.json 整载 OOM | ijson/big-json | referencedComponents 16,712 项 | 首次索引 ijson 流式入 SQLite 索引表；判定只查索引表 |
| JSON 与 PDF 版本错位 | sha256 | 抽取与导出非同版 | 注册时校验 sourceSha256/pdfExport.sha256，不匹配→incomplete 4002 |
| spatial pairRelations 为空 | spatial | 顶板装配实测 0 项 | 规则 DSL 显式 on_missing: warning |
| VLM 自由文本返回 | vlm | 未强制结构化 | 提示词强制 JSON schema；解析失败重试≤2 次；温度 0 |
| VLM 限速 429 | dashscope | 个人档并发 5~10 | Semaphore(3)+指数退避；连续失败 2 次单项 error |
| SQLite 并发写锁 | sqlite | SSE 读+worker 写 | WAL+busy_timeout 5000+单写者协程 |
| 进程重启丢任务 | asyncio | 队列在内存 | 状态全落 SQLite；启动时 running→interrupted |
| 图片 token 失控 | vlm | 高分辨率截图 | 统一 150 DPI+长边≤2200px |
| 高亮坐标错位 | pdfjs | PNG 坐标 vs PDF 原生坐标 | 一次性标定换算参数写入 evidence |
| docx 表格首列读空 | python-docx | 合并单元格 | XML 级解析（PM 已验证） |

## 12. 端到端验证步骤（Spec 锁定的验收执行）

```bash
# 1. 启动
cd backend && uvicorn app.main:app --port 8000
cd frontend && npm run dev          # http://localhost:3000

# 2. 健康检查（断言：VLM key 已配置）
curl http://localhost:8000/api/v1/health

# 3. 核心成功流：创建任务（总装配三件套+商标图+3 项客户输入）
curl -X POST http://localhost:8000/api/v1/projects -H "Content-Type: application/json" \
  -d '{"customer_inputs":{"tech_req":"...","new_material":"...","revision_reason":"标准更新"}, ...}'
# 断言：返回 project id；start 后 10 分钟内 40 项全部离开 pending
# 断言：JSON 类项有 evidence 原文+跳转锚点；商标类项 engine=vlm 且 vlm_raw 可展开

# 4. 交互验证：点击证据 → PDF 跳转对应页 + 琥珀高亮矩形

# 5. 关键错误流：删除一个 spatial 文件再建任务
# 断言：任务 incomplete（4002），不崩溃
```

## 13. 变更记录

| 日期 | 变更内容 | 原因 | 影响范围 |
|------|----------|------|----------|
| 2026-08-28 | 初版锁定 | 用户确认三文档 | - |
| 2026-08-28 | 主题深色优先 → **浅色优先** | 用户拍板 | §8 设计 Token、前端全部组件 |
| 2026-08-28 | 页面清单收敛为 3 页（仪表盘/创建/详情） | 历史/设置页属 Backlog，避免范围蔓延 | §7 |
| 2026-08-28 | §8 回填浅色 Token 最终值（设计师 v1.1.0）；状态色改两档制；证据高亮琥珀加深至 amber-700 | 浅色 AA 校准 | §8、状态标签组件 |
| 2026-08-28 | 分流数字修订：F3/F4 = 24/16 → **22/18**（doc_compare 12 + spatial 10 + vlm 18） | 实测：商标图 3 条一致性项无 JSON 强制走 VLM（doc_anchor 注入说明书基准值）；CHAS-04 地板钉排布 spatial 实测有坐标转规则引擎 | §2、后端引擎分流 |
| 2026-08-28 | 标 * 重点项：12 → **22**（docx 原文 XML 级实测）；前端以 rules_40.json 的 is_starred 字段驱动 | PM 初报 12 为估算，以源文档实测为准 | AC-13、中栏警示标签 |
| 2026-08-28 | MAN-04 引用标准最新性：规则引擎**只出 warning** 供人工复核 | 标准版本无法联网核验，内置快照过时即误报 | AC-01 例外说明 |
| 2026-08-28 | 图号提取正则修订为 9 字符 `\d{3}[0-9A-Z]{6}`（QA 实测真实图号 000A22G1B）；extract_pdf_texts 起始页参数修正；sha256 锚定守卫增强：图纸类文件（api_json/pdf/spatial）图号无法识别时注册期即 400+4002 拒绝 | QA Phase 4 验收 P0-1/P0-2/DEFECT-003 修复；防异常文件名绕过锚定校验与 '' 键互相覆盖 | §4 数据链路、后端 register_files、AC-07 |
| 2026-08-30 | 商标图 VLM 多文件输入：TM-01/TM-04 总图随商标图一并送审（call_files 多文件入口）；缺对比基准强制 warning；VLM 超时 60s→240s 可配置；token 统计取 API response.usage | 用户实测发现 TM-01 只喂商标图；专用推理端点双图实测 77s 超旧超时 | §4 数据链路、vlm_client、worker、prompts |
| 2026-08-30 | 分流修订 22/18 → **34/6**：12 条装配图规则（CHAS-02/DOOR-03/04/05/FRONT-03/04/GEN-01/02/03/ROOF-01/SIDE-01/02）VLM 转 JSON 引擎，VLM 仅留商标图 TM-01~06；API 响应结构升级（project/summary/per_domain_summary）；真实数据 E2E：pass17/fail11/warning10/skipped2 | 用户决策“除商标图外 JSON 数据审核即可”；审查确认 12 条 selector 均走 BOM/sheets/notes/weldSymbols/pairRelations 结构化数据且真实数据支撑 | §2、§5、§9、后端引擎、前端 evidence-panel |
