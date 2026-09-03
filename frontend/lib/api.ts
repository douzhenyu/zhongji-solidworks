/**
 * API 客户端 —— 类型来自 openapi.yaml 生成的 types/api.d.ts（单一契约来源，禁手写接口结构）。
 * 统一响应 {code, data, message}；code !== 0 抛 ApiError。
 * 开发期 mock：NEXT_PUBLIC_USE_MOCK=1 时走 mocks/db（UI 先行，后端就绪后切真实 API）。
 *
 * 契约 schema 所有属性为可选（openapi 未标 required），且 vlm_raw 等 nullable 字段
 * 生成类型与语义有偏差（Record<string, never> | undefined）。故定义「归一化视图类型」
 * （*View）：normalize* 后字段保证完整（字符串回退空串、数字回退 0、数组回退 []），
 * 组件一律消费 View 类型，杜绝 undefined 防御噪音。
 */
import type { components } from '@/types/api';
import { mockApi } from '@/mocks/db';

export type TaskStatus = components['schemas']['TaskStatus'];
export type Verdict = components['schemas']['Verdict'];
export type Domain = components['schemas']['Domain'];
export type EvidenceAnchor = components['schemas']['EvidenceAnchor'];
export type CreateProjectRequest = components['schemas']['CreateProjectRequest'];
export type CustomerInputs = components['schemas']['CustomerInputs'];
export type ProjectFileInput = components['schemas']['ProjectFileInput'];

/* ---------- 归一化视图类型 ---------- */

export interface ProjectFileView {
  id: string;
  kind: ProjectFileInput['kind'];
  path: string;
  sha256: string | null;
  size_bytes: number | null;
  indexed_at: string | null;
}

export interface ProjectView {
  id: string;
  name: string;
  status: TaskStatus;
  customer_inputs: CustomerInputs;
  files: ProjectFileView[];
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface DomainSummaryView {
  domain: Domain;
  total: number;
  pass: number;
  fail: number;
  warning: number;
  skipped: number;
  error: number;
  pending: number;
}

export interface ProjectDetailView {
  project: ProjectView;
  summary: Record<string, number>;
  per_domain_summary: DomainSummaryView[];
}

export interface RuleResultView {
  rule_key: string;
  domain: Domain;
  title: string;
  verdict: Verdict;
  engine: 'rule' | 'vlm';
  status: 'pending' | 'running' | 'done';
  is_starred: boolean;
  priority: 'P0' | 'P1';
  evidence: EvidenceAnchor[];
  vlm_raw: Record<string, unknown> | null;
  conclusion: string;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_cny: number | null;
  latency_ms: number | null;
  attempts: number;
  vlm_attempts: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK === '1';
const BASE = '/api/v1';

export class ApiError extends Error {
  code: number;
  constructor(code: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
  }
}

interface Envelope<T> {
  code: number;
  data: T | null;
  message: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    cache: 'no-store',
  });
  let body: Envelope<T>;
  try {
    body = (await res.json()) as Envelope<T>;
  } catch {
    throw new ApiError(res.status, `后端响应异常（HTTP ${res.status}）`);
  }
  if (!res.ok || body.code !== 0) {
    throw new ApiError(body.code ?? res.status, body.message || `请求失败（HTTP ${res.status}）`);
  }
  return body.data as T;
}

/* ---------- 归一化：契约字段全部可选，补默认值让组件拿到完整对象 ---------- */

function n<T>(v: T | null | undefined, fallback: T): T {
  return v === null || v === undefined ? fallback : v;
}

function normalizeFile(f: components['schemas']['ProjectFile'] | undefined): ProjectFileView {
  return {
    id: n(f?.id, ''),
    kind: n(f?.kind, 'pdf'),
    path: n(f?.path, ''),
    sha256: f?.sha256 ?? null,
    size_bytes: f?.size_bytes ?? null,
    indexed_at: f?.indexed_at ?? null,
  };
}

function normalizeProject(p: components['schemas']['Project'] | undefined): ProjectView {
  return {
    id: n(p?.id, ''),
    name: n(p?.name, '未命名任务'),
    status: n(p?.status, 'created'),
    customer_inputs: n(p?.customer_inputs, { tech_req: '', revision_reason: { type: '部门要求' } }),
    files: (p?.files ?? []).map(normalizeFile),
    created_at: n(p?.created_at, ''),
    updated_at: n(p?.updated_at, ''),
    finished_at: p?.finished_at ?? null,
  };
}

function normalizeSummary(s: components['schemas']['DomainSummary'] | undefined): DomainSummaryView {
  return {
    domain: n(s?.domain, '全局通用'),
    total: n(s?.total, 0),
    pass: n(s?.pass, 0),
    fail: n(s?.fail, 0),
    warning: n(s?.warning, 0),
    skipped: n(s?.skipped, 0),
    error: n(s?.error, 0),
    pending: n(s?.pending, 0),
  };
}

