/**
 * Mock 数据层 —— 仅在 NEXT_PUBLIC_USE_MOCK=1 时启用（后端未就绪期的 UI 开发底座）。
 * 数据形状严格遵循 openapi.yaml 契约（RuleResult/EvidenceAnchor/Project）。
 * 规则清单取自后端 rules_40.json 副本（40 项、22 个标 * 项与契约一致）。
 * 判定为确定性伪随机（stableHash），保证每次刷新结果稳定。
 */
import rules40 from '@/mocks/rules_40.json';
import type {
  CreateProjectRequest,
  Domain,
  EvidenceAnchor,
  ProjectFileView,
  ProjectView,
  RuleResultView,
} from '@/lib/api';
import { stableHash } from '@/lib/utils';

type RuleDef = {
  rule_key: string;
  domain: string;
  title: string;
  source: string;
  priority: string;
  is_starred: boolean;
  on_missing: string;
  target_files?: string[];
};

const RULES = (rules40 as { rules: RuleDef[] }).rules;

/* 总装配图（000A22G1G，A3 横版 1191×842pt，单页）实测文本锚点 —— PDF 用户空间坐标（原点左下） */
const G1_ANCHORS = [
  { text: 'INTERNAL HEIGHT 2393', page: 1, rect: { x: 758, y: 225, w: 92, h: 16 } },
  { text: 'INTERNAL WIDTH 2352', page: 1, rect: { x: 668, y: 191, w: 92, h: 16 } },
  { text: 'DOOR OPENING WIDTH 2340', page: 1, rect: { x: 376, y: 441, w: 112, h: 16 } },
  { text: 'SECTION D-D', page: 1, rect: { x: 582, y: 389, w: 54, h: 17 } },
  { text: 'CAM 5', page: 1, rect: { x: 729, y: 317, w: 32, h: 15 } },
  { text: 'SEALING', page: 1, rect: { x: 675, y: 310, w: 38, h: 15 } },
];

/* 商标图（CIMC20GP，单页）铭牌区域锚点 */
const TM_ANCHORS = [
  { text: 'MAX GROSS 30,480 KG', page: 1, rect: { x: 505, y: 960, w: 82, h: 24 } },
  { text: 'TARE 2,100 KG', page: 1, rect: { x: 523, y: 988, w: 62, h: 24 } },
  { text: 'CUBE 33.2 CU.M.', page: 1, rect: { x: 474, y: 985, w: 70, h: 24 } },
];

type Verdict = RuleResultView['verdict'];

function pickVerdict(ruleKey: string): Verdict {
  const h = stableHash(ruleKey) % 100;
  if (h < 58) return 'pass';
  if (h < 72) return 'fail';
  if (h < 84) return 'warning';
  if (h < 92) return 'skipped';
  return 'error';
}

function evidenceFor(rule: RuleDef, verdict: Verdict): EvidenceAnchor[] {
  const evs: EvidenceAnchor[] = [];
  const isTm = rule.domain === '商标图' || (rule.target_files ?? []).includes('trademark');
  const pool = isTm ? TM_ANCHORS : G1_ANCHORS;
  const a1 = pool[stableHash(rule.rule_key) % pool.length];
  const a2 = pool[stableHash(rule.rule_key + 'x') % pool.length];
  const fileId = isTm ? 'file-tm' : 'file-g1';

  if (rule.source === 'doc_compare') {
    // 一致性比对项：双方证据（说明书取值 X / 图纸取值 Y）
    evs.push({
      type: 'doc',
      text: `${rule.domain}·说明书取值：${isTm ? '商标材质为铝板转贴' : '内高 2393mm / 内宽 2352mm'}`,
      side: 'manual',
    });
    evs.push({
      type: 'pdf',
      file_id: fileId,
      page: a1.page,
      rect: a1.rect,
      text: `图纸取值：${a1.text}`,
      side: 'drawing',
    });
    return evs;
  }

  if (rule.source === 'vlm') {
    evs.push({
      type: 'pdf',
      file_id: fileId,
      page: a1.page,
      rect: a1.rect,
      text: `VLM 图面识别：${a1.text}（置信度 0.92）`,
    });
    if (stableHash(rule.rule_key) % 3 === 0) {
      evs.push({
        type: 'pdf',
        file_id: fileId,
        page: a2.page,
        rect: a2.rect,
        text: `VLM 图面识别：${a2.text}（置信度 0.87）`,
      });
    }
    return evs;
  }

  // json_field / spatial：JSON 字段值证据 + 图纸锚点
  evs.push({ type: 'json', file_id: 'file-g1-json', text: `000A22G1G api.json 字段值：${a1.text}` });
  evs.push({
    type: 'pdf',
    file_id: fileId,
    page: a1.page,
    rect: a1.rect,
    text: `图面位置：${a1.text}`,
  });
  return evs;
}

