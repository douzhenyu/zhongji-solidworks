# 中集智能审图 MVP｜技术架构方案（Phase 1 调研稿）

> 架构师：高见远｜日期：2026-08-28｜状态：待 team-lead 与用户确认
> 本文档遵循「规格即契约」原则：钉死版本、点名接口、明确不做、内嵌已知坑。
> P0 规则遵守：全文无 emoji；图标库已锁定一套 SVG（见 3.6）。

---

## 0. 数据底座实测结论（读自真实文件，非猜测）

### 0.1 `_spatial.json`（以 000A22G1R 顶板装配，16K 为例）

顶层 schema：

```text
{
  extractorVersion: str, generatedAtUtc: str, solidWorksRevision: str,
  sourceDrawing: str, sourceSha256: str,
  referenceAssembly: str, referenceConfiguration: str, referenceView: str,
  coordinateConvention: str,
  contactToleranceMm: float, detailedDistanceLimitMm: int,
  ruleConfigPath: str, pairAnalysisStrategy: str,
  potentialLeafPairCount / configuredCandidatePairCount / componentCount / leafComponentCount: int,
  drawingViews: list[View],          # 1 项：name/type/scaleDecimal/positionSheetMm/outlineSheetMm/modelToViewTransform
  components: list[Component],       # 6 项：id/componentId/name/parentId/path/depth/leaf/
                                     #   materialName/sheetMetalThicknesses/assemblyBoundsMm/transformToRoot...
  mates: list[Mate],                # 8 项：key/type/alignment/entities
  pairRelations: list[PairRelation],# 顶板装配为空（其他装配体有值：相邻/接触/干涉/缝隙候选对）
  summary: {analyzedPairs, exactDistancePairs, adjacentPairs, touchingPairs, interferingPairs, seamCandidatePairs},
  diagnostics: list[str]
}
```

要点：spatial 是「结构化几何关系底座」——`components`（含钣金厚度/包围盒）、`mates`、`pairRelations`（含接触/干涉/缝隙候选）直接支撑装配类规则走规则引擎判定。

### 0.2 `_api.json`（以 000A22G1G 总装配，23M 为例）

顶层 schema：

```text
{
  extractorVersion, generatedAtUtc, solidWorksRevision, sourcePath, sourceSha256: str,
  openErrors/openWarnings: int, title: str, documentType(int)/documentTypeName: str,
  customProperties: list[64]  {name, rawValue, resolvedValue, resultCode, wasResolved, linked},
  dependencies: list[384] str,
  sheets: list[1] {name, paperSize, widthMeters, heightMeters, properties, templateName, sheetFormatName, views},
  referencedComponents: list[16712] {viewName, name, path, referencedConfiguration, suppressionState,
    hidden, totalTransform, approximateAssemblyBoundsMm, persistentReferenceBase64,
    documentType, materialName, materialDatabase, sheetMetalThicknesses},
  pdfExport: {path, success, errors, warnings, sha256},
  diagnostics: list
}
```

要点：
- **23M 主因是 `referencedComponents` 16,712 项**（每项含 `persistentReferenceBase64` 大字段）。**绝对不能整文件加载进前端，也不能每次全量解析进内存**。后端需用 `ijson` 流式索引或一次性预处理成 SQLite 索引表（见 8 坑 1）。
- `customProperties`（64 项）是图面属性类规则（标题栏/比例/材料标记等）的直接证据源。
- `pdfExport.path/sha256` 提供 PDF 与 JSON 的同源校验锚点，可用于「证据原文 + 点击跳转高亮」的坐标对齐。

---

## 1. MVP 技术选型总表（锁定版本）

