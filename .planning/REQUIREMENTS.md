# Requirements: 中集 PDF 智能审图后端规则引擎重构

**Defined:** 2026-08-18
**Core Value:** 每一条自动审查结论都必须来自可追溯的事实和确定性规则，证据不足时绝不判定为通过。

## v1 Requirements

### 分层与事实契约

- [ ] **ARCH-01**: 维护者可以在 `backend/review_engine/` 下按 schemas、extractors、normalizers、rules、project_rules、checks 和 engine 边界定位代码
- [ ] **FACT-01**: 说明书和各类图纸事实分别通过明确的 Schema 校验
- [ ] **FACT-02**: 每条可判定事实保留角色、页码、原文、bbox、置信度、值和单位
- [ ] **FACT-03**: 无效、缺失或低置信度事实不能进入 PASS 判定

### 检查矩阵

- [ ] **MATR-01**: 40 项检查全部由版本化 `check_matrix.yaml` 定义
- [ ] **MATR-02**: 每项明确 expected/actual 来源、规则、Normalizer、适用条件、缺失状态和严重度
- [ ] **MATR-03**: 启动或测试时拒绝重复 ID、未知规则、未知 Normalizer 和无效字段引用
- [ ] **MATR-04**: 结果继续携带清单及规则版本，支持追溯产生结论的配置版本

### 标准化与通用规则

- [ ] **NORM-01**: 单位、数字和工程公差表达可转换为统一值或范围
- [ ] **NORM-02**: 材料、颜色、位置、构件名称和版本表达采用保守标准化，未知等价关系不自动合并
- [ ] **RULE-01**: Equality、Range、SetMembership、Presence、SpatialRelation、DerivedFormula 六类规则分别独立实现
- [ ] **RULE-02**: 所有通用规则遵守统一结果契约，并区分缺少依据、提取失败、待复核、不适用和不符合

### 20GP 项目规则

- [ ] **PROJ-01**: 中集通用工程逻辑集中在 `cimc_common` 项目规则中
- [ ] **PROJ-02**: 当前 20GP 专属工程逻辑集中在 `20gp` 项目规则中
- [ ] **PROJ-03**: C30 保持“排布已核实但无同页避让证据时仍待人工复核”的保守行为
- [ ] **PROJ-04**: C37 保持堆码公式、kN/N 与 kg/lb 语义换算及同铭牌证据要求
- [ ] **PROJ-05**: C10、C11、C15、C19、C28、C29、C38/C39 等组合工程逻辑不被强行简化为错误的通用比较

### 统一执行与兼容性

- [ ] **ENGN-01**: 统一 Engine 根据矩阵选择通用规则或项目特定规则，并组装状态、原因和证据
- [ ] **ENGN-02**: 单项规则或单页提取失败不阻断其他可独立执行的检查项
- [ ] **COMP-01**: 重构前后保持现有 API、40 个检查 ID、结果 JSON 和人工处置接口兼容
- [ ] **COMP-02**: 前端无需因内部重构修改数据消费逻辑
- [ ] **COMP-03**: VLM Prompt 仍只负责事实提取，不写入审核判断或项目规则

### 回归验证

- [ ] **TEST-01**: 现有 31 个后端测试全部通过
- [ ] **TEST-02**: 为矩阵校验、Normalizer、六类规则和项目规则留下直接测试
- [ ] **TEST-03**: 相同事实输入在重构前后的 40 项状态、原因和证据保持等价
- [ ] **TEST-04**: 两份现有真实 PDF 的关键检查结果与对象级证据没有非预期漂移

## v2 Requirements

Deferred to future release. Tracked but not in the current roadmap.

### 箱型与客户扩展

- **BOX-01**: 系统可通过独立项目配置加载已验证的 40HC 工程规则
- **CUST-01**: 系统可基于权威客户基准加载客户特定规则
- **MGMT-01**: 维护者可通过受控工具校验、预览和发布规则配置

## Out of Scope

| Feature | Reason |
|---------|--------|
| 40HC 真实规则 | 本期只迁移已验证的 20GP 逻辑 |
| 具体客户规则 | 缺少权威客户基准，不创建空配置 |
| 数据库、任务队列与多用户鉴权 | 不属于审核引擎等价重构 |
| 规则管理 UI 和运行时在线编辑 | v1 保持代码审查和版本发布 |
| 新增或改写工程结论 | 本项目要求重构前后行为等价 |

## Traceability

Which phases cover which requirements. Updated during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| ARCH-01 | Phase 1 | Pending |
| FACT-01 | Phase 1 | Pending |
| FACT-02 | Phase 1 | Pending |
| FACT-03 | Phase 1 | Pending |
| NORM-01 | Phase 2 | Pending |
| NORM-02 | Phase 2 | Pending |
| RULE-01 | Phase 2 | Pending |
| RULE-02 | Phase 2 | Pending |
| MATR-01 | Phase 3 | Pending |
| MATR-02 | Phase 3 | Pending |
| MATR-03 | Phase 3 | Pending |
| MATR-04 | Phase 3 | Pending |
| PROJ-01 | Phase 4 | Pending |
| PROJ-02 | Phase 4 | Pending |
| PROJ-03 | Phase 4 | Pending |
| PROJ-04 | Phase 4 | Pending |
| PROJ-05 | Phase 4 | Pending |
| ENGN-01 | Phase 5 | Pending |
| ENGN-02 | Phase 5 | Pending |
| COMP-01 | Phase 5 | Pending |
| COMP-02 | Phase 5 | Pending |
| COMP-03 | Phase 5 | Pending |
| TEST-01 | Phase 6 | Pending |
| TEST-02 | Phase 6 | Pending |
| TEST-03 | Phase 6 | Pending |
| TEST-04 | Phase 6 | Pending |

**Coverage:**
- v1 requirements: 26 total
- Mapped to phases: 26
- Unmapped: 0 ✓

---
*Requirements defined: 2026-08-18*
*Last updated: 2026-08-18 after roadmap creation*
