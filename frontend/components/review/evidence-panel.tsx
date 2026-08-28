'use client';

import { useMemo, useState } from 'react';
import {
  BookOpenText,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Clock3,
  Crosshair,
  FileJson2,
  FileText,
  RotateCcw,
  ScanText,
  TriangleAlert,
} from 'lucide-react';
import { EngineBadge, VerdictBadge } from '@/components/ui/badges';
import { Button } from '@/components/ui/button';
import type { EvidenceAnchor, RuleResultView } from '@/lib/api';
import { cn } from '@/lib/utils';

interface Props {
  rule: RuleResultView | null;
  activeEvidenceIndex: number;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
  onRerun: (ruleKey: string) => void;
  rerunning: boolean;
}

/**
 * 右栏（420px）：单条规则详情 + 证据区 + VLM 原始返回 / tokens / cost。
 * 一致性项显示「说明书取值 X / 图纸取值 Y」双方证据（AC-03）。
 * 点击证据「定位」→ 左栏 PDF 跳转 + 琥珀高亮（AC-02）。
 */
export function EvidencePanel({ rule, activeEvidenceIndex, onJump, onRerun, rerunning }: Props) {
  const [vlmOpen, setVlmOpen] = useState(false);

  const manual = useMemo(() => rule?.evidence?.find((e) => e.side === 'manual'), [rule]);
  const drawing = useMemo(() => rule?.evidence?.find((e) => e.side === 'drawing'), [rule]);
  const isCompare = !!manual && !!drawing;

  if (!rule) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 bg-surface px-8 text-center">
        <ScanText className="h-8 w-8 text-meta" aria-hidden />
        <p className="text-sm leading-relaxed text-muted">
          在左侧选择一个审核项，此处展示判定详情与证据原文
        </p>
      </div>
    );
  }

  const canRerun = rule.verdict === 'error' || rule.verdict === 'warning';

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      <div className="border-b border-line px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm font-medium text-meta">{rule.rule_key}</span>
          <span className="text-sm text-muted">{rule.domain}</span>
          <span className="ml-auto flex items-center gap-1.5">
            <EngineBadge engine={rule.engine} />
            {rule.priority === 'P0' && (
              <span className="rounded-pill bg-danger-bg px-1.5 py-0.5 text-xs font-medium text-danger">P0</span>
            )}
          </span>
        </div>
        <h2 className="mt-1.5 text-base font-medium leading-snug text-fg">{rule.title}</h2>
        <div className="mt-2 flex items-center justify-between gap-2">
          <VerdictBadge verdict={rule.verdict} status={rule.status} />
          {canRerun && (
            <Button variant="outline" size="sm" onClick={() => onRerun(rule.rule_key)} loading={rerunning}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              重跑此项
            </Button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4">
        {/* 判定结论 */}
        {rule.conclusion && (
          <section className="mb-4">
            <SectionTitle>判定结论</SectionTitle>
            <p className="text-sm leading-relaxed text-fg-2">{rule.conclusion}</p>
          </section>
        )}

        {rule.error && (
          <section className="mb-4 flex items-start gap-2 rounded-sm bg-danger-bg px-3 py-2 text-sm text-danger">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            <span>{rule.error}</span>
          </section>
        )}

        {/* 双方证据（AC-03：说明书取值 X / 图纸取值 Y） */}
        {isCompare && (
          <section className="mb-4">
            <SectionTitle>比对双方</SectionTitle>
            <div className="space-y-2">
              <CompareRow icon={<BookOpenText className="h-3.5 w-3.5" aria-hidden />} side="说明书取值" text={manual!.text} onLocate={manual!.rect ? () => onJump(manual!, 0) : undefined} />
              <CompareRow icon={<FileText className="h-3.5 w-3.5" aria-hidden />} side="图纸取值" text={drawing!.text} onLocate={drawing!.rect ? () => onJump(drawing!, 1) : undefined} />
            </div>
          </section>
        )}

        {/* 证据区 */}
        {!isCompare && (rule.evidence ?? []).length > 0 && (
          <section className="mb-4">
            <SectionTitle>
              证据原文
              <span className="font-mono text-xs font-normal text-meta">({(rule.evidence ?? []).length})</span>
            </SectionTitle>
            <ul className="space-y-2">
              {(rule.evidence ?? []).map((ev, i) => (
                <EvidenceRow
                  key={i}
                  anchor={ev}
                  index={i}
                  active={i === activeEvidenceIndex}
                  onJump={() => onJump(ev, i)}
                />
              ))}
            </ul>
          </section>
        )}

        {!isCompare && (rule.evidence ?? []).length === 0 && rule.verdict !== 'pending' && (
          <p className="text-sm text-muted">该项无证据原文（规则降级项）。</p>
        )}

        {/* VLM 原始返回 */}
        {rule.vlm_raw && (
          <section className="mb-4">
            <button
              onClick={() => setVlmOpen((v) => !v)}
              className="flex w-full items-center gap-2 rounded-sm bg-surface-warm px-3 py-2 text-sm font-medium text-fg-2 transition-colors duration-fast hover:bg-surface-warm"
            >
              {vlmOpen ? <ChevronDown className="h-4 w-4 text-meta" aria-hidden /> : <ChevronRight className="h-4 w-4 text-meta" aria-hidden />}
              VLM 原始返回
              <span className="ml-auto font-mono text-xs text-meta">{rule.engine}</span>
            </button>
            {vlmOpen && (
              <pre className="mt-2 max-h-64 overflow-auto rounded-sm border border-line bg-bg p-3 font-mono text-xs leading-relaxed text-fg-2">
                {JSON.stringify(rule.vlm_raw, null, 2)}
              </pre>
            )}
          </section>
        )}

        {/* 元数据 */}
        <section className="mb-4">
          <SectionTitle>执行信息</SectionTitle>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <MetaRow label="Tokens in" value={rule.tokens_in != null ? rule.tokens_in.toLocaleString() : '—'} mono />
            <MetaRow label="Tokens out" value={rule.tokens_out != null ? rule.tokens_out.toLocaleString() : '—'} mono />
            <MetaRow label="成本 (CNY)" value={rule.cost_cny != null ? `¥${rule.cost_cny.toFixed(3)}` : '—'} mono />
            <MetaRow label="延迟" value={rule.latency_ms != null ? `${rule.latency_ms} ms` : '—'} mono />
            <MetaRow label="重试" value={String(rule.attempts ?? 0)} mono />
            <MetaRow label="引擎" value={rule.engine === 'vlm' ? '视觉大模型' : '规则引擎'} />
          </dl>
        </section>
      </div>
    </div>
  );
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-meta">{children}</h3>;
}