| 层 | 选型（锁定） | 版本 | 理由 |
|---|---|---|---|
| 前端框架 | Next.js（App Router，SSR 关闭走纯 SPA 导出亦可选） | **14.2.15** | Phase 0 已拍板；团队熟悉；App Router 布局适合三栏界面 |
| 前端语言 | TypeScript | **5.4.5** | 类型安全，Spec 契约直接生成类型 |
| UI 样式 | Tailwind CSS + shadcn/ui | **tailwindcss 3.4.13 / shadcn-ui (CLI 0.8.0)** | 快速搭三栏布局；组件可拷贝可改 |
| 图标库（唯一） | **lucide-react** | **0.454.0**（npm: `lucide-react@0.454.0`，https://lucide.dev，MIT） | P0 锁定；纯 SVG、React 原生、尺寸统一 16/20/24（strokeWidth 2）；全项目唯一图标来源，禁止混用其他图标库与 emoji |
| PDF 渲染 | pdfjs-dist（前端预览+高亮锚点） | **4.6.82** | 浏览器端渲染 PDF 页面 + 文本层坐标，支撑证据跳转高亮 |
| 后端框架 | FastAPI + Uvicorn | **fastapi 0.115.0 / uvicorn 0.30.6** | Phase 0 已拍板；Pydantic 原生；异步并发跑 VLM 调用 |
| 后端语言 | Python | **3.12.x** | 与 SolidWorks 抽取链路（同 Python 生态）一致 |
| 数据校验 | Pydantic | **2.9.2**（随 FastAPI 0.115 锁） | 请求/响应 schema 即契约 |
| ORM/DB 访问 | SQLAlchemy | **2.0.35** | 声明式模型 + 异步可选；对 SQLite 够用 |
| 数据库 | SQLite（WAL 模式） | 系统内置（macOS sqlite3） | 单人本地；评估见 2.2 |
| VLM 主模型 | 通义千问 qwen-vl-max（DashScope 兼容模式） | `qwen-vl-max-latest` | 见 2.1 |
| VLM 适配层 | OpenAI SDK 指向兼容端点 | **openai-python 1.51.0** | 统一抽象，模型可切换（用户决策速记要求） |
| PDF→图片（喂 VLM） | PyMuPDF | **1.24.9** | 服务端把 PDF 页渲染成 PNG（150-200 DPI） |
| DOCX 解析 | python-docx | **1.1.2** | 解析说明书 CIMC20-21A.docx 与 智能审图.docx（40 项规则清单） |
| JSON 流式解析 | ijson | **3.3.0** | 23M api.json 不整载内存 |
| 任务队列 | 进程内 asyncio 队列 + SQLite 任务表（自研 ~150 行） | — | 见 2.4，不引入 Celery/Redis |
| 实时进度 | SSE（Server-Sent Events） | — | 单机单人，无需 WebSocket |
| 部署 | 本地 Mac：`uvicorn app.main:app --port 8000` + `npm run dev`（或 `next build && next start --port 3000`） | — | 见第 7 节 |

---

## 2. 关键选型对比与结论

### 2.1 VLM API 选型（核心决策）

对比对象按任务书：GPT-4V 系（现役为 gpt-4o / gpt-4.1）、Claude（3.5 Sonnet 已被 4.5 Sonnet 接替）、通义千问 VL。价格为 2026-08 查询的公开牌价（1M tokens）：

| 模型 | 输入价 | 输出价 | 上下文 | 图片计费 | OpenAI 兼容 | 国内直连 | 备注 |
|---|---|---|---|---|---|---|---|
| **通义 qwen-vl-max（DashScope）** | **约 ¥1.6~3** | **约 ¥4~9** | 128K~131K | 图按像素折算 token，约 0.25~1.5k tok/图 | **是**（compatible-mode/v1） | **是** | 中文图纸理解/OCR 强；人民币计费 |
| 通义 qwen-vl-plus | 约 ¥0.8~1.5 | 约 ¥2~4 | 128K | 同上 | 是 | 是 | 便宜备选，精度低于 max |
| OpenAI gpt-4o | $2.50 | $10.00 | 128K | 85（low）~1105（high）tok/图 | 原生 | 否（需代理） | 能力第一梯队；美元卡支付 |
| OpenAI gpt-4.1 | $2.00 | $8.00 | 1M | 类似 | 原生 | 否 | 长上下文 |
| OpenAI gpt-4o-mini | $0.15 | $0.60 | 128K | 计费口径有已知异常（见 8 坑 5） | 原生 | 否 | 极便宜，精度有限 |
| Claude Sonnet 4.5 | $3.00 | $15.00 | 200K~1M | 图输入 $3/M | 半（需转译层） | 否 | 工程图理解极强；最贵且支付门槛最高 |
| （旧）GPT-4V gpt-4-turbo | $10.00 | $30.00 | 128K | — | 原生 | 否 | 已被 4o 取代，不选 |

