# CIMC 装配体解析迁移字段审计

日期为 2026-12-11。Milestone 0 已完成，迁移暂停在确认点。实测发现 v1.1.2 丢失同源旧基线中可读取的尺寸数据，配合记录也少于旧基线。当前无法确认算子零缺口。业务代码、规则、报告、旧提取器与统一解析服务源码均未因本轮审计而改动。

## 实测依据

- `GET /api/v1/health` 确认 `127.0.0.1:8765` 返回 `parserVersion=1.1.2`，SolidWorks 修订版 `33.5.0`。按要求启用图纸、PDF、模型元数据、装配树与配合、SheetMetal/Weldment 和 STEP，关闭可见边、面特征映射和网格，开启轻量件解析。任务 `a19cccccd23c4db1940a4a8884cb80cd` 返回 `completed`，缓存未命中。
- 从 `汉德测试.zip` 按旧 `dependencies` 表选取前端装配工程图及 24 个依赖，保留目录，修正 ZIP 中文文件名标记后通过 API 提交。样包和下载物分别保存在 `output/cimc-front-v112-audit.zip` 与 `output/cimc-front-v112-bundle.zip`。对照 `api_json/000A22G1F_前端装配_21A-00_*`。新旧工程图 `sourceSha256` 一致。下载 ZIP CRC 与 PDF SHA-256 校验通过。
- 服务报告总耗时 53,125 ms，开图 10,960 ms，图纸 2D 7,137 ms，PDF 2,719 ms，模型元数据 4,147 ms，装配树 2,372 ms，几何导出 18,945 ms。时间仅覆盖统一服务提取，OCP 和新旧端到端性能留待后续验证。
- 本机已有的两个 v1.1.2 缓存包 `6d466012…` 和 `d712e542…` 均为 DRW+PRT。装配字段的实测以新提交的前端包为依据。读了 CIMC Python、TS、规则、旧 C# 与 PowerShell，以及统一服务的 bundle 生成、提取和标定源码。未对总装、门端、底架、顶板和侧板新跑统一服务。

| 验证项 | 旧基线 | v1.1.2 |
| --- | ---: | ---: |
| 图纸属性 / 图纸页 / 视图 | 64 / 1 / 6 | 64 / 1 / 6，属性名称和解析值逐项相同 |
| 注记 / 焊接符号 / BOM 表 | 51 / 17 / 1 | 51 / 17 / 1，注记和焊接符号的附件组件名及持久引用状态逐项相同，BOM 15 行单元格相同 |
| 尺寸记录 | 67 | 60，少 7 条；同名匹配的其余显示值仅有浮点尾差 |
| 所选根装配实例 / 有材质实例 / 有板厚实例 | 35 / 29 / 17 | 35 / 29 / 17，实例名、父子关系、35 个转换后矩阵均相同 |
| 所选根装配配合 | 33 | 15，另有 6 个独立子根，各自带配合 |
| STEP / PDF | 旧基线未包含 STEP / 1 | 17 个零件 STEP，所选根未抑制叶件均能找到其 STEP / 1 |

旧工程图 JSON 有 175 条 `referencedComponents`，旧 C# 从各引用装配视图枚举组件。统一 bundle 的 35 条是所选根的物理实例。保留该旧数组的粒度要按视图展开，不能用 35 条直接替换 175 条。当前三处属性消费者按组件名称和属性取值，是否依赖重复、顺序或视图配置仍需影子验证。

## `_api.json` 下游读取契约

字段以实际读取路径为准。`indexer.py` 索引属性和校验文件身份，`doc_parser.py::extract_drawing_facts` 生成画面证据，`handlers/drawing.py` 辅助查询组件属性（门封、前端拉筋、顶板一次压型）。`rules_40.json` 的 selector 和 evidence_path 同时包含说明性路径，视实际 handler 而定。TS 使用文件类别、文件名及后端证据 PDF 页码和矩形，PDF 批注也消费这些证据坐标。