function conclusionFor(rule: RuleDef, verdict: Verdict): string {
  switch (verdict) {
    case 'pass':
      return `${rule.domain}项符合要求，证据与说明书一致。`;
    case 'fail':
      return `比对不一致：说明书取值与图纸取值存在偏差，需整改后复核。`;
    case 'warning':
      return `规则依赖的输入缺失或无法自动核验，降级为需人工复核。`;
    case 'skipped':
      return `该规则对当前箱型不适用（on_missing 降级），已跳过。`;
    case 'error':
      return `引擎执行异常（重试 2 次后放弃），可单项重跑。`;
    default:
      return '';
  }
}

function makeResult(rule: RuleDef, verdict: Verdict): RuleResultView {
  const isVlm = rule.source === 'vlm';
  return {
    rule_key: rule.rule_key,
    domain: rule.domain as Domain,
    title: rule.title,
    verdict,
    engine: isVlm ? 'vlm' : 'rule',
    status: verdict === 'pending' ? 'pending' : 'done',
    is_starred: rule.is_starred,
    priority: rule.priority === 'P0' ? 'P0' : 'P1',
    evidence: verdict === 'pending' ? [] : evidenceFor(rule, verdict),
    vlm_raw: isVlm && verdict !== 'pending' ? {
      model: 'qwen-vl-max-latest',
      structured: { finding: '图面要素与规则要求一致', confidence: 0.92 },
      raw_response_snippet: '{"verdict":"pass","finding":"...","confidence":0.92}',
    } : null,
    conclusion: conclusionFor(rule, verdict),
    tokens_in: isVlm ? 1180 + (stableHash(rule.rule_key) % 640) : null,
    tokens_out: isVlm ? 180 + (stableHash(rule.rule_key) % 120) : null,
    cost_cny: isVlm ? Number((0.021 + (stableHash(rule.rule_key) % 30) / 1000).toFixed(3)) : null,
    latency_ms: isVlm ? 4200 + (stableHash(rule.rule_key) % 3800) : 180 + (stableHash(rule.rule_key) % 1400),
    attempts: verdict === 'error' ? 2 : 0,
    vlm_attempts: isVlm ? 1 : 0,
    error: verdict === 'error' ? 'VLM 返回结构化解析失败（2 次重试后放弃）' : null,
    started_at: verdict === 'pending' ? null : '2026-08-28T09:30:00Z',
    finished_at: verdict === 'pending' ? null : '2026-08-28T09:31:00Z',
  };
}

function initResults(): Map<string, RuleResultView> {
  const m = new Map<string, RuleResultView>();
  for (const r of RULES) m.set(r.rule_key, makeResult(r, 'pending'));
  return m;
}

interface MockProject {
  project: ProjectView;
  results: Map<string, RuleResultView>;
}

const store = new Map<string, MockProject>();
const listeners = new Set<(projectId: string, ev: MockEvent) => void>();
const tickers = new Map<string, ReturnType<typeof setInterval>>();

export type MockEvent =
  | { type: 'rule_done'; rule_key: string; verdict: Verdict }
  | { type: 'task_status'; status: string }
  | { type: 'heartbeat' };