**结论：主模型锁定 `qwen-vl-max-latest`（DashScope OpenAI 兼容端点），重判定项备选 `qwen-vl-plus` 做初筛；通过统一适配层保留 gpt-4o / Claude Sonnet 4.5 一键切换能力。**

理由：
1. 部署形态是「本地 Mac 单人」，qwen 国内直连无需代理，配置和运维成本最低（学习成本权重高）。
2. 输入价约为 gpt-4o 的 1/3~1/2、Claude 的 1/5~1/7，月审图量越大差距越明显。
3. 中文工程图纸（标注、汉字注释、GB 标准）的识别是 qwen 系强项；审图证据需要「证据原文」级准确 OCR。
4. DashScope 提供 OpenAI 兼容协议（`https://dashscope.aliyuncs.com/compatible-mode/v1`），满足用户「VLM 调用必须支持 OpenAI 兼容协议」的既定决策，切换 gpt-4o 只改 base_url + model + key。
5. 限速：DashScope 默认 QPS/并发按账号等级（个人通常 5~10 并发起步，可提额）。40 项规则中预计 VLM 项 ≤20，串行+3 并发即可在数分钟内跑完，不构成瓶颈。

### 2.2 数据库：SQLite（结论：够用，锁定）

1 万次审图任务存储量估算：

| 内容 | 单次体积 | 1 万次 |
|---|---|---|
| 判定结果（40 项 × verdict + 证据引用 + 结论文本） | 约 200~500 KB | 2~5 GB |
| VLM 调用审计（tokens/成本/延迟，40 行内） | 约 30 KB | 0.3 GB |
| 原始三件套（JSON/PDF/spatial） | **只存路径+sha256 引用，不拷贝** | 0 |
| PDF 页 PNG 缓存（可清理，LRU 保留 30 天） | 约 5~20 MB/次 | 上限 20 GB（可配置清理） |

- 2~5 GB 远低于 SQLite 百万行级舒适区；单人写、无并发写竞争。
- 开启 **WAL 模式** + `busy_timeout=5000`，读写不互相阻塞（SSE 轮询读 + worker 写）。
- 若未来多人/多机，迁移 PostgreSQL 只换连接串（SQLAlchemy 声明式模型无方言耦合）。**MVP 不预建此能力。**

### 2.3 规则引擎：自研轻量规则 DSL（结论）

| 方案 | 评估 | 结论 |
|---|---|---|
| JSONLogic（jsonlogic-py） | 只覆盖通用布尔表达式，缺少「对 spatial/components/pairRelations 的路径化取数、阈值、单位换算、证据回填」语义，硬套会把规则拆得支离破碎 | 否 |
| python rules-engine（durable-rules 等） | 面向业务流推理（RETE），重且与「逐项出证据原文」的诉求不匹配 | 否 |
| **自研轻量 DSL（JSON 声明式）** | 每条规则 = `{rule_key, domain, source: json_field\|spatial\|vlm, selector, op, params, evidence_path}`，解释器约 200 行；判定输出天然带 evidence 指针 | **是** |

理由：40 条规则里走引擎的项本质是「取数 → 比较 → 留痕」，声明式 JSON 规则表本身就是交付物（可审计、可编辑），且与 VLM 项在同一个规则清单里用 `source` 字段分流。

### 2.4 异步任务：进程内 asyncio 队列（结论：不引入 Celery/Arq）