| CIMC 实际读取路径 | 语义及单位 | v1.1.2 来源和状态 |
| --- | --- | --- |
| `title`、`sourceSha256`、`pdfExport.sha256` | 标题编入索引。两份 JSON 用工程图源文件 SHA-256 交叉锚定，PDF 校验实际下载字节 | 同名字段直接复制并核对，`pdfExport.relativePath` 指向 `visuals/{id}.pdf`。成功包内字节原样落盘即可 |
| `customProperties[].{name,rawValue,resolvedValue}` | 字符串。索引全部属性。`MAN-01` 实读 `图号`、`图面版本` | 图纸属性同名直接映射，样本 64 条解析值匹配 |
| `sheets[].{name,widthMeters,heightMeters,views}`、`views[].name` | 按 sheet 数组顺序生成从 1 开始的 PDF 页号。宽高为 m | `widthMm/heightMm` ÷1000。保持页序且要求 PDF `pageAlignment=sheet-order` |
| `views[].notes[].{annotationName,text,propertyLinkedText,position,attachments,leaders}` | 文本优先 `text`，为空取关联文本。气泡按 note 数字文本和零件绑定参与 BOM 索引 | 除坐标字段名外可无损改形。气泡在 `notes[].isBomBalloon/bomBalloonUpperText/bomBalloonLowerText` 中，旧规则继续读 note 文本。新样本报告 14 个 BOM 气泡 |
| `views[].weldSymbols[].{annotationName,texts,attached,position,attachments,leaders}` | 文本数组合并。`attached` 取原生 `IWeldSymbol.IsAttached`，悬空附件会使有效绑定为假 | 同名字段直接映射，位置与引线换算。样本 17 条及附件匹配 |
| `views[].dimensions[].{annotationName,textAll,prefix,suffix,calloutAbove,calloutBelow,lowerText,value,position,attachments,leaders}` | `value` 为 `IDimension.GetValue3` 的文档显示单位数组，常见长度 mm，按显示设置可为其他单位，角度也不可默认成 mm。文本为空时数值和绑定仍有意义 | `displayUnitValues → value`，源 API 相同。`systemValueMmOrDeg` 来自另一原生读数，可能为空，避免混用。用已有 `leadersSheetMm` 逐条生成 `leaders[].points`。完整尺寸记录存在实测缺口 |
| 三类标注 `attachments[].{componentName,drawingComponentName,geometryType,dangling,persistentReferenceStatus}`、`leaders[].points` | 保留层级实例名及原始状态。`persistentReferenceStatus=exact` 是部分打胶证据条件。引线条数及每条数组长度参与规则，6 个数表示两组三维坐标 | 附件字段同名直接映射，保留 `exact`、`unavailable`、`dangling-or-null`。`pointsSheetMm` 为扁平 XYZ 数组，逐元素 ÷1000，保留数组长度。缺尺寸记录时不能用 STEP 回填其绑定 |
| `views[].tables[].{typeName,position,cells[][]}`，单元格 `{column,displayedText,rawText}` | 只读 `swTableAnnotation_BillOfMaterials`；可显示文本优先，列 0–5 分别为序号、名称、图号、材质、规格、数量，序号必须为数字；保留 BOM 位置 | 表格路径同名，位置改形。实际样本 15 行逐格吻合。上游截断为最多 2,000 行的边界需要保留诊断，未验证超限 BOM |
| `referencedComponents[].{name,customProperties[].{name,resolvedValue}}` | 匹配 `E100007` 的备注/查重/识别特征信息，`F060002_` 的规格/材质/表面处理，`R010501` 的备注 | 从视图根 `assembly.json` 展开实例，按精确 `modelKey` 连接 `models.json`。旧读取配置级属性；`customProperties[].scope` 区分 `configuration/document`，源文件多配置时保留匹配配置及查找顺序，核对有争议的属性值 |

旧三类标注及 BOM 的 `position` 与旧引线是以 m 表示的图纸坐标，图纸左下为原点，X 向右、Y 向上。`doc_parser._position_rect` 用 `72/0.0254` 转 pt，以定位点为中心取 28×16 pt 并限于纸面。前端 PDF.js 按左下原点的 PDF 用户坐标接收，后端 PyMuPDF 批注再翻转 Y。新 `positionSheetMm` 需 ÷1000。保留 `pdfCalibration.sheetMmToPdfPt=[sx,sy,tx,ty]` 供对照，其中 `x'=sx*x+tx`、`y'=sy*y+ty`，目标坐标为左上原点/Y 向下；样本 `sy≈−2.83464577`。现有规则定位不读取该标定。对有偏移的图框需影子验证直接保留 PDF 后的高亮位置，且避免重复翻转。

