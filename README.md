# 中集集装箱智能审图系统

面向集装箱工程图纸的本地智能审核应用。系统把说明书、总图、部件图、CAD 导出的结构化 JSON 和商标图放入同一任务，通过确定性规则与视觉大模型（VLM）完成 40 项审核，并提供图面证据定位、单项重跑、任务管理和完整 PDF 批注导出。

当前版本为本地单人使用的 MVP。前端运行在 `http://127.0.0.1:3000`，后端 API 运行在 `http://127.0.0.1:8000`。

## 核心原则

- 结构化事实优先：能从 `api.json`、`spatial.json`、说明书或客户输入确定的数据，使用规则判断。
- VLM 只承担必须看图或文本结构复杂的提取任务，商标图 6 项使用 VLM。
- 模型负责提取和描述，关键数值比较、证据闭合和最终降级由本地代码控制。
- JSON 中没有的信息不补写，无法唯一确认的信息不猜测。
- 缺少基准、文件、位置或唯一绑定时输出 `warning`/`skipped`，不能伪造 `pass`。
- PDF 是展示和批注载体；CAD JSON 是可审计的结构、材料、数量和空间关系事实来源。

## 功能概览

- 创建、查看和删除审图任务。
- 校验本地源文件是否存在，并通过 SHA-256 检查同一图纸的 PDF、结构 JSON、空间 JSON 是否配套。
- 流式索引大型 `api.json`，避免一次性加载全部装配数据。
- 执行 40 项审核，按 9 个图纸域展示结果。
- 使用 SSE 实时更新任务状态和单项审核结果。
- 在 PDF 中跳转到对应页并高亮证据区域。
- 对 `fail`、`warning`、`error` 项进行单项重跑，最多 2 次。
- 删除非运行中的任务；只删除数据库记录，不删除原始文件。
- 导出一个包含全部原始页面的批注 PDF。

## 系统架构

```mermaid
flowchart LR
    U[浏览器] --> F[Next.js 14 前端]
    F -->|/api/v1 同源代理| A[FastAPI]
    A --> I[文件注册与流式索引]
    I --> D[(SQLite WAL)]
    A --> Q[后台任务队列]
    Q --> X[事实层]
    X --> R[34 项规则引擎审核]
    X --> V[OpenAI 兼容 VLM]
    V --> T[6 项商标图审核]
    R --> D
    T --> D
    D -->|SSE| F
    D --> P[完整 PDF 批注导出]
    P --> U
```

主要边界：

- 前端负责任务创建、状态展示、规则筛选、证据导航和报告下载。
- FastAPI 负责文件校验、索引、状态机、API 和后台任务装配。
- `FactLayer` 只生成事实，不直接给出审核结论。
- 规则引擎负责 34 项可确定性判断；商标图 6 项由 VLM 读图。
- SQLite 保存任务、文件、规则结果、事件和结构化索引。

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | Next.js 14、React 18、TypeScript、Tailwind CSS、PDF.js |
| 后端 | Python 3.12+、FastAPI、SQLAlchemy、Pydantic |
| 数据库 | SQLite，启用 WAL、外键和 5 秒 busy timeout |
| PDF | PyMuPDF |
| DOCX | python-docx；LibreOffice 负责无界面转 PDF |
| JSON 索引 | ijson 流式解析 |
| 模型接口 | OpenAI-compatible Chat Completions |
| 测试 | pytest、Ruff、TypeScript、ESLint |

## 目录结构