| 方案 | 评估 | 结论 |
|---|---|---|
| Celery | 需 Redis/RabbitMQ broker，单人本地纯增运维面 | 否 |
| Arq | 仍需 Redis | 否 |
| **asyncio.Queue + SQLite 任务表 + 单 worker 协程** | 审图任务串行（单人本就一次审一套图）；单任务内 VLM 项用 `asyncio.Semaphore(3)` 并发；任务状态落 SQLite，进程重启后未完成任务标记 interrupted 可重跑 | **是** |

### 2.5 后端框架：FastAPI（结论）

FastAPI 0.115 vs Litestar vs Flask：Litestar 生态尚小（团队熟悉度权重高，否）；Flask 无原生 async/Pydantic，跑 40 项 VLM 并发调用别扭（否）。FastAPI 是 Phase 0 已拍板项且与 AI 场景最匹配，锁定 0.115.0。

### 2.6 前端：Next.js 14 App Router（结论）

- vs Remix：Remix 偏表单/全栈路由，审图是重客户端交互（三栏联动、PDF 高亮、轮询/SSE），Next + 大量客户端组件更顺。
- vs Vite+React：等价可行，但团队已定 Next，且 App Router 的 layout 天然承载三栏框架。锁定 14.2.15（不追 15，避免 RC 期 API 变动风险）。

---

## 3. 分层架构与目录结构

### 3.1 分层架构图

```text
┌───────────────────────────────────────────────────────────────┐
│ 表现层  Next.js 14 (SPA/SSR)                                  │
│  左栏·内容树 ── 中栏·40项审核列表 ── 右栏·详情+证据            │
│  pdfjs-dist 渲染 PDF + 文本层高亮锚点                          │
└──────────────┬────────────────────────────────────────────────┘
               │ REST /api/v1/* + SSE
┌──────────────▼────────────────────────────────────────────────┐
│ 接口层  FastAPI routers（只做参数校验与编排，不含业务）        │
├───────────────────────────────────────────────────────────────┤
│ 业务层  services                                              │
│   indexer     三件套/说明书/商标图 注册与 sha256 索引          │
│   rule_engine 声明式规则解释器（取数/比较/证据回填）           │
│   vlm_client  OpenAI 兼容适配层（qwen-vl-max 默认，可切换）    │
│   evidence    证据对象组装（原文+定位+跳转锚点）               │
│   aggregator  40 项结果聚合 → 审图报告                          │
├───────────────────────────────────────────────────────────────┤
│ 异步层  worker（asyncio.Queue + Semaphore(3) + SQLite 状态）   │
├───────────────────────────────────────────────────────────────┤
│ 数据层  SQLAlchemy 2.0 → SQLite(WAL)；ijson 流式读大 JSON；    │
│         PyMuPDF 渲染 PDF 页 PNG；python-docx 读说明书           │
└───────────────────────────────────────────────────────────────┘
```

### 3.2 目录结构（硬规则：单文件 ≤300 行、单一职责、入口只装配）