此外，用户要求兼容载荷保留视图类型、比例、剖视/局部属性、轮廓、矩阵、标注库存、气泡元数据、BOM 行关联、组件材料/板厚/质量、装配/配合及诊断。前端样本证实有 `type/typeName`、`scaleDecimal/useSheetScale`、`sectionName/sectionLabel/sectionDepthMm/sectionLineInfo`、`outlineSheetMm`、`modelToViewTransform`、`annotations`、note 气泡、`bomRows`、配置级 `customProperties`、`material`、`massProperties`、`parametricFeatures.sheetMetal/weldmentCutList` 和 `readStatus`。这些不是当前规则的直接取数字段。旧 `outline/position` 按 m，`sectionDepthMm` 已为 mm。`assemblyOccurrences` 不是本次前端旧文件的顶层字段。旧视图明细、配合身份和模型拓扑持久 ID 的等价性见后文。

## `_spatial.json` 下游读取契约

| CIMC 实际读取路径 | 语义及单位 | v1.1.2 来源和状态 |
| --- | --- | --- |
| `sourceSha256` | 与结构 JSON 一致的工程图哈希 | `drawings/{id}.json.sourceSha256`，同源实测一致 |
| `components[].{componentId,id,name,parentId,path,depth,leaf}` | 索引优先 `componentId`、后退 `id`。规则按原始含 `/` 的层级名称筛选零件，按 `parentId` 聚合螺钉；`path` 与 `depth` 写入数据库，构建规则上下文时未透传 | `occurrenceId/parentOccurrenceId/name/depth/leaf`，路径联查 `models[modelKey].relativePath`。实例和父子关系已验证。旧 ID 使用大写 `path|configuration|name` 哈希，统一 ID 由根与实例名生成，影子对比用根配置、名称和父链归一 |
| `components[].materialName`、`sheetMetalThicknesses[]` 或 `sheetMetalThicknesses[].thicknessMm` | 材质为名称字符串，板厚为 mm；规则接受数值或包含 `thicknessMm` 的对象，参与板厚集合和规格对比 | `models[modelKey].material.name` 与 `parametricFeatures.sheetMetal[].thicknessMm`。样本非空数匹配。多实体、抑制特征及旧 `IsSheetMetal` 判定仍须联测 |
| `components[].transformToRoot` | 索引及上下文保留。主规则目前用包围盒中心定位，`handlers/common.py::_translation` 未找到调用点，且该函数对列表取前 3 项不能用来解释旧原生矩阵 | 新 `occurrence.transformToRoot` 是扁平行主序 4×4，mm 列向量运算；旧字段是 SolidWorks 16 元素数组，按下文转换 |
| `components[].assemblyBoundsMm.{center,minX,minY,minZ,maxX,maxY,maxZ}` | 根装配坐标 mm。中心供位置及间距规则；极值供 `CHAS-04` 最近螺钉与支撑 AABB 间隙，明确要求距离 `>0 mm` | `approxAssemblyBoundsMm.{min,max,center,size}` 可改形生成六极值，旧聚合盒和候选对精确盒需按旧覆盖顺序重建，见下节。`size` 为兼容载荷字段 |
| `pairRelations[].{requiredProcesses,adjacent,nameA,nameB}` | `GEN-03` 仅用这些字段。`requiredProcesses` 包含 `WELD` 且 `adjacent` 真，按两端零件号排序并去除同号、机械连接；焊接符号绑定任一端即覆盖 | 流程标签来自候选规则。两端实例名来自装配树。相邻需离线几何计算。保留三态，几何未知不得填假或零距离 |

`mates[]`、`touching/interfering`、精确距离、接触面、焊缝端点及投影未被现有 Python/TS 判定直接读取，但属于用户要求兼容的空间契约和影子验收。现有业务阈值独立于宽相参数。例如 `TOT-01` 尺寸默认 ±6 mm、容积 ±0.2 m³，`TOT-02` 默认相对 2%，前端拉筋与部分侧板锚点 ±0.1 mm，`CHAS-01` 地板钉下沉 ±0.5 mm，`GEN-01` 板厚匹配默认 ±0.01 mm，部分打胶标注位置关联用 0.03 m 半径。具体参数仍以 `backend/app/data/rules_40.json` 与 handlers 为准。

### 矩阵和投影