```text
zhongji_v4/
├── README.md
├── api_json/                      # 可复现的样例资料
├── tools/
│   └── SolidWorksExtraction-2023-x64-20260903/
│       ├── bin/                   # Windows x64 提取程序与 SolidWorks Interop
│       ├── rules/                 # 各装配域空间候选规则
│       ├── src/                   # C# 提取器源码
│       └── Run-SolidWorksExtraction.ps1
├── samples/solidworks/
│   └── 汉德测试.zip               # 原始 SolidWorks Pack and Go 工程包
├── backend/
│   ├── app/
│   │   ├── api/v1/                # REST API
│   │   ├── core/                  # 配置、数据库、日志
│   │   ├── data/rules_40.json     # 40 项审核目录和数据源声明
│   │   ├── models/                # SQLAlchemy 模型
│   │   ├── services/              # 索引、事实层、规则、VLM、PDF 导出
│   │   └── workers/worker.py      # 后台任务执行器
│   ├── tests/
│   ├── .env                       # 本地配置，不提交 Git
│   ├── app.db                     # 本地运行数据库，不提交 Git
│   └── pyproject.toml
├── frontend/
│   ├── app/                       # Next.js App Router 页面
│   ├── components/                # 任务创建、仪表盘、审图三栏界面
│   ├── lib/api.ts                 # API client 与数据归一化
│   ├── types/api.d.ts             # 从 OpenAPI 生成的类型
│   └── package.json
├── docs/decisions/openapi.yaml    # 前后端 API 契约
├── deliverables/                  # 启动、QA、回滚等交付资料
├── output/pdf/                    # 本地导出的 PDF 样例
└── tmp/                           # 本地渲染和调试产物
```

## 环境要求

| 依赖 | 要求 | 用途 |
|---|---|---|
| macOS / Linux | 本地可读写文件系统 | 应用运行环境 |
| Python | 3.12+ | 后端 |
| Node.js | 20+ | 前端 |
| npm | 与 Node.js 配套 | 前端依赖管理 |
| LibreOffice | 建议安装 | DOCX 在线预览、证据定位和完整 PDF 导出 |
| VLM API Key | 真实审核必需 | 说明书事实提取和商标图审核 |

macOS 可使用以下命令安装 LibreOffice：

```bash
brew install --cask libreoffice
```

没有 LibreOffice 时，纯 PDF 审核仍可运行，但说明书转 PDF、说明书证据定位和包含说明书的完整导出会失败。

## 快速启动

### 1. 安装并启动后端

以下命令默认从仓库根目录开始执行：

```bash
cd backend

python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

后端启动时会：

1. 创建或打开 SQLite 数据库。
2. 自动创建缺失的数据表。
3. 把上次异常中断的 `running`/`aggregating` 任务改为 `interrupted`。
4. 同步已有结果中的规则元数据。
5. 启动进程内异步任务队列。

验证后端：

```bash
curl -s http://127.0.0.1:8000/api/v1/health
```

正常响应示例：

```json
{
  "code": 0,
  "data": {
    "status": "ok",
    "db_writable": true,
    "vlm_configured": true,
    "vlm_dry_run": false,
    "version": "1.0.0"
  },
  "message": ""
}
```

### 2. 安装并启动前端

另开一个终端：

```bash
cd frontend