```text
zhongji_v4/
├── backend/
│   ├── pyproject.toml                 # 锁定上述版本
│   └── app/
│       ├── main.py                    # 仅装配：路由挂载、中间件、启动 worker
│       ├── core/
│       │   ├── config.py              # 端口/路径/VLM key（.env）
│       │   ├── db.py                  # engine/session/WAL 初始化
│       │   └── logging.py
│       ├── api/v1/
│       │   ├── projects.py            # 任务 CRUD + 触发
│       │   ├── rules.py               # 规则清单与结果查询
│       │   ├── files.py               # 文件与 PDF 页图服务
│       │   └── health.py
│       ├── models/                    # SQLAlchemy 模型（4 表）
│       ├── schemas/                   # Pydantic 请求/响应模型
│       ├── services/
│       │   ├── indexer.py
│       │   ├── rule_engine.py         # 声明式规则解释器
│       │   ├── rule_dsl.py            # DSL 定义与校验
│       │   ├── vlm_client.py          # OpenAI 兼容适配层
│       │   ├── prompts.py             # VLM 提示词模板（按域）
│       │   ├── evidence.py
│       │   └── aggregator.py
│       ├── workers/
│       │   ├── queue.py               # asyncio 队列与信号量
│       │   └── runner.py               # 任务执行状态机
│       └── data/
│           └── rules_40.json          # 40 项规则声明（source 字段分流 rule/vlm）
├── frontend/
│   ├── package.json                   # next 14.2.15 / tailwind 3.4.13 / lucide-react 0.454.0
│   ├── app/
│   │   ├── layout.tsx                 # 三栏布局骨架
│   │   ├── page.tsx                   # 任务列表/新建
│   │   └── projects/[id]/page.tsx     # 审图工作台（三栏）
│   ├── components/
│   │   ├── content-tree/              # 左栏
│   │   ├── rule-list/                # 中栏
│   │   ├── evidence-panel/            # 右栏：证据原文 + 跳转
│   │   └── pdf-viewer/               # pdfjs 封装 + 高亮 overlay
│   └── lib/api.ts                    # 由 openapi.yaml 生成的 TS 类型与 client
├── data/                              # 输入底座（只读引用，不拷贝不修改）
│   └── api_json/ ...                 # 现有 7 套三件套 + DOCX + 商标 PDF
├── docs/decisions/ADR-*.md
└── .workbuddy/research/architecture.md  # 本文档
```

### 3.3 数据流（一次审图）

```text
新建任务(客户输入表单 3 项) → indexer 注册文件(路径+sha256)
→ start → worker 逐条取 rules_40.json：
   source=json_field/spatial → rule_engine 取数判定 → evidence 回填
   source=vlm                → PyMuPDF 出 PNG → vlm_client(qwen-vl-max)
                                → 结构化 JSON 解析 → evidence 回填
→ 全部终态 → aggregator 聚合 → SSE 推 completed
→ 前端中栏 40 项可点击 → 右栏证据 → 点击证据 → pdfjs 定位页码+矩形 → 高亮
```

### 3.4 审图核心流程状态机（两层）

任务级：

```text
created ──start──► running ──全部终态──► aggregating ──► completed
   │                 │                                    ▲
   │                 ├─任一致命错误──► failed ──rerun──►───┘
   └──上传未齐──► incomplete（等待补文件）
进程重启：running 中的任务标记 interrupted，允许整任务或按项重跑
```

规则项级（40 项各自独立）：

```text
pending → running(engine=rule | engine=vlm)
running → pass | fail | warning | skipped（输入缺失）
running → error（可单项重试，重试次数 ≤2，指数退避）
```

---

## 4. API 端点清单（v1，≥8 个）

统一响应：`{code, data, message}`；鉴权：本地单人，MVP 不做鉴权（out-of-scope）。Phase 1.5 将据此输出 `openapi.yaml`（前端 TS 类型、后端实现、MSW mock 的唯一契约）。

| # | Method | Path | 用途 | 关键请求/响应 |
|---|---|---|---|---|
| 1 | GET | `/api/v1/health` | 存活与依赖检查 | 返回 db 可写、VLM key 已配置 |
| 2 | GET | `/api/v1/rulesets` | 8 域 40 项规则清单（含 source 分流） | `data.items[40]` |
| 3 | POST | `/api/v1/projects` | 创建审图任务（客户输入 3 项 + 文件引用） | body: `{customer_inputs:{...}, files:[{kind,path}]}`；resp: project |
| 4 | GET | `/api/v1/projects` | 任务列表（分页 `?page=&limit=`） | `items/total/page/limit/hasMore` |
| 5 | GET | `/api/v1/projects/{id}` | 任务详情 + 聚合结论 + 各域统计 | 含 status、per_domain_summary |
| 6 | POST | `/api/v1/projects/{id}/start` | 触发审图（幂等：非终态返回 409） | resp: `{task_status}` |
| 7 | GET | `/api/v1/projects/{id}/rules` | 40 项判定结果（含 verdict/engine/evidence 引用） | 支持过滤 `?domain=&verdict=` |
| 8 | GET | `/api/v1/projects/{id}/rules/{rule_key}` | 单项详情：证据原文 + 定位锚点 + VLM 原始返回 | evidence 含 page/rect/text |
| 9 | POST | `/api/v1/projects/{id}/rules/{rule_key}/rerun` | 单项重跑（error 项） | 幂等键 rule_key |
| 10 | GET | `/api/v1/projects/{id}/events` | SSE 进度流（item 级状态推送） | `event: rule_done` |
| 11 | GET | `/api/v1/files/{file_id}` | 原始文件服务（PDF 流式） | Range 支持 |
| 12 | GET | `/api/v1/files/{file_id}/pages/{page}` | PDF 页 PNG（VLM 输入与前端预览同源） | `?dpi=150` |
| 13 | GET | `/api/v1/projects/{id}/report` | 导出聚合报告（JSON/Markdown） | `?format=md` |