旧 `IMathTransform.ArrayData=a` 中 `[0:9]` 为行向量旋转排布，`[9:12]` 是 m 平移，`[12]` 是比例，末三项为保留位。统一解析器 `MathUtil.MatrixMm` 输出 `[s*a0,s*a3,s*a6,1000*a9, s*a1,s*a4,s*a7,1000*a10, s*a2,s*a5,s*a8,1000*a11, 0,0,0,1]`。使用 `M @ [x_mm,y_mm,z_mm,1]`。模型实例变换与图纸视图变换共用表示，视图比例已经乘入旋转块。样本全部 35 个组件从旧格式转换后与统一矩阵数值相等。旧取 `GetTotalTransform(false)`，新取 `Transform2`，其他配置、镜像、替代位置和多根装配仍需验收。旧数组回填时需还原比例和转置，不能直接把新 16 数组写入同名旧字段。

旧 `drawingViews[]` 选取对应参考装配的有效视图，保留 `name/uniqueName`、引用/活动配置及匹配状态、轻量/过期标志、比例、`positionSheetMm/outlineSheetMm/modelToViewTransform`。按 `referencedModelKey` 和精确配置连接正确的根，避免把一个装配坐标系的点投到另一个根。`seamCandidates[].viewProjections[]` 含 `viewName/viewUniqueName/startSheetMm/endSheetMm/projectedLengthMm/startWithinOutline/endWithinOutline`。端点为 XYZ mm，长度用投影后的三维欧氏距离，入框按 XY 对 `[xmin,ymin,xmax,ymax]` 含边界判断。旧参考视图的 `viewBoundsMm` 用已变换几何求极值，投影 AABB 八角只可作近似证据。

## 离线算法的兼容基线

以下口径来自 `SolidWorksSpatialAnalyzer.cs` 的候选、精确几何及投影实现，参数默认由 `Run-SolidWorksExtraction.ps1` 提供。

| 环节 | 旧链路口径和离线实现边界 |
| --- | --- |
| 候选 | 有根装配包围盒的未抑制叶件，按旧 ID 忽略大小写排序；隐藏状态有记录，旧候选没有按隐藏过滤。`processAnalysis.candidateGroups` 用 `id\|name\|path` 的大小写无关子串，左右分别任意命中；`mechanicalFastenerExclusionPathContains` 先排除，排除自身，按无序实例对去重并累计 `candidateRuleIds/requiredProcesses`。每规则 `maxPairs` 计算关联对数，全局 `maxCandidatePairs` 限制唯一对数；非正值取约定回退（全局 500，每规则取全局）。无配置时走全叶件对；空候选组只导清单。`requiresMetalPair` 虽已声明，当前候选实现没有使用；直接增加该过滤会改变旧结果。顶板/侧板/前端存档用了 inventory-only，当前按图号选择各自 rule 文件，影子对照要固定同一规则文件和参数 |
| 宽相 | 两 AABB 各轴正间隙的欧氏距离，`<= detailedDistanceLimitMm` 才进入精确计算，默认 25 mm。盒间轴向分类用 `contactToleranceMm` 默认 0.05 mm；保留真实间隙/重叠与 `BROAD_PHASE_ONLY`，不得把下界作精确距离。旧先求子件聚合盒，近对加载变换后的 B-Rep 后会用精确极值替换候选组件的盒，影响后续候选对和输出 |
| 最短距离与相邻 | 旧优先 `ClosestDistance`，再 `IMeasure`；将 m 转为 mm。相邻为精确距离 `<=1.0 + contactToleranceMm`（默认 1.05 mm），或确认实体干涉/测量判交或接触。OCP 用毫米 STEP、组件矩阵、`BRepExtrema_DistShapeShape` 与最近点。保留 `boundingBoxLowerBoundDistanceMm/exactMinimumDistanceMm/closestPoint{A,B}AssemblyMm`、轴向关系和方法/状态 |
| 接触与干涉 | `touching` 为未检测穿透且有测量接触/共面结果或距离 `<=0.05 mm`。旧 `CheckInterferenceBetweenTwoBodies` 分别启用/禁用 coincidence，禁用后存在返回干涉面或干涉实体即 `interfering=true`。旧实现没有体积阈值或体积字段。OCP `Common` + 实体体积可计算 mm³，体积 epsilon 和接近零的触发阈值必须用影子样本校准，不能从旧代码推断。分开保留无干涉、未知和部分失败 |
| 共面接触 | 比较平面法向 `abs(dot)>=0.9999`，面盒距离不超过接触容差；小面至少 3 个不同顶点都距对面 `<= tolerance`，顶点按 m 的小数点后 9 位去重。重叠面积估为两面面积较小值（mm²），记录方向、法向、覆盖比与方法。可用 STEP 做几何等价验证，真实交叠面积与旧估算方法语义不同 |
| 焊缝候选 | 旧先从穿透或共面 body 对拿 `GetIntersectionEdges2` 的曲线参数、端点和长度（可包含曲线）；相邻对另查双向直边贴面，端点距对面 `<=0.05 mm`，过滤 `<0.1 mm` 的直边段，端点无向按 `0.01 mm` 量化去重。旧实现只有去重与求和，没有共线/相邻段归并。OCP `Section`、边面距离与端点去重可重算，合并口径若启用会改 `seamSegmentCount/totalSeamLengthMm`，需并列影子度量。保留 `bodyA/bodyB/edgeIndex/curveType/lengthMm/startAssemblyMm/endAssemblyMm/viewProjections` 及 `contactFaces`、`seamStatus/seamReasonCode/diagnostics` |