npm ci
npm run dev -- --hostname 127.0.0.1 --port 3000
```

打开：<http://127.0.0.1:3000/>

开发环境中，Next.js 会把 `/api/v1/*` 代理到 `http://localhost:8000/api/v1/*`，前端不需要单独配置 CORS 地址。

## 后端配置

后端启动时自动读取 `backend/.env`。系统环境变量优先级高于 `.env`，文件中的密钥不会被日志打印。

推荐配置：

```dotenv
# SQLite 和样例文件目录；不填时使用 backend/app.db 与项目 api_json/
DB_PATH=/absolute/path/to/zhongji_v4/backend/app.db
DATA_DIR=/absolute/path/to/zhongji_v4/api_json
PNG_CACHE_DIR=/absolute/path/to/zhongji_v4/backend/.png_cache

# 当前项目通过自有 OpenAI-compatible endpoint 和 key 调用模型
VLM_BASE_URL=https://your-openai-compatible-endpoint/v1
VLM_MODEL=your-vision-model
DASHSCOPE_API_KEY=your-api-key
VLM_DRY_RUN=0

# 商标图使用上述 VLM 配置，不走 Codex CLI
TRADEMARK_VLM_PROVIDER=vlm

# 可选：标准版本在线核验
STANDARDS_LIVE_LOOKUP=1
STANDARDS_TIMEOUT_S=6

# 可选：单次模型请求超时
VLM_TIMEOUT_S=330
```

配置项说明：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DATA_DIR` | `<项目>/api_json` | 相对文件名的查找目录 |
| `DB_PATH` | `backend/app.db` | SQLite 数据库路径 |
| `PNG_CACHE_DIR` | `backend/.png_cache` | PDF 页图与说明书 PDF 缓存 |
| `VLM_BASE_URL` | DashScope compatible-mode 地址 | OpenAI 兼容 API 根地址 |
| `VLM_MODEL` | `qwen-vl-max-latest` | 模型名称；必须支持图片输入和 JSON 输出 |
| `DASHSCOPE_API_KEY` | 空 | OpenAI 兼容接口密钥；变量名为历史兼容命名 |
| `VLM_DRY_RUN` | `0` | `1` 时不调用真实模型，仅返回可识别的模拟 `warning` |
| `TRADEMARK_VLM_PROVIDER` | 代码默认 `codex_cli` | 本项目应配置为 `vlm`，让商标图使用上述 URL、模型和 key |
| `STANDARDS_LIVE_LOOKUP` | `1` | 是否访问维护清单中的官方标准页面 |
| `STANDARDS_TIMEOUT_S` | `6` | 标准页面访问超时秒数 |
| `VLM_TIMEOUT_S` | `330` | 模型请求超时秒数 |

修改 `.env` 后必须重启后端。健康检查中的 `vlm_configured=true` 只表示 key 已加载；若要确认模型真正支持图片，需要实际运行一个商标图审核项。

## SolidWorks 原始工程与提取程序

项目已经包含生成审图三件套所需的 Windows 程序和一套原始 SolidWorks 工程：

- 提取程序：[`tools/SolidWorksExtraction-2023-x64-20260903/`](tools/SolidWorksExtraction-2023-x64-20260903/)
- 程序说明：[`tools/SolidWorksExtraction-2023-x64-20260903/README.md`](tools/SolidWorksExtraction-2023-x64-20260903/README.md)
- 原始工程包：`samples/solidworks/汉德测试.zip`
- 工程包说明：[`samples/solidworks/README.md`](samples/solidworks/README.md)

提取程序必须在 Windows x64、SolidWorks 2023 SP2.1 或兼容环境中运行。Mac 端只负责保存工程包、运行审图系统和消费生成结果，不能直接执行其中的 EXE 或打开原生 `.SLDDRW` 完成可靠导出。

推荐流程：

1. 把 `汉德测试.zip` 和提取程序目录复制到安装了 SolidWorks 的 Windows 工作站。
2. 完整解压工程包，保持 `.SLDDRW`、`.SLDASM` 和 `.SLDPRT` 的相对依赖可解析。
3. 在 PowerShell 中检查程序包：

   ```powershell
   cd .\SolidWorksExtraction-2023-x64-20260903
   powershell.exe -ExecutionPolicy Bypass -File .\Verify-Package.ps1
   ```

4. 对每张工程图执行提取：

   ```powershell
   powershell.exe -ExecutionPolicy Bypass -File .\Run-SolidWorksExtraction.ps1 `
     -DrawingPath 'D:\project\汉德测试\000A22G1G_总装配_21A-00.SLDDRW' `
     -OutputDirectory 'D:\project\extracted' `
     -RulesPath '.\rules\general_assembly_rules.json'
   ```

5. 每张 `.SLDDRW` 会生成：

   ```text
   *_api.json
   *_spatial.json
   *_api.pdf
   ```

6. 把生成结果复制到本项目 `api_json/`，或把后端 `DATA_DIR` 指向生成目录，然后按正常流程创建审核任务。

`api.json` 是 SolidWorks API 直接证据，`spatial.json` 是派生空间证据，PDF 是视觉和批注载体；三个文件都不是最终审核结论。

## 审核资料准备

### 完整审核所需文件

一套完整任务建议提供 20 个文件：

| 资料 | 数量 | 前端文件类型 | 说明 |
|---|---:|---|---|
| 技术说明书 | 1 | `docx` | 客户要求、材料、颜色、尺寸、试验和标准基准 |
| 六张工程图 PDF | 6 | `pdf` | 总图、门端、侧板、前端、底架、顶板 |
| 六张结构 JSON | 6 | `api_json` | 属性、注释、尺寸、BOM、焊接符号等 |
| 六张空间 JSON | 6 | `spatial` | 组件、材料、厚度、坐标、装配关系等 |
| 商标图 PDF | 1 | `trademark` | TM-01 至 TM-06 的视觉审核对象 |

六张工程图图号：

| 图号 | 图纸 |
|---|---|
| `000A22G1G` | 总装配图 |
| `000A22G1E` | 门端/后端装配图 |
| `000A22G1S` | 侧板装配图 |
| `000A22G1F` | 前端装配图 |
| `000A22G1B` | 底架装配图 |
| `000A22G1R` | 顶板装配图 |

每张工程图通常由以下三件套组成：

```text
000A22G1G_..._api.pdf
000A22G1G_..._api.json
000A22G1G_..._spatial.json
```

`pdf`、`api_json`、`spatial` 文件名必须以九位图号和下划线开头，例如 `000A22G1G_`，否则后端无法识别图纸角色并返回 `4002`。

### 文件不是上传，而是本地引用

当前 MVP 不把源文件复制到服务器。浏览器选择文件后只能获得文件名，后端按以下顺序解析：

1. 如果填写的是绝对路径，直接使用该路径。
2. 如果填写的是文件名或相对路径，到 `DATA_DIR` 中查找。

如果资料不在 `DATA_DIR`，需要在创建任务界面手动填写绝对路径。删除任务只删除数据库中的任务和审核结果，不删除这些源文件。

### 一致性锚定

创建任务时会执行：

- 文件存在性检查。
- SHA-256 计算。
- `api.json` 中 `pdfExport.sha256` 与对应 PDF 的哈希比对。
- `spatial.json` 与 `api.json` 中 `sourceSha256` 的交叉比对。
- 大型 `api.json` 使用 `ijson` 流式提取需要的字段。

缺失文件返回 `4001`；配套文件哈希不一致或图号无法识别返回 `4002`。创建失败的任务会保留为 `incomplete`，不能直接启动审核。

## 使用流程

1. 启动前后端，打开仪表盘。
2. 点击“新建审图任务”。
3. 选择或填写本地资料路径，并核对自动识别的文件类型。
4. 填写客户输入：
   - 技术要求：必填。
   - 新材料/新技术/工艺改进：选填。
   - 常规修改原因：必选 `部门要求`、`标准更新` 或 `其他`。
5. 填写任务名称，点击“创建并开始审核”。
6. 进入三栏审图页：
   - 左栏：PDF 原图与证据高亮。
   - 中栏：按图纸域分组的 40 项结果。
   - 右栏：结论、证据、模型原始返回和执行信息。
7. 点击证据卡上的定位操作，左栏跳转到对应文件、页码和矩形区域。
8. 对失败、错误或待复核项执行“重跑此项”。
9. 任务完成后点击“导出报告”。

快捷键：

| 快捷键 | 操作 |
|---|---|
| `j` | 选择下一条审核项 |
| `k` | 选择上一条审核项 |
| `[` | 展开/折叠中栏 |
| `]` | 展开/折叠右栏 |

## 审核规则

规则定义的数据源、优先级和目标文件以 [`backend/app/data/rules_40.json`](backend/app/data/rules_40.json) 为准，具体判定逻辑位于规则处理器中。前端可通过 `GET /api/v1/rulesets` 查看公开字段。

### 按图纸域

| 域 | 数量 | 规则编号 | 主要内容 |
|---|---:|---|---|
| 说明书 | 8 | `MAN-01`～`MAN-08` | 图号版本、Revision、客户变更、标准、联系人、油漆、商标材质、质保 |
| 总图 | 5 | `TOT-01`～`TOT-05` | 尺寸容积、重量与试验、锁杆/通风器/地板钉、客户变更、拉筋与绳环 |
| 门端图 | 6 | `DOOR-01`～`DOOR-06` | 铰链、门绳、门封、打胶、焊接符号、锁杆与拉筋 |
| 侧板图 | 3 | `SIDE-01`～`SIDE-03` | 通风器打胶、铆钉打胶、绳环和通风器排布 |
| 前端图 | 4 | `FRONT-01`～`FRONT-04` | 板厚、拉筋、焊缝朝向、塑料支撑注释 |
| 底架图 | 4 | `CHAS-01`～`CHAS-04` | 地板钉下沉、海绵条、横梁板厚、地板钉排布 |
| 顶板图 | 1 | `ROOF-01` | 一次成型顶板图 |
| 商标图 | 6 | `TM-01`～`TM-06` | 四视图、颜色、LOGO、重量标、客户铭牌、试验数值 |
| 全局通用 | 3 | `GEN-01`～`GEN-03` | 钣金厚度、打胶部位、焊接注释完整性 |

### 按数据源

| source | 数量 | 处理方式 |
|---|---:|---|
| `doc_compare` | 13 | 说明书、客户输入与工程图事实之间的比较 |
| `json_field` | 11 | `api.json` 字段、注释、BOM 等确定性检查 |
| `spatial` | 10 | 组件、厚度、数量、空间排布与关联检查 |
| `vlm` | 6 | 商标图视觉审核 |

34 项非商标图规则由规则引擎作最终判定。部分说明书和客户自然语言会先通过一次模型调用抽取为事实，再由本地逻辑完成对象映射、单位归一、数值比较和缺失降级；模型提取本身不直接等于审核结论。

## TM-01 四视图审核

TM-01 只使用 PDF，不使用 SVG。目标是按视图比较总图与商标图中的门板/箱板波形和通风器排布。

当前处理流程：

1. 从总图 PDF 第 1 页裁出门端、侧板、前端、顶板四个视图。
2. 从商标图 PDF 第 1 页裁出对应四个视图。
3. 每个视图形成一对输入：`总图切片 + 商标图切片`。
4. 每个切片都带有来源和视图描述，VLM 必须分别描述两张切片。
5. 按视图输出四组结果，不再按“波形”和“通风器”拆成两个重复大项。
6. 每组同时比较：
   - 波形方向、数量、连续性、分布和端部关系。
   - 通风器数量、所在区域和相对排布。
7. 如果同一视图的两张切片返回完全相同的描述，系统自动降级为 `warning`，提示人工复核。
8. TM-01 的证据矩形直接使用程序已知的切片边界，模型不再负责输出红框坐标。

四组切片按固定顺序送入模型：

| 图片序号 | 来源 | 视图 |
|---:|---|---|
| 1 / 2 | 总图 / 商标图 | 门端 `door_end` |
| 3 / 4 | 总图 / 商标图 | 侧板 `side` |
| 5 / 6 | 总图 / 商标图 | 前端 `front_end` |
| 7 / 8 | 总图 / 商标图 | 顶板 `roof` |
| 9 | 商标图 | 标题栏 |

当前裁切比例针对现有图框模板配置。如果总图或商标图更换版式、视图位置发生明显移动，应先校准 `backend/app/workers/worker.py` 中的 `_TM01_VIEW_CROPS` 和 `_TM01_TITLE_CROP`，否则结果应视为 `warning`，不能当作可靠通过。

## 判定与证据

### 判定值

| verdict | 含义 |
|---|---|
| `pass` | 证据充分且满足规则 |
| `fail` | 证据充分且确认不满足规则 |
| `warning` | 缺少基准、证据不完整、模型不确定或需要人工复核 |
| `skipped` | 依赖缺失，规则无法执行 |
| `error` | 执行异常 |
| `pending` | 尚未执行或正在等待执行 |

`completed` 只表示任务中的规则均已结束，不表示所有规则都通过。

### 证据结构

每条证据可以包含：

- `type`：`doc`、`json`、`pdf`、`input` 等。
- `file_id`：源文件 ID。
- `page`：从 1 开始的 PDF 页码。
- `rect`：PDF 坐标中的 `x`、`y`、`w`、`h`。
- `text`：原始事实或模型描述。
- `side`：说明书侧或图纸侧。
- `checkpoint`：同一规则中的子检查项。
- `checkpoint_verdict`：子检查项判定。

只有 `file_id + page + rect` 完整且有效的证据才能在界面和导出 PDF 中准确定位。没有可靠坐标的证据仍显示文字，但不会猜测位置。

## PDF 批注导出

审图页右上角“导出报告”会下载一个合并后的 PDF，而不是多个零散文件。

导出内容按以下顺序组织：

1. 审图问题汇总。
2. 说明书转成的完整 PDF。
3. 总图。
4. 门端图。
5. 侧板图。
6. 前端图。
7. 底架图。
8. 顶板图。
9. 商标图。

批注规则：

- `fail`/`error` 使用红色矩形和批注图标。
- `warning` 使用橙色矩形和批注图标。
- 批注内容包含规则编号、规则名称、结论和对应证据。
- 相同文件、页码和矩形位置的多条问题合并到一个批注中，避免图标重叠。
- 无可靠坐标的问题列在汇总页并标记“未定位”，不会在原图上随意画框。
- 原始 PDF 的全部页面都会保留，并为每个源文件建立书签。

建议任务到达 `completed` 后再导出。执行中导出只会包含数据库当时已有的结果。

API 也支持三种格式：

```bash
# 完整批注 PDF
curl -o report.pdf \
  'http://127.0.0.1:8000/api/v1/projects/<project_id>/report?format=pdf'

# Markdown 内容，返回统一 JSON envelope
curl 'http://127.0.0.1:8000/api/v1/projects/<project_id>/report?format=md'

# 结构化 JSON 报告，返回统一 JSON envelope
curl 'http://127.0.0.1:8000/api/v1/projects/<project_id>/report?format=json'
```

## 任务状态与重跑

任务状态：

```text
created -> running -> completed
             |
             +-> failed

创建或索引失败 -> incomplete
服务在执行中重启 -> interrupted
```

规则项状态为 `pending`、`running`、`done`；最终判定保存在 `verdict`。

- 全量重新启动会清空旧的单项判定并重新执行 40 项。
- 前端允许对 `fail`、`warning`、`error` 项单独重跑。
- 单项人工重跑最多 2 次。
- TM-01 重跑后会同步刷新依赖商标图标题栏事实的 MAN-01。
- `running` 或 `aggregating` 状态的任务不能删除。

## API

API 契约见 [`docs/decisions/openapi.yaml`](docs/decisions/openapi.yaml)。除 PDF/文件流外，JSON 接口统一返回：

```json
{
  "code": 0,
  "data": {},
  "message": ""
}
```

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/v1/health` | 健康与依赖状态 |
| `GET` | `/api/v1/rulesets` | 40 项规则目录 |
| `POST` | `/api/v1/projects` | 创建任务并索引文件 |
| `GET` | `/api/v1/projects` | 分页任务列表 |
| `GET` | `/api/v1/projects/{id}` | 任务详情和分域统计 |
| `DELETE` | `/api/v1/projects/{id}` | 删除非运行任务 |
| `POST` | `/api/v1/projects/{id}/start` | 启动或重新运行任务 |
| `GET` | `/api/v1/projects/{id}/rules` | 规则结果；支持 `domain`、`verdict` 过滤 |
| `GET` | `/api/v1/projects/{id}/rules/{rule_key}` | 单项详情 |
| `POST` | `/api/v1/projects/{id}/rules/{rule_key}/rerun` | 单项重跑 |
| `GET` | `/api/v1/projects/{id}/events` | SSE 实时事件 |
| `GET` | `/api/v1/files/{file_id}` | 原始文件/PDF 流，支持 Range |
| `GET` | `/api/v1/files/{file_id}/pages/{page}` | 渲染单页 PNG，DPI 为 96/150/200 |
| `GET` | `/api/v1/projects/{id}/report` | 导出 md/json/pdf 报告 |

FastAPI 自带的接口文档：

- Swagger UI：<http://127.0.0.1:8000/docs>
- ReDoc：<http://127.0.0.1:8000/redoc>

## 开发与测试

### 后端

```bash
cd backend

.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check app tests
```

单独运行相关测试：

```bash
.venv/bin/python -m pytest -q tests/test_rule_engine.py
.venv/bin/python -m pytest -q tests/test_vlm_client.py tests/test_vlm_multi_file.py
.venv/bin/python -m pytest -q tests/test_annotated_pdf.py tests/test_manual_pdf.py
.venv/bin/python -m pytest -q tests/test_api.py tests/test_sse.py
```

### 前端

```bash
cd frontend

npm run typecheck
npm run lint
npm run build
```

OpenAPI 契约修改后重新生成类型：

```bash
cd frontend
npm run gen:types
```

### Dry-run

无可用模型服务时，可在 `backend/.env` 中设置：

```dotenv
VLM_DRY_RUN=1
TRADEMARK_VLM_PROVIDER=vlm
```

Dry-run 只用于前后端流程和状态测试。商标图结果会明确标记为模拟 `warning`，不能作为真实审图结论。

## 数据与安全

- 当前系统没有登录、鉴权和多租户隔离，只适合可信本机或受控内网。
- 不要把 8000/3000 端口直接暴露到公网。
- `.env`、`*.db`、缓存、构建目录已加入 `.gitignore`。
- 不要提交 API key、客户图纸、客户说明书或包含敏感信息的导出报告。
- 源文件由任务按路径只读引用；删除任务不会删除源文件。
- VLM 审核会把选定 PDF 页或裁切后的 PNG，以及必要的说明书/客户输入文本发送到配置的模型 endpoint。使用前应确认数据合规要求。
- 标准版本实时核验会访问规则维护清单中的 ISO/JSA 官方页面；禁网环境可设置 `STANDARDS_LIVE_LOOKUP=0`。

## 常见问题

### 前端提示无法连接审图服务

检查两个端口：

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
lsof -nP -iTCP:3000 -sTCP:LISTEN
curl -s http://127.0.0.1:8000/api/v1/health
```

前端代理固定指向后端 8000；如果修改后端端口，也要修改 `frontend/next.config.mjs`。

### 修改 `.env` 后没有生效

配置只在后端进程启动时加载。停止旧的 Uvicorn 进程并重新启动，再检查 `/api/v1/health`。

### `vlm_configured=true`，但商标图仍失败

该字段只确认 key 非空。继续检查：

1. `TRADEMARK_VLM_PROVIDER=vlm`。
2. `VLM_BASE_URL` 是否为 OpenAI-compatible 根路径。
3. `VLM_MODEL` 是否支持真实图片输入。
4. endpoint 是否支持 `response_format={"type":"json_object"}`。
5. 后端日志中的 HTTP 状态、超时、限流和返回解析错误。

模型请求由项目控制重试，默认最多 3 次，普通失败退避 3 秒、9 秒；429 使用指数退避。SDK 自带重试已关闭，避免重复叠加。

### TM-01 两张切片得到相同描述

系统会自动把该视图降级为 `warning`。优先检查总图与商标图裁切边界是否仍对应同一视图，再检查模型是否真正区分了图片序号，不应直接把重复描述当作一致。

### TM-01 截错了视图

当前切片是针对固定图框布局的归一化坐标。确认 PDF 页面方向和视图位置后，调整 `backend/app/workers/worker.py` 中的 `_TM01_VIEW_CROPS`；不要让模型猜裁切位置。

### 证据能显示文字，但不能定位

只有证据同时包含有效的 `file_id`、`page`、`rect` 才能定位。说明书文本必须能在 LibreOffice 转换后的 PDF 中唯一匹配；模糊或多处重复文本会保留为未定位，避免高亮错误位置。

### 导出 PDF 没有在某条问题旁画框

该问题没有可靠坐标，会在汇总页显示“未定位”。这是有意的证据保护，不应通过猜测坐标补框。

### 说明书预览或导出失败

```bash
which soffice
/Applications/LibreOffice.app/Contents/MacOS/soffice --version
```

确认 LibreOffice 已安装。转换结果缓存在 `PNG_CACHE_DIR/manual-pdf/`；源 DOCX 内容变更后会因 SHA-256 变化生成新的缓存文件。

### 文件返回 `4002`

常见原因：

- 工程图文件名没有以 `000A22G1X_` 开头。
- `api.json` 不是由当前 PDF 对应的同一次 CAD 导出生成。
- `spatial.json` 与 `api.json` 的 `sourceSha256` 不一致。
- 文件类型在前端被误判，需要手动选择正确类型。

### 服务重启后任务显示 `interrupted`

这是启动恢复机制。服务不会假装中断的审核已经完成；进入任务后重新启动全量审核即可。

### 任务无法删除

`running` 和 `aggregating` 状态受保护，必须等待结束或重启后变为 `interrupted`。删除完成后原始文件仍保留在磁盘。

## 当前能力边界

- 当前是本地单进程、单人 MVP，不包含账号、权限、审计日志归档和远程对象存储。
- 文件选择是本地路径引用，不是浏览器上传。
- 结构化规则的可靠性依赖 CAD 导出 JSON 的完整性和正确绑定。
- VLM 结果受模型能力、接口稳定性、图片分辨率和图框版式影响。
- TM-01 使用固定的四视图裁切比例，新模板需要重新校准。
- 没有结构化依据或唯一图面位置时，系统只能给出待复核，不能自动确认通过。
- 完整 PDF 导出保留原页并叠加批注，不会修改原始源文件。

## 关键实现入口

| 目的 | 文件 |
|---|---|
| FastAPI 装配 | [`backend/app/main.py`](backend/app/main.py) |
| 环境配置 | [`backend/app/core/config.py`](backend/app/core/config.py) |
| 项目和报告 API | [`backend/app/api/v1/projects.py`](backend/app/api/v1/projects.py) |
| 文件流和页图渲染 | [`backend/app/api/v1/files.py`](backend/app/api/v1/files.py) |
| 文件索引与 SHA 锚定 | [`backend/app/services/indexer.py`](backend/app/services/indexer.py) |
| 事实层 | [`backend/app/services/fact_layer.py`](backend/app/services/fact_layer.py) |
| 规则引擎 | [`backend/app/services/rule_engine.py`](backend/app/services/rule_engine.py) |
| 规则目录 | [`backend/app/data/rules_40.json`](backend/app/data/rules_40.json) |
| 商标图提示词 | [`backend/app/services/prompts.py`](backend/app/services/prompts.py) |
| VLM 客户端 | [`backend/app/services/vlm_client.py`](backend/app/services/vlm_client.py) |
| 后台任务与 TM-01 切片 | [`backend/app/workers/worker.py`](backend/app/workers/worker.py) |
| DOCX 转 PDF 与定位 | [`backend/app/services/manual_pdf.py`](backend/app/services/manual_pdf.py) |
| 完整 PDF 批注导出 | [`backend/app/services/annotated_pdf.py`](backend/app/services/annotated_pdf.py) |
| 前端 API client | [`frontend/lib/api.ts`](frontend/lib/api.ts) |
| 审图主界面 | [`frontend/components/review/review-page.tsx`](frontend/components/review/review-page.tsx) |
| OpenAPI 契约 | [`docs/decisions/openapi.yaml`](docs/decisions/openapi.yaml) |
