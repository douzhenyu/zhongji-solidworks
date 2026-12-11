import { cn } from '@/lib/utils';
import type { TaskStatus, Verdict } from '@/lib/api';
import {
  CheckCircle2,
  CircleDashed,
  CircleSlash,
  Clock3,
  Loader2,
  MinusCircle,
  OctagonAlert,
  PlayCircle,
  StopCircle,
  TriangleAlert,
  XCircle,
} from 'lucide-react';

/* ---------- 规则项判定状态（五态 + pending/running 过渡态） ---------- */

const verdictMeta: Record<string, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  pass: { label: '通过', icon: CheckCircle2, cls: 'text-success bg-success-bg' },
  fail: { label: '不通过', icon: XCircle, cls: 'text-danger bg-danger-bg' },
  warning: { label: '待审', icon: MinusCircle, cls: 'text-warn bg-warn-bg' },
  skipped: { label: '不适用', icon: CircleSlash, cls: 'text-muted bg-[var(--muted-bg)]' },
  error: { label: '错误', icon: TriangleAlert, cls: 'text-danger bg-danger-bg' },
  pending: { label: '待审', icon: Clock3, cls: 'text-muted bg-[var(--muted-bg)]' },
  running: { label: '执行中', icon: Loader2, cls: 'text-info bg-accent-bg' },
};

export function VerdictBadge({ verdict, status }: { verdict?: Verdict; status?: string }) {
  const key = status === 'running' ? 'running' : verdict ?? 'pending';
  const meta = verdictMeta[key] ?? verdictMeta.pending;
  const Icon = meta.icon;
  const spin = key === 'running';
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-pill px-2 py-0.5 text-xs font-medium',
        meta.cls,
      )}
    >
      <Icon className={cn('h-3.5 w-3.5', spin && 'icon-spin')} aria-hidden />
      {meta.label}
    </span>
  );
}

/** 中栏列表行左侧的纯图标态（不含文字，节省宽度） */
export function VerdictIcon({ verdict, status }: { verdict?: Verdict; status?: string }) {
  const key = status === 'running' ? 'running' : verdict ?? 'pending';
  const meta = verdictMeta[key] ?? verdictMeta.pending;
  const Icon = meta.icon;
  const color = key === 'running' ? 'text-info' : meta.cls.split(' ')[0];
  return <Icon className={cn('h-4 w-4 shrink-0', color, key === 'running' && 'icon-spin')} aria-hidden />;
}

/* ---------- 任务级状态徽章 ---------- */

const taskStatusMeta: Record<string, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  created: { label: '已创建', icon: CircleDashed, cls: 'text-muted bg-[var(--muted-bg)]' },
  incomplete: { label: '文件不全', icon: TriangleAlert, cls: 'text-warn bg-warn-bg' },
  running: { label: '审核中', icon: Loader2, cls: 'text-info bg-accent-bg' },
  aggregating: { label: '汇总中', icon: PlayCircle, cls: 'text-info bg-accent-bg' },
  completed: { label: '已完成', icon: CheckCircle2, cls: 'text-success bg-success-bg' },
  failed: { label: '失败', icon: StopCircle, cls: 'text-danger bg-danger-bg' },
  interrupted: { label: '已中断', icon: OctagonAlert, cls: 'text-warn bg-warn-bg' },
};

export function TaskStatusBadge({ status }: { status?: TaskStatus }) {
  const meta = taskStatusMeta[status ?? 'created'] ?? taskStatusMeta.created;
  const Icon = meta.icon;
  const spin = status === 'running' || status === 'aggregating';
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-pill px-2 py-0.5 text-xs font-medium', meta.cls)}>
      <Icon className={cn('h-3.5 w-3.5', spin && 'icon-spin')} aria-hidden />
      {meta.label}
    </span>
  );
}

/* ---------- 重点项（标 * 22 项）警示徽章：文字+颜色双通道（AC-13） ---------- */

export function StarredBadge() {
  return (
    <span
      className="inline-flex shrink-0 items-center gap-0.5 rounded-pill bg-warn-bg px-1.5 py-0.5 text-xs font-semibold text-warn"
      title="重点项（审图清单标 * 项）"
    >
      <TriangleAlert className="h-3 w-3" aria-hidden />
      重点
    </span>
  );
}

/* ---------- 引擎徽章 ---------- */

export function EngineBadge({ engine }: { engine: string }) {
  const isVlm = engine === 'vlm';
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-pill px-1.5 py-0.5 text-xs font-medium',
        isVlm ? 'bg-accent-bg text-info' : 'bg-[var(--muted-bg)] text-muted',
      )}
    >
      {isVlm ? 'VLM' : '规则'}
    </span>
  );
}