错误码：`0` 成功；`4001` 文件缺失/校验失败；`4002` sha256 不匹配；`4090` 任务状态冲突；`4290` VLM 限速退避中；`5001` 规则引擎异常；`5002` VLM 调用失败（含原始错误体）。

---

## 5. 数据库表清单（SQLite，4 表 + 索引）

| 表 | 关键字段 | 索引 |
|---|---|---|
| `projects` | id, name, status, customer_inputs(JSON), created_at, updated_at, finished_at | status, created_at |
| `project_files` | id, project_id(FK), kind(api_json/spatial/pdf/docx/trademark), path, sha256, size_bytes, indexed_at | project_id, sha256 |
| `rule_results` | id, project_id(FK), domain, rule_key, verdict(pass/fail/warning/skipped/error), engine(rule/vlm), evidence(JSON: 原文+page+rect+file_id), vlm_raw(JSON), tokens_in/out, cost_cny, latency_ms, status, attempts, error | (project_id, rule_key) 唯一, (project_id, verdict) |
| `job_events` | id, project_id(FK), rule_key, event_type, payload(JSON), created_at | project_id, created_at |

VLM 调用审计并入 `rule_results`（tokens/cost/latency），MVP 不单独拆表——单人本地无对账需求。

---

## 6. 月度成本估算

假设：月审图 300~500 套；每套 40 项中约 22~28 项走规则引擎（¥0），12~18 项走 VLM；每次 VLM 调用 = 1~3 张页面 PNG（每张 150 DPI 约 0.6~1.5k tokens）+ 提示词约 0.6k tokens + 输出约 0.3k tokens ≈ 2~4k tokens。

| 项 | 估算 |
|---|---|
| VLM（qwen-vl-max，按 ¥2/M 输入 + ¥6/M 输出混合 ~¥3.5/M 计） | 每套 12~18 次 × ~3k tokens = 36~54k tokens ≈ ¥0.13~0.19/套；月 500 套 ≈ **¥65~95** |
| 若全量切 gpt-4o（$2.5/$10） | 约 3~4 倍 ≈ ¥200~350/月（未含代理成本） |
| 若全量切 Claude Sonnet 4.5（$3/$15） | 约 5 倍 ≈ ¥330~480/月 |
| 服务器 | ¥0（本地 Mac） |
| 存储 | ¥0（本地磁盘，PNG 缓存可自动清理） |
| **合计（qwen 方案）** | **约 ¥60~110/月**；预留波动上限 ¥300/月 |

开发成本（据成本参考模型）：本地工具型 MVP + AI 辅助交付约 4~6 周（约 2~3 人月折算），符合 PM 排期预期，由 PM 侧细化。

---

## 7. 本地部署与启动

```bash
# 后端（:8000）
cd backend && uv venv && source .venv/bin/activate
uv pip install -e .            # 版本已在 pyproject 锁定
cp .env.example .env           # 填 DASHSCOPE_API_KEY、DATA_DIR
uvicorn app.main:app --reload --port 8000

# 前端（:3000）
cd frontend && npm ci
npm run dev                    # 开发；生产：npm run build && npm start

# 环境变量（.env）
DASHSCOPE_API_KEY=sk-***
VLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
VLM_MODEL=qwen-vl-max-latest
VLM_BACKUP_MODEL=qwen-vl-plus
DATA_DIR=/Users/dou/work/zhongji_v4/data
DB_PATH=./app.db
```