const TYPE_ICON = {
  doc: BookOpenText,
  json: FileJson2,
  pdf: FileText,
  input: CircleAlert,
};

function EvidenceRow({
  anchor,
  index,
  active,
  onJump,
}: {
  anchor: EvidenceAnchor;
  index: number;
  active: boolean;
  onJump: () => void;
}) {
  const Icon = TYPE_ICON[anchor.type] ?? FileText;
  const locatable = anchor.type === 'pdf' && !!anchor.rect && anchor.page != null;
  return (
    <li
      className={cn(
        'rounded-sm border px-3 py-2 transition-colors duration-fast',
        active ? 'border-accent bg-accent-bg-soft' : 'border-line bg-surface hover:bg-surface-warm',
      )}
    >
      <div className="flex items-start gap-2">
        <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-sm bg-surface-warm text-muted">
          <Icon className="h-3.5 w-3.5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-xs text-meta">{index + 1}</span>
            <span className="rounded-sm bg-surface-warm px-1 text-xs text-fg-2">
              {anchor.side === 'manual' ? '说明书' : anchor.side === 'drawing' ? '图纸' : TYPE_LABEL[anchor.type]}
            </span>
            {anchor.page != null && <span className="text-xs text-meta">P{anchor.page}</span>}
          </div>
          <p className="mt-1 break-words text-sm leading-relaxed text-fg-2">{anchor.text}</p>
        </div>
        {locatable && (
          <button
            onClick={onJump}
            className="flex shrink-0 items-center gap-1 rounded-sm border border-line bg-surface px-2 py-1 text-xs font-medium text-accent transition-colors duration-fast hover:bg-surface-warm"
            title="定位到图纸"
          >
            <Crosshair className="h-3.5 w-3.5" aria-hidden />
            定位
          </button>
        )}
      </div>
    </li>
  );
}

const TYPE_LABEL: Record<string, string> = {
  doc: '说明书原文',
  json: 'JSON 字段',
  pdf: '图面区域',
  input: '客户输入',
};

function CompareRow({
  icon,
  side,
  text,
  onLocate,
}: {
  icon: React.ReactNode;
  side: string;
  text: string;
  onLocate?: () => void;
}) {
  return (
    <div className="flex items-start gap-2 rounded-sm border border-line bg-surface px-3 py-2">
      <span className="mt-0.5 text-accent">{icon}</span>
      <div className="min-w-0 flex-1">
        <span className="text-xs font-medium text-fg-2">{side}</span>
        <p className="mt-0.5 break-words text-sm leading-relaxed text-fg-2">{text}</p>
      </div>
      {onLocate && (
        <button
          onClick={onLocate}
          className="flex shrink-0 items-center gap-1 rounded-sm px-1.5 py-1 text-xs font-medium text-accent hover:bg-surface-warm"
        >
          <Crosshair className="h-3.5 w-3.5" aria-hidden />
          定位
        </button>
      )}
    </div>
  );
}

function MetaRow({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="flex items-center gap-1 text-xs text-muted">
        <Clock3 className="h-3 w-3" aria-hidden />
        {label}
      </dt>
      <dd className={cn('mt-0.5 text-fg-2', mono && 'font-mono tabular-nums')}>{value}</dd>
    </div>
  );
}
