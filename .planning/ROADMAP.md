# Roadmap: 中集 PDF 智能审图后端规则引擎重构

## Overview

本路线图按水平分层方式完成行为等价重构：先建立可验证的事实契约，再独立实现标准化与通用规则，将 40 项检查迁入 YAML 矩阵，收敛中集/20GP 工程特例，最后用统一引擎替换旧调度并通过自动化与真实 PDF 证明结果、状态和证据未漂移。

## Phases

- [ ] **Phase 1: 分层骨架与事实契约** - 建立 `review_engine` 包边界和可验证的结构化事实
- [ ] **Phase 2: Normalizer 与六类通用规则** - 将工程表达处理与比较语义彻底分离
- [ ] **Phase 3: 版本化检查矩阵** - 将 40 项检查迁入可校验、可追溯的 YAML 配置
- [ ] **Phase 4: 中集与 20GP 项目规则** - 收敛不能由通用规则直接覆盖的工程逻辑
- [ ] **Phase 5: 统一引擎与兼容迁移** - 让生产调用路径统一通过新引擎且不改变外部行为
- [ ] **Phase 6: 行为等价与真实 PDF 验收** - 用自动化、对比和真实图纸证明重构完成

## Phase Details

### Phase 1: 分层骨架与事实契约
**Goal**: 建立参考文档规定的分层包结构，并使所有审核事实经过明确契约校验
**Depends on**: Nothing (first phase)
**Requirements**: ARCH-01, FACT-01, FACT-02, FACT-03
**Success Criteria** (what must be TRUE):
  1. 维护者可以在 `backend/review_engine/` 中按文档规定的七个责任边界定位代码
  2. 说明书与 7 类图纸的有效事实都包含角色、页码、原文、bbox、置信度、值和单位
  3. 缺字段、无效 bbox 或低置信度事实在契约边界被拒绝或降级，不能导致 PASS
  4. 现有提取路径可通过兼容适配继续运行
**Plans**: TBD

### Phase 2: Normalizer 与六类通用规则
**Goal**: 以独立、可测试模块统一工程表达和通用比较语义
**Depends on**: Phase 1
**Requirements**: NORM-01, NORM-02, RULE-01, RULE-02
**Success Criteria** (what must be TRUE):
  1. 数值、单位和公差的等价表达产生同一规范值或范围
  2. 材料、颜色、位置、构件名和版本的未知等价关系保持未知，不被误合并
  3. 六类通用规则均可独立执行并返回统一状态契约
  4. 异常输入、缺失基准和模糊空间关系均不会被判为 PASS
**Plans**: TBD

### Phase 3: 版本化检查矩阵
**Goal**: 使全部 40 项检查的比较定义成为可校验、可审查的版本化 YAML 配置
**Depends on**: Phase 2
**Requirements**: MATR-01, MATR-02, MATR-03, MATR-04
**Success Criteria** (what must be TRUE):
  1. `check_matrix.yaml` 精确包含 C01–C40，没有重复或遗漏 ID
  2. 每项配置都明确来源、规则/项目处理器、Normalizer、适用性、缺失状态和严重度
  3. 无效矩阵在测试或启动时明确失败，不带着错误配置运行
  4. 每份审查结果可追溯到矩阵/规则版本
**Plans**: TBD

### Phase 4: 中集与 20GP 项目规则
**Goal**: 将组合性、条件性和工程语义规则从大分支评估器迁入明确的中集/20GP 项目边界
**Depends on**: Phase 3
**Requirements**: PROJ-01, PROJ-02, PROJ-03, PROJ-04, PROJ-05
**Success Criteria** (what must be TRUE):
  1. 中集通用与 20GP 专属逻辑在各自项目规则中有唯一实现，旧评估器不再复制它们
  2. C30 在缺少同页避让证据时仍输出待复核/提取不完整，而不是 PASS
  3. C37 按 `97,200 kg/post × 4 ÷ 1.8`、kN/N 与 kg/lb 语义进行比较，并要求同铭牌证据
  4. 其他组合工程项保留重构前的缺失、冲突、不适用和证据闭环行为
  5. 运行时不包含空的 40HC 或客户规则占位实现
**Plans**: TBD

### Phase 5: 统一引擎与兼容迁移
**Goal**: 将现有生产审查路径切换到统一引擎，并保持对 API 和前端透明
**Depends on**: Phase 4
**Requirements**: ENGN-01, ENGN-02, COMP-01, COMP-02, COMP-03
**Success Criteria** (what must be TRUE):
  1. 每项检查由统一引擎根据矩阵调度通用规则或项目规则
  2. 任一页 Agent 或单项规则失败时，其他可独立检查项仍会完成并返回结果
  3. 现有 HTTP 端点、C01–C40、结果 JSON 和 PATCH 人工处置契约保持兼容
  4. 现有前端在不修改数据消费逻辑的情况下展示新引擎结果
  5. VLM Prompt 仍只产生结构化事实，不承担合规判定
**Plans**: TBD

### Phase 6: 行为等价与真实 PDF 验收
**Goal**: 以自动化和真实证据证明新架构完整交付且没有改变审核行为
**Depends on**: Phase 5
**Requirements**: TEST-01, TEST-02, TEST-03, TEST-04
**Success Criteria** (what must be TRUE):
  1. 现有 31 个后端测试和新增的矩阵/Normalizer/规则直接测试全部通过
  2. 相同事实输入的 40 项状态、原因和证据在新旧引擎间没有非预期差异
  3. 两份真实 PDF 的关键检查完成回归，C30/C37 及对象级 bbox 证据未漂移
  4. 任何无法证明等价的差异都保持阻塞或人工复核，不以测试改写掩盖
**Plans**: TBD

## Progress

**Execution Order:** Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. 分层骨架与事实契约 | 0/TBD | Not started | - |
| 2. Normalizer 与六类通用规则 | 0/TBD | Not started | - |
| 3. 版本化检查矩阵 | 0/TBD | Not started | - |
| 4. 中集与 20GP 项目规则 | 0/TBD | Not started | - |
| 5. 统一引擎与兼容迁移 | 0/TBD | Not started | - |
| 6. 行为等价与真实 PDF 验收 | 0/TBD | Not started | - |