前端通过 `NEXT_PUBLIC_API_BASE=http://localhost:8000` 访问后端；MVP 用 Next 的 `rewrites` 代理 `/api` 到 8000，避免 CORS。

---

## 8. 已知坑与对策（内嵌为硬约束）

1. **23M api.json 不能整载**：`referencedComponents` 16,712 项。首次索引时用 `ijson` 流式提取必要字段入 SQLite 索引表；规则判定只查索引表，绝不 `json.load` 全文。前端永不接收该文件原始内容。
2. **sha256 锚定**：文件注册时校验 `sourceSha256/pdfExport.sha256`，防「JSON 与 PDF 不是同一版图纸」造成假证据。不匹配 → 任务置 `incomplete` 并报 `4002`。
3. **spatial 的 pairRelations 可能为空**（顶板装配实测为 0）：依赖 pairRelations 的规则必须能降级到「证据不足 → warning」而非硬性 fail；规则 DSL 里显式声明 `on_missing: warning`。
4. **VLM 输出必须结构化**：提示词强制返回 JSON schema（判定/证据原文/页码/置信度），后端 `json.loads` 失败即重试（≤2 次，退避 3s/9s）；温度 0；禁用自由文本模式。
5. **OpenAI 图片计费口径坑**：gpt-4o-mini 等模型 low/high detail 的 patch 计费存在不一致（社区实测）。选 qwen 时同样要在 `vlm_calls` 记录实测 tokens 对账；截图统一 150 DPI + 长边 ≤2200px 控制 token。
6. **SQLite 并发写**：WAL + `busy_timeout=5000` + 单 worker 协程单写者；SSE 只读不阻塞。
7. **进程重启丢任务**：任务/规则项状态都在 SQLite，启动时把 `running` 置 `interrupted` 并允许按项重跑（幂等键 project_id+rule_key）。
8. **VLM 限速与失败**：Semaphore(3) 起步；429/超时 → 指数退避；连续失败 2 次单项置 error 不阻塞其余 39 项。
9. **商标图 PDF 无 JSON**（CIMC20GP_26A-00）：规则清单中该项 `source` 硬编码 `vlm`，不做兜底猜测。
10. **高亮定位**：pdfjs 文本层坐标（相对 150 DPI PNG 的 VLM 视图）与 PDF 原生坐标做一次性标定换算，标定参数写入 evidence，前端不自行猜比例。
11. **图标纪律**：所有功能图标只用 `lucide-react@0.454.0`，尺寸仅 16/20/24 三档、`strokeWidth=2`；禁止 emoji、禁止引入第二套图标库（含 antd/iconify）。

---

## 9. 本次不做（Out of Scope）

- 不做用户体系/鉴权/多租户（单人本地）
- 不持久化客户主数据（按次表单输入，只存当次任务内）
- 不引入 Redis/Celery/消息队列
- 不做规则在线编辑器（rules_40.json 由开发期维护）
- 不做报告 PDF 排版导出（仅 JSON/Markdown）
- 不做多图纸集批量并行审图（单任务单图纸集）

## 10. 端到端验证步骤（交付验收时执行）

1. `uvicorn app.main:app --port 8000` + `npm run dev` 启动双端。
2. 前端新建任务：选「总装配」三件套 + 商标图 PDF，填客户输入 3 项 → start。
3. 断言：中栏 40 项在 10 分钟内全部离开 pending；JSON 类项 verdict 有 evidence 原文与跳转锚点；商标类项 engine=vlm 且 vlm_raw 可展开。
4. 点击一条证据 → PDF 跳转对应页并高亮矩形。
5. 错误流：删除一个 spatial 文件再建任务 → 任务应为 incomplete（4002），而非崩溃。