function seed() {
  if (store.size > 0) return;

  const baseFiles: ProjectFileView[] = [
    { id: 'file-g1', kind: 'pdf' as const, path: '/Users/dou/work/api_json/000A22G1G_总装配_21A-00_api.pdf', sha256: 'a1b2c3', size_bytes: 457288, indexed_at: '2026-08-28T09:00:00Z' },
    { id: 'file-g1-json', kind: 'api_json' as const, path: '/Users/dou/work/api_json/000A22G1G_总装配_21A-00_api.json', sha256: 'd4e5f6', size_bytes: 24017808, indexed_at: '2026-08-28T09:00:00Z' },
    { id: 'file-g1-spatial', kind: 'spatial' as const, path: '/Users/dou/work/api_json/000A22G1G_总装配_21A-00_spatial.json', sha256: '112233', size_bytes: 7121375, indexed_at: '2026-08-28T09:00:00Z' },
    { id: 'file-doc', kind: 'docx' as const, path: '/Users/dou/work/api_json/CIMC20-21A.docx', sha256: '445566', size_bytes: 64798, indexed_at: '2026-08-28T09:00:00Z' },
    { id: 'file-tm', kind: 'trademark' as const, path: '/Users/dou/work/api_json/CIMC20GP_26A-00-页面.pdf', sha256: '778899', size_bytes: 147518, indexed_at: '2026-08-28T09:00:00Z' },
  ];

  // 任务 1：已完成（40 项全终态）
  const p1: MockProject = {
    project: {
      id: 'proj-001', name: '20GP 21A-00 总装配出图审核', status: 'completed',
      customer_inputs: { tech_req: '外漆 RAL1007，内漆 RAL7001；地板 28mm 松木。', revision_reason: { type: '标准更新' } },
      files: baseFiles,
      created_at: '2026-08-27T14:20:00Z', updated_at: '2026-08-27T14:52:00Z', finished_at: '2026-08-27T14:52:00Z',
    },
    results: new Map(RULES.map((r) => [r.rule_key, makeResult(r, pickVerdict(r.rule_key))])),
  };

  // 任务 2：进行中（前 17 项已终态，其余 pending，订阅后逐项推进）
  const p2: MockProject = {
    project: {
      id: 'proj-002', name: '20HC 21A-01 门端变更审核', status: 'running',
      customer_inputs: { tech_req: '门封胶条改为 EPDM；铰链加长 30mm。', revision_reason: { type: '部门要求' } },
      files: baseFiles,
      created_at: '2026-08-28T09:12:00Z', updated_at: '2026-08-28T09:20:00Z', finished_at: null,
    },
    results: initResults(),
  };
  RULES.slice(0, 17).forEach((r) => p2.results.set(r.rule_key, makeResult(r, pickVerdict(r.rule_key))));

  // 任务 3：已创建未开始
  const p3: MockProject = {
    project: {
      id: 'proj-003', name: '40GP 21A-02 新箱型试点', status: 'created',
      customer_inputs: { tech_req: '按 40GP 标准箱型，无特殊要求。', revision_reason: { type: '其他', other_text: '新箱型首试' } },
      files: baseFiles,
      created_at: '2026-08-28T10:05:00Z', updated_at: '2026-08-28T10:05:00Z', finished_at: null,
    },
    results: initResults(),
  };

  store.set('proj-001', p1);
  store.set('proj-002', p2);
  store.set('proj-003', p3);
}

/** running 任务的逐项推进 ticker（模拟 SSE rule_done） */
function ensureTicker(projectId: string) {
  if (tickers.has(projectId)) return;
  const mp = store.get(projectId);
  if (!mp || mp.project.status !== 'running') return;
  const id = setInterval(() => {
    const next = [...mp.results.values()].find((r) => r.status === 'pending');
    if (!next) {
      clearInterval(id);
      tickers.delete(projectId);
      mp.project = { ...mp.project, status: 'aggregating', updated_at: new Date().toISOString() };
      notify(projectId, { type: 'task_status', status: 'aggregating' });
      setTimeout(() => {
        mp.project = { ...mp.project, status: 'completed', finished_at: new Date().toISOString() };
        notify(projectId, { type: 'task_status', status: 'completed' });
      }, 1800);
      return;
    }
    const rule = RULES.find((r) => r.rule_key === next.rule_key)!;
    const done = makeResult(rule, pickVerdict(rule.rule_key));
    mp.results.set(next.rule_key, done);
    notify(projectId, { type: 'rule_done', rule_key: done.rule_key, verdict: done.verdict });
  }, 900);
  tickers.set(projectId, id);
}

function notify(projectId: string, ev: MockEvent) {
  listeners.forEach((fn) => fn(projectId, ev));
}