function normalizeRule(r: components['schemas']['RuleResult'] | undefined): RuleResultView {
  return {
    rule_key: n(r?.rule_key, ''),
    domain: n(r?.domain, '全局通用'),
    title: n(r?.title, ''),
    verdict: n(r?.verdict, 'pending'),
    engine: n(r?.engine, 'rule'),
    status: n(r?.status, 'pending'),
    is_starred: n(r?.is_starred, false),
    priority: n(r?.priority, 'P1'),
    evidence: r?.evidence ?? [],
    vlm_raw: (r?.vlm_raw as Record<string, unknown> | null | undefined) ?? null,
    conclusion: n(r?.conclusion, ''),
    tokens_in: r?.tokens_in ?? null,
    tokens_out: r?.tokens_out ?? null,
    cost_cny: r?.cost_cny ?? null,
    latency_ms: r?.latency_ms ?? null,
    attempts: n(r?.attempts, 0),
    vlm_attempts: n(r?.vlm_attempts, 0),
    error: r?.error ?? null,
    started_at: r?.started_at ?? null,
    finished_at: r?.finished_at ?? null,
  };
}

/* ---------- 端点封装（对应 openapi.yaml operationId） ---------- */

export const api = {
  async listProjects(page = 1, limit = 20): Promise<{ items: ProjectView[]; total: number; has_more: boolean }> {
    if (USE_MOCK) return mockApi.listProjects(page, limit);
    const data = await request<{ items?: components['schemas']['Project'][]; total?: number; has_more?: boolean }>(
      `/projects?page=${page}&limit=${limit}`,
    );
    return {
      items: (data.items ?? []).map(normalizeProject),
      total: n(data.total, 0),
      has_more: n(data.has_more, false),
    };
  },

  async getProject(id: string): Promise<ProjectDetailView> {
    if (USE_MOCK) return mockApi.getProject(id);
    const data = await request<components['schemas']['ProjectDetail']>(`/projects/${id}`);
    return {
      project: normalizeProject(data.project),
      summary: (data.summary ?? {}) as Record<string, number>,
      per_domain_summary: (data.per_domain_summary ?? []).map(normalizeSummary),
    };
  },

  async createProject(body: CreateProjectRequest): Promise<ProjectView> {
    if (USE_MOCK) return mockApi.createProject(body);
    const data = await request<components['schemas']['Project']>(`/projects`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
    return normalizeProject(data);
  },

  async deleteProject(id: string): Promise<void> {
    if (USE_MOCK) return mockApi.deleteProject(id);
    await request(`/projects/${id}`, { method: 'DELETE' });
  },

  async startProject(id: string): Promise<{ task_status: TaskStatus; started_at?: string }> {
    if (USE_MOCK) return mockApi.startProject(id);
    return request(`/projects/${id}/start`, { method: 'POST' });
  },

  async listRuleResults(id: string, filters?: { domain?: string; verdict?: string }): Promise<RuleResultView[]> {
    if (USE_MOCK) return mockApi.listRuleResults(id);
    const qs = new URLSearchParams();
    if (filters?.domain) qs.set('domain', filters.domain);
    if (filters?.verdict) qs.set('verdict', filters.verdict);
    const q = qs.toString();
    const data = await request<{ items?: components['schemas']['RuleResult'][] }>(
      `/projects/${id}/rules${q ? `?${q}` : ''}`,
    );
    return (data.items ?? []).map(normalizeRule);
  },

  async getRuleResult(id: string, ruleKey: string): Promise<RuleResultView> {
    if (USE_MOCK) return mockApi.getRuleResult(id, ruleKey);
    const data = await request<components['schemas']['RuleResult']>(`/projects/${id}/rules/${ruleKey}`);
    return normalizeRule(data);
  },

  async rerunRule(id: string, ruleKey: string): Promise<void> {
    if (USE_MOCK) return mockApi.rerunRule(id, ruleKey);
    await request(`/projects/${id}/rules/${ruleKey}/rerun`, { method: 'POST' });
  },

  /** 原始 PDF 地址（走 Next rewrites 代理，mock 时指向本地样例图纸） */
  fileUrl(fileId: string): string {
    if (USE_MOCK) return mockApi.fileUrl(fileId);
    return `${BASE}/files/${fileId}`;
  },

  /** SSE 事件流地址 */
  eventsUrl(id: string): string {
    return `${BASE}/projects/${id}/events`;
  },
};

/** 导出保留全部原始页面的批注 PDF（浏览器下载） */
export async function downloadReport(id: string): Promise<void> {
  const res = await fetch(`${BASE}/projects/${id}/report?format=pdf`, { cache: 'no-store' });
  if (!res.ok) throw new ApiError(res.status, '报告导出失败');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `审图批注-${id}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}
