# 中集 PDF 智能审图后端规则引擎重构

## What This Is

这是一个面向工程师的单份 PDF 智能审图 POC：说明书使用文字层提取，7 类图纸按页交给 VLM 提取客观事实，本地确定性规则生成 40 项审查结果和对象级证据。本项目将按“检查矩阵定义比什么、6 类通用规则定义怎么比、项目特定规则承载工程逻辑”的方式对现有后端进行等价重构。

## Core Value

每一条自动审查结论都必须来自可追溯的事实和确定性规则，证据不足时绝不判定为通过。

## Requirements

### Validated

- ✓ 系统可上传并审查单份、不超过 5 MB/30 页的 PDF，审查结果保存在本地 JSON 中 — existing
- ✓ 说明书使用 PDF 文字层提取，7 类图纸按页并行调用 VLM 提取事实 — existing
- ✓ 页面 Agent 输出页码、对象级 bbox、原文和置信度，审核规则不由 Prompt 判定 — existing
- ✓ 系统完整展示 40 项清单，并区分 `pass`、`finding`、`review_required`、`not_applicable`、`extraction_failed` 和 `unreviewable` — existing
- ✓ 系统已实现等值、范围、集合成员、存在性、空间关系和派生公式 6 类通用规则，其中 6 个检查项已接入矩阵执行器 — existing
- ✓ 现有 C30 地板钉/PP 支撑和 C37 CSC 铭牌等工程规则保留了语义、单位换算和证据不足状态 — existing
- ✓ 前端支持上传、轮询、历史、PDF 证据框和人工处置结果 — existing

### Active

- [ ] 按参考文档建立 `backend/review_engine/` 分层结构，覆盖 schemas、extractors、normalizers、rules、project_rules、checks 和统一 engine
- [ ] 将现有 40 项检查定义迁移到版本化 `check_matrix.yaml`，明确 expected/actual 来源、适用性、缺失状态和严重度
- [ ] 将单位、公差、材料、颜色、位置、构件名称、数字和版本等工程表达从规则中拆分到 normalizers
- [ ] 将等值、范围、集合成员、存在性、空间关系和派生公式拆分为独立通用规则模块
- [ ] 将无法由通用规则表达的 20GP 工程知识收敛到 `cimc_common` 和 `20gp` 项目特定规则中
- [ ] 通过统一引擎调度矩阵规则与项目特定规则，将现有巨型分支评估器收缩为薄适配层
- [ ] 重构前后保持 API、前端、40 项清单、状态、原因和证据格式兼容
- [ ] 现有自动化测试全部通过，并使用两份现有真实 PDF 验证主要规则的结果与证据不因重构漂移

### Out of Scope

- 40HC 真实项目规则 — 本期仅迁移已验证的 20GP，后续按同一架构增加
- 具体客户的 `customer_xxx` 规则 — 缺少权威客户基准，不创建空配置或推测规则
- 数据库、任务队列、鉴权、多用户和生产部署 — 本期专注审核引擎边界
- 新增或改写现有工程结论 — 这是等价重构，不借机扩大自动审核范围
- 规则管理 UI 和运行时在线编辑 — 规则仍随代码版本审查、测试和发布

## Context

- 现有系统是单机、单用户、本地 JSON 存储的 POC，已有 FastAPI + React/Vite 的完整使用闭环。
- 当前审核调用路径是 `backend.app` → `ReviewPipeline` → 说明书/页面事实提取 → `evaluate_checks` → 矩阵/通用规则与大量特例分支 → JSON 结果。
- `backend/review_rules.py` 同时承担通用调度、证据组装和项目特定工程判定，是本期最主要的混合责任和变更风险。
- 现有 `backend/checks.py`、`backend/rule_engine.py` 和 `backend/matrix_engine.py` 已验证检查矩阵与 6 类通用规则方向可行，但仍只是部分迁移。
- 工程师保留最终审核权；本系统的职责是真实提取、可解释比较、证据定位和明确暴露不确定性。

## Constraints

- **架构**: 必须按参考文档建立 schemas/extractors/normalizers/rules/project_rules/checks/engine 分层 — 用户明确选择该结构
- **判定边界**: VLM 只回答“看到了什么”，Normalizer/Fact Engine 处理表达，Rule Engine 负责“是否符合” — 防止 Prompt 隐藏业务判定
- **保守状态**: 缺少依据、提取失败、空间关系不明或不适用必须保持独立状态，不得合并为 PASS
- **兼容性**: 不改变现有 HTTP 接口、前端消费结构、检查 ID 和人工处置流程 — 重构应对当前用户透明
- **验证**: 使用 `.venv/bin/python` 运行自动化测试，并对真实 PDF 进行回归 — 仅合成 fixture 不足以证明工程结论未漂移
- **范围**: 只有 20GP 和中集通用规则进入 v1 — 未经验证的箱型/客户配置不提前脚手架化

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| 按参考文档重建完整 `backend/review_engine/` 分层 | 现有后端混合了提取、标准化、通用规则、工程特例和证据组装，难以维护 | — Pending |
| 使用 `check_matrix.yaml` 作为 40 项检查的版本化定义 | 规则变化应优先落在可审查配置中，而不是散落到 Prompt 和条件分支 | — Pending |
| 通用规则与项目特定规则分离 | 通用比较语义需稳定复用，工程知识需独立演进和测试 | — Pending |
| v1 只实现中集通用与 20GP 规则 | 40HC 和客户规则缺少已验证基准，不为未来需求创建空实现 | — Pending |
| 实施采用行为等价、分批迁移 | 审图是高风险工程流程，每批都必须有可对比的测试和真实 PDF 证据 | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd:complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-08-18 after initialization*