export const mockApi = {
  listProjects(_page: number, _limit: number) {
    seed();
    const items = [...store.values()].map((m) => m.project).sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
    return Promise.resolve({ items, total: items.length, has_more: false });
  },

  getProject(id: string) {
    seed();
    const mp = store.get(id);
    if (!mp) return Promise.reject(new Error('project not found'));
    const results = [...mp.results.values()];
    const domains = [...new Set(RULES.map((r) => r.domain))];
    const per_domain_summary = domains.map((d) => {
      const rs = results.filter((r) => r.domain === d);
      return {
        domain: d as Domain, total: rs.length,
        pass: rs.filter((r) => r.verdict === 'pass').length,
        fail: rs.filter((r) => r.verdict === 'fail').length,
        warning: rs.filter((r) => r.verdict === 'warning').length,
        skipped: rs.filter((r) => r.verdict === 'skipped').length,
        error: rs.filter((r) => r.verdict === 'error').length,
        pending: rs.filter((r) => r.verdict === 'pending').length,
      };
    });
    const summary = {
      pass: results.filter((r) => r.verdict === 'pass').length,
      fail: results.filter((r) => r.verdict === 'fail').length,
      warning: results.filter((r) => r.verdict === 'warning').length,
      skipped: results.filter((r) => r.verdict === 'skipped').length,
      error: results.filter((r) => r.verdict === 'error').length,
    };
    return Promise.resolve({ project: mp.project, summary, per_domain_summary });
  },

  listRuleResults(id: string) {
    seed();
    const mp = store.get(id);
    if (!mp) return Promise.reject(new Error('project not found'));
    return Promise.resolve([...mp.results.values()]);
  },

  getRuleResult(id: string, ruleKey: string) {
    seed();
    const r = store.get(id)?.results.get(ruleKey);
    if (!r) return Promise.reject(new Error('rule not found'));
    return Promise.resolve(r);
  },

  createProject(body: CreateProjectRequest) {
    seed();
    const id = `proj-${String(store.size + 1).padStart(3, '0')}`;
    const now = new Date().toISOString();
    const project: ProjectView = {
      id,
      name: body.name || '未命名任务',
      status: 'created',
      customer_inputs: body.customer_inputs,
      files: body.files.map((f, i) => ({
        id: `file-${id}-${i}`, kind: f.kind, path: f.path,
        sha256: null, size_bytes: null, indexed_at: null,
      })),
      created_at: now, updated_at: now, finished_at: null,
    };
    store.set(id, { project, results: initResults() });
    return Promise.resolve(project);
  },

  deleteProject(id: string) {
    seed();
    const mp = store.get(id);
    if (!mp) return Promise.reject(new Error('project not found'));
    if (mp.project.status === 'running' || mp.project.status === 'aggregating') {
      return Promise.reject(new Error('任务正在执行，不能删除'));
    }
    const ticker = tickers.get(id);
    if (ticker) clearInterval(ticker);
    tickers.delete(id);
    store.delete(id);
    return Promise.resolve();
  },

  startProject(id: string) {
    seed();
    const mp = store.get(id);
    if (!mp) return Promise.reject(new Error('project not found'));
    if (mp.project.status === 'running' || mp.project.status === 'aggregating') {
      return Promise.reject(new Error('任务处于 running，不能重复触发'));
    }
    mp.project = { ...mp.project, status: 'running', updated_at: new Date().toISOString() };
    ensureTicker(id);
    return Promise.resolve({ task_status: 'running' as const, started_at: new Date().toISOString() });
  },

  rerunRule(id: string, ruleKey: string) {
    seed();
    const mp = store.get(id);
    if (!mp) return Promise.reject(new Error('project not found'));
    const rule = RULES.find((r) => r.rule_key === ruleKey);
    const cur = mp.results.get(ruleKey);
    if (!rule || !cur) return Promise.reject(new Error('rule not found'));
    mp.results.set(ruleKey, makeResult(rule, pickVerdict(ruleKey + 'r')));
    notify(id, { type: 'rule_done', rule_key: ruleKey, verdict: mp.results.get(ruleKey)!.verdict });
    return Promise.resolve();
  },

  fileUrl(fileId: string) {
    if (fileId === 'file-tm') return '/mock/CIMC20GP.pdf';
    return '/mock/000A22G1G.pdf';
  },

  subscribe(projectId: string, onEvent: (ev: MockEvent) => void): () => void {
    seed();
    const fn = (pid: string, ev: MockEvent) => {
      if (pid === projectId) onEvent(ev);
    };
    listeners.add(fn);
    // running 任务恢复推进（模拟断线重连后 SSE 恢复）
    const mp = store.get(projectId);
    if (mp && mp.project.status === 'running') ensureTicker(projectId);
    return () => listeners.delete(fn);
  },
};
