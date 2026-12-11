'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  PanelLeftClose,
  PanelRightClose,
  Play,
  Radio,
} from 'lucide-react';
import { AppShell } from '@/components/app-shell';
import { PdfViewer, type PdfTarget } from '@/components/review/pdf-viewer';
import { RuleList } from '@/components/review/rule-list';
import { EvidencePanel } from '@/components/review/evidence-panel';
import { TaskStatusBadge } from '@/components/ui/badges';
import { Button } from '@/components/ui/button';
import { api, downloadReport, type EvidenceAnchor, type ProjectDetailView, type RuleResultView, type TaskStatus } from '@/lib/api';
import { mergeRuleEvent, useTaskEvents } from '@/lib/use-task-events';
import { cn, formatDateTime } from '@/lib/utils';

const DOMAIN_ORDER = ['说明书', '总图', '门端图', '侧板图', '前端图', '底架图', '顶板图', '商标图', '全局通用'];

export function ReviewPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;

  const [detail, setDetail] = useState<ProjectDetailView | null>(null);
  const [rules, setRules] = useState<RuleResultView[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<RuleResultView | null>(null);
  const [target, setTarget] = useState<PdfTarget | null>(null);
  const [activeEvIndex, setActiveEvIndex] = useState(0);
  const [middleVisible, setMiddleVisible] = useState(true);
  const [rightVisible, setRightVisible] = useState(true);
  const [starting, setStarting] = useState(false);
  const [rerunning, setRerunning] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const detailCache = useRef(new Map<string, RuleResultView>());

  const load = useCallback(async () => {
    try {
      const [d, rs] = await Promise.all([api.getProject(id), api.listRuleResults(id)]);
      setDetail(d);
      setRules(rs);
      setLoadError(null);
      const selected = (selectedKey && rs.find((item) => item.rule_key === selectedKey)) || rs[0];
      if (selected) {
        if (!selectedKey) setSelectedKey(selected.rule_key);
        setSelectedDetail(selected);
        detailCache.current.set(selected.rule_key, selected);
      }
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : '加载失败');
    }
  }, [id, selectedKey]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  /* ---------- SSE 实时进度 ---------- */
  const handleRuleDone = useCallback(
    (ruleKey: string, verdict: RuleResultView['verdict']) => {
      setRules((prev) => {
        const cached = detailCache.current.get(ruleKey);
        return mergeRuleEvent(prev, ruleKey, verdict, (k) => detailCache.current.get(k) ?? cached);
      });
      setSelectedDetail((prev) => (prev?.rule_key === ruleKey ? { ...prev, verdict, status: 'done' } : prev));
      void api.getRuleResult(id, ruleKey).then((fresh) => {
        detailCache.current.set(ruleKey, fresh);
        setRules((prev) => prev.map((item) => (item.rule_key === ruleKey ? fresh : item)));
        setSelectedDetail((prev) => (prev?.rule_key === ruleKey ? fresh : prev));
      }).catch(() => {
        /* SSE 的终态乐观更新已生效；详情可在下次页面加载时恢复 */
      });
    },
    [id],
  );

  const handleTaskStatus = useCallback(
    (status: TaskStatus) => {
      setDetail((prev) => (prev ? { ...prev, project: { ...prev.project, status } } : prev));
      if (status === 'completed') {
        void load();
      }
    },
    [load],
  );

  const { connected, lastBeat } = useTaskEvents(
    detail?.project.status === 'running' ||
      detail?.project.status === 'aggregating' ||
      rules.some((rule) => rule.status === 'running')
      ? id
      : undefined,
    { onOpen: load, onRuleDone: handleRuleDone, onTaskStatus: handleTaskStatus },
  );

  /* ---------- 选中项详情（懒加载 + 缓存） ---------- */
  const selectRule = useCallback(
    async (ruleKey: string) => {
      setSelectedKey(ruleKey);
      const cached = detailCache.current.get(ruleKey);
      if (cached) {
        setSelectedDetail(cached);
        setActiveEvIndex(0);
        return;
      }
      try {
        const r = await api.getRuleResult(id, ruleKey);
        detailCache.current.set(ruleKey, r);
        setSelectedDetail(r);
      } catch {
        const local = rules.find((x) => x.rule_key === ruleKey);
        if (local) setSelectedDetail(local);
      }
      setActiveEvIndex(0);
    },
    [id, rules],
  );

  /* ---------- 证据跳转（AC-02） ---------- */
  const jumpToEvidence = useCallback((anchor: EvidenceAnchor, index: number) => {
    if ((anchor.type === 'pdf' || anchor.type === 'doc') && anchor.file_id && anchor.rect && anchor.page != null) {
      setActiveEvIndex(index);
      setTarget({
        fileId: anchor.file_id,
        page: anchor.page,
        rect: anchor.rect,
        label: anchor.text,
        evidenceIndex: index,
      });
    }
  }, []);

  /* ---------- 键盘：[/] 折叠面板，j/k 移动选中 ---------- */
  const orderedKeys = useMemo(() => {
    const byDomain = new Map<string, RuleResultView[]>();
    rules.forEach((r) => {
      if (!byDomain.has(r.domain)) byDomain.set(r.domain, []);
      byDomain.get(r.domain)!.push(r);
    });
    return DOMAIN_ORDER.flatMap((d) => byDomain.get(d) ?? []).map((r) => r.rule_key);
  }, [rules]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === '[') setMiddleVisible((v) => !v);
      else if (e.key === ']') setRightVisible((v) => !v);
      else if (e.key === 'j' || e.key === 'k') {
        const i = selectedKey ? orderedKeys.indexOf(selectedKey) : -1;
        const next = e.key === 'j' ? Math.min(orderedKeys.length - 1, i + 1) : Math.max(0, i - 1);
        if (orderedKeys[next]) void selectRule(orderedKeys[next]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [orderedKeys, selectedKey, selectRule]);

  /* ---------- 操作 ---------- */
  const startReview = async () => {
    setStarting(true);
    try {
      await api.startProject(id);
      setDetail((prev) => (prev ? { ...prev, project: { ...prev.project, status: 'running' } } : prev));
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : '启动失败');
    } finally {
      setStarting(false);
    }
  };

  const rerun = async (ruleKey: string) => {
    setRerunning(true);
    try {
      await api.rerunRule(id, ruleKey);
      setSelectedDetail((prev) => (prev?.rule_key === ruleKey ? { ...prev, status: 'running', verdict: 'pending' } : prev));
      setRules((prev) => prev.map((r) => (r.rule_key === ruleKey ? { ...r, status: 'running', verdict: 'pending' } : r)));
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : '重跑失败');
    } finally {
      setRerunning(false);
    }
  };

  if (loadError && !detail) {
    return (
      <AppShell>
        <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
          <p className="text-danger">{loadError}</p>
          <Button variant="outline" onClick={() => void load()}>重试</Button>
          <Link href="/" className="text-sm text-accent hover:underline">返回仪表盘</Link>
        </div>
      </AppShell>
    );
  }

  if (!detail) {
    return (
      <AppShell>
        <div className="flex h-full items-center justify-center gap-3 text-muted">
          <Loader2 className="h-6 w-6 icon-spin" aria-hidden />
          <span>正在加载审图任务…</span>
        </div>
      </AppShell>
    );
  }

  const project = detail.project;
  if (!project) {
    return (
      <AppShell>
        <div className="flex h-full items-center justify-center text-muted">任务数据缺失</div>
      </AppShell>
    );
  }
  const isLive = project.status === 'running' || project.status === 'aggregating';
  const defaultPdfId = project.files?.find((f) => f.kind === 'pdf' || f.kind === 'trademark')?.id ?? '';

  return (
    <AppShell>
      {/* 顶部条：返回 + 任务名 + 状态 + 实时指示 + 导出 */}
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-surface px-3">
        <Link
          href="/"
          className="flex h-8 w-8 items-center justify-center rounded-sm text-muted transition-colors duration-fast hover:bg-surface-warm hover:text-fg"
          title="返回仪表盘"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden />
        </Link>
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <h1 className="truncate text-base font-semibold tracking-tight text-fg">{project.name}</h1>
          <TaskStatusBadge status={project.status} />
          {project.created_at && <span className="hidden text-xs text-meta md:inline">{formatDateTime(project.created_at)}</span>}
          {isLive && (
            <span
              className={cn(
                'flex items-center gap-1.5 text-xs',
                connected ? 'text-success' : 'text-warn',
              )}
              title={lastBeat ? `上次心跳 ${formatDateTime(new Date(lastBeat).toISOString())}` : '等待连接'}
            >
              <Radio className="h-3.5 w-3.5" aria-hidden />
              {connected ? '实时' : '连接中…'}
            </span>
          )}
        </div>
        <Button variant="outline" size="sm" onClick={() => void downloadReport(id).catch(() => setLoadError('报告导出失败'))}>
          <Download className="h-3.5 w-3.5" aria-hidden />
          导出报告
        </Button>
      </header>

      {/* 未开始提示 */}
      {project.status === 'created' && (
        <div className="flex items-center gap-3 border-b border-line bg-surface px-4 py-2.5">
          <p className="flex-1 text-sm text-muted">任务已创建，尚未开始审核。</p>
          <Button variant="primary" size="sm" onClick={() => void startReview()} loading={starting}>
            <Play className="h-3.5 w-3.5" aria-hidden />
            开始审核
          </Button>
        </div>
      )}
      {loadError && (
        <div className="border-b border-line bg-danger-bg px-4 py-2 text-sm text-danger">{loadError}</div>
      )}

      {/* 三栏主体 */}
      <div
        className="grid min-h-0 flex-1"
        style={{
          gridTemplateColumns: [
            `minmax(var(--panel-min-left), 1fr)`,
            middleVisible ? `var(--panel-middle)` : '',
            rightVisible ? `var(--panel-right)` : '',
          ]
            .filter(Boolean)
            .join(' '),
        }}
      >
        {/* 左栏：PDF */}
        <div className="relative min-h-0 min-w-0 border-r border-line">
          <PdfViewer
            files={project.files ?? []}
            defaultFileId={defaultPdfId}
            target={target}
            onTargetConsumed={() => setTarget(null)}
            onBadgeClick={(i) => {
              setActiveEvIndex(i);
              setRightVisible(true);
            }}
          />
          {/* 折叠控制器 */}
          <div className="absolute bottom-3 left-1/2 z-10 flex -translate-x-1/2 items-center gap-1 rounded-md bg-surface-elevated p-1 shadow-raised">
            <FoldBtn label="折叠中栏" on={() => setMiddleVisible((v) => !v)}>
              {middleVisible ? <PanelLeftClose className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
            </FoldBtn>
            <FoldBtn label="折叠右栏" on={() => setRightVisible((v) => !v)}>
              {rightVisible ? <PanelRightClose className="h-4 w-4" aria-hidden /> : <ChevronLeft className="h-4 w-4" aria-hidden />}
            </FoldBtn>
          </div>
        </div>

        {/* 中栏 */}
        {middleVisible && (
          <div className="min-h-0 min-w-0 border-r border-line">
            <RuleList
              rules={rules}
              selectedKey={selectedKey}
              onSelect={(k) => void selectRule(k)}
            />
          </div>
        )}

        {/* 右栏 */}
        {rightVisible && (
          <div className="min-h-0 min-w-0">
            <EvidencePanel
              rule={selectedDetail}
              files={project.files ?? []}
              activeEvidenceIndex={activeEvIndex}
              onJump={jumpToEvidence}
              onRerun={(k) => void rerun(k)}
              rerunning={rerunning}
            />
          </div>
        )}
      </div>
    </AppShell>
  );
}

function FoldBtn({ children, label, on }: { children: React.ReactNode; label: string; on: () => void }) {
  return (
    <button
      onClick={on}
      title={`${label}（快捷键）`}
      aria-label={label}
      className="flex h-7 w-7 items-center justify-center rounded-sm text-muted transition-colors duration-fast hover:bg-surface-warm hover:text-fg"
    >
      {children}
    </button>
  );
}