精确几何从 `models[modelKey].geometryExports.brepPath` 取 STEP，实际文件声明 `.MILLI.,.METRE.`，读取后应校验几何尺寸与模型盒一致。多核阶段按块向 worker 传 modelKey、文件路径、实例和矩阵；每进程缓存本地原型，变换后避免修改共享原型。拓扑异常、未知绑定或 STEP 缺失应形成逐对诊断。OCP 可以重建几何位置和关系，STEP 不提供原生图纸标注或 SolidWorks 对象身份。

## 需确认的缺口

1. **已证实缺失 7 条完整尺寸，阻断当前切换。** `工程图视图3` 旧有 11 条完整记录，新只有 4 条。缺 `D2`–`D8`。旧显示值分别约 `20.93516、109.45810、97.27596、572.24004、501.61548、87.35783、459.16978 mm`，四条旧尺寸还含绑到 `F200201` 实例的 `exact` 附件。新版的 `annotations` 库存仍有这七个名称，但缺其 `displayUnitValues` 与完整 `dimensions[]` 记录，单靠 PDF 文本、STEP 或附着点无法可靠恢复 SolidWorks 显示值、文本覆盖和绑定语义。服务记录 `DRAWING_OBJECT_COUNT_MISMATCH`，该视图的 `readStatus.dimensions` 仍是 `ok`，包也是 `COMPLETE`。适配时必须结合计数诊断验证覆盖。
2. **原生 mates 覆盖有差异。** 同源前端根旧 33 项，新根仅 15 项，另输出 6 个子根的 mate 列表。旧 `ReadMates` 遍历实例 `GetMates()` 并按旧端点语义去重，新从每个根的配合 feature 读取。子根的配合若要展开到根坐标，需验证实例映射、端点身份、配置、抑制和去重，对照旧 `entities[].componentId/componentName/componentPath/referenceType/entityParametersAssembly`。仅有 STEP 无法恢复配合历史。当前规则不直接读 mates，差异仍使兼容契约未经证明。
3. **工程包有一条未解析的外部引用。** `dependencyGraph.missingReferences` 记录左侧地板支撑 `F240102` 对 `F240002.SLDASM` 的外部引用，旧 DRW 依赖闭包所列 25 个文件均已打入样包。实际前端根未抑制叶件均有 STEP，引用缺失对拓扑和属性的影响未知。应按 bundle 诊断透传，不能用 `manifest.status=COMPLETE` 推断引用齐全。
4. **SolidWorks 特有身份和非几何属性只能透传已知原生数据。** 已观察到标注附件的持久引用及状态可以传递。STEP 无法生成 SolidWorks 的原生组件持久引用、原生面/边索引、配合定义或关联 BOM、图纸剖视/局部的原生界定。当前前端样本已验证常用视图、注记、焊接和 BOM；其他五张、特殊视图、跨配置/切割清单、焊缝候选和 PDF 高亮偏差尚未验证。不可用或未验证的值应明确记录。

Milestone 0 的审批重点是尺寸数据缺口与配合覆盖差异。统一服务代码保持只读。后续全量规则无回归、OCP 数值和性能对照、旧组件清理各自仍需完成指定里程碑和审核。
