'use client';

import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Search } from 'lucide-react';
import { StarredBadge, VerdictIcon } from '@/components/ui/badges';
import type { RuleResultView } from '@/lib/api';
import { cn } from '@/lib/utils';

interface Props {
  rules: RuleResultView[];
  selectedKey: string | null;
  onSelect: (ruleKey: string) => void;
}

const FILTERS = [
  { value: 'all', label: '全部' },
  { value: 'fail', label: '不通过' },
  { value: 'warning', label: '待审' },
  { value: 'pass', label: '通过' },
] as const;

type FilterValue = (typeof FILTERS)[number]['value'];

/** 按规则域前缀分组的 8 域顺序（与 rules_40.json 一致） */
const DOMAIN_ORDER = ['说明书', '总图', '门端图', '侧板图', '前端图', '底架图', '顶板图', '商标图', '全局通用'];

/**
 * 中栏：40 项审核列表。顶部 48px 分段进度条 + 判定筛选；下方 8 域 Accordion。
 * 标 * 项显示「重点」警示标签（AC-13，is_starred 驱动）。点击项 → 右栏详情。
 */
export function RuleList({ rules, selectedKey, onSelect }: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<FilterValue>('all');
  const [query, setQuery] = useState('');

  const counts = useMemo(
    () => ({
      pass: rules.filter((r) => r.verdict === 'pass').length,
      fail: rules.filter((r) => r.verdict === 'fail').length,
      warning: rules.filter((r) => r.verdict === 'warning').length,
      skipped: rules.filter((r) => r.verdict === 'skipped').length,
      error: rules.filter((r) => r.verdict === 'error').length,
      pending: rules.filter((r) => r.verdict === 'pending' || r.status === 'running').length,
    }),
    [rules],
  );

  const domainStats = useMemo(() => {
    return DOMAIN_ORDER.map((name) => {
      const items = rules.filter((r) => r.domain === name);
      return {
        name,
        items,
        stats: {
          total: items.length,
          pass: items.filter((r) => r.verdict === 'pass').length,
          fail: items.filter((r) => r.verdict === 'fail').length,
          warning: items.filter((r) => r.verdict === 'warning' || r.verdict === 'pending').length,
        },
      };
    }).filter((g) => g.items.length > 0);
  }, [rules]);

  const toggle = (name: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  const matchesFilter = (r: RuleResultView) => {
    if (filter === 'all') return true;
    if (filter === 'warning') return r.verdict === 'warning' || r.verdict === 'pending';
    return r.verdict === filter;
  };
  const matchesQuery = (r: RuleResultView) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return (
      r.title.toLowerCase().includes(q) ||
      r.rule_key.toLowerCase().includes(q) ||
      r.domain.toLowerCase().includes(q)
    );
  };

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      {/* 顶部：分段进度条（48px）+ 计数 */}
      <div className="border-b border-line px-3 py-2.5">
        <div className="flex items-end justify-between">
          <span className="text-sm font-medium text-fg-2">审核进度</span>
          <span className="font-mono text-xs tabular-nums text-muted">
            终态 {40 - counts.pending}/40
          </span>
        </div>
        <SegmentedBar counts={counts} />
      </div>

      {/* 筛选 + 搜索 */}
      <div className="flex items-center gap-1.5 border-b border-line px-3 py-2">
        <div className="flex shrink-0 items-center gap-0.5">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              onClick={() => setFilter(f.value)}
              className={cn(
                'rounded-pill px-2 py-1 text-sm transition-colors duration-fast',
                filter === f.value ? 'bg-surface-warm text-fg' : 'text-muted hover:bg-surface-warm hover:text-fg-2',
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
        <div className="relative ml-auto w-32 shrink-0">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-meta" aria-hidden />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索规则…"
            className="h-7 w-full rounded-sm border border-line bg-bg pl-7 pr-2 text-sm placeholder:text-meta focus-visible:shadow-focus"
          />
        </div>
      </div>

      {/* 8 域 Accordion */}
      <div className="flex-1 overflow-y-auto pb-4">
        {domainStats.map((g) => {
          const isCollapsed = collapsed.has(g.name);
          const visible = g.items.filter((r) => matchesFilter(r) && matchesQuery(r));
          if (visible.length === 0 && !isCollapsed) return null;
          return (
            <div key={g.name} className="border-b border-line-soft">
              <button
                onClick={() => toggle(g.name)}
                className="flex w-full items-center gap-2 px-3 py-2 text-left transition-colors duration-fast hover:bg-surface-warm"
              >
                {isCollapsed ? (
                  <ChevronRight className="h-4 w-4 shrink-0 text-meta" aria-hidden />
                ) : (
                  <ChevronDown className="h-4 w-4 shrink-0 text-meta" aria-hidden />
                )}
                <span className="flex-1 text-base font-medium text-fg">{g.name}</span>
                {g.stats && <DomainCounts stats={g.stats} />}
              </button>
              {!isCollapsed && (
                <ul>
                  {visible.map((r) => {
                    const selected = r.rule_key === selectedKey;
                    return (
                      <li key={r.rule_key}>
                        <button
                          onClick={() => onSelect(r.rule_key)}
                          className={cn(
                            'flex w-full items-start gap-2 px-3 py-2 pl-9 text-left transition-colors duration-fast',
                            selected ? 'bg-surface-warm' : 'hover:bg-surface-warm',
                          )}
                        >
                          <span className="mt-0.5">
                            <VerdictIcon verdict={r.verdict} status={r.status} />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span
                              className={cn(
                                'block truncate text-sm leading-snug',
                                selected ? 'text-fg' : 'text-fg-2',
                              )}
                              title={r.title}
                            >
                              {r.title}
                            </span>
                            <span className="mt-0.5 flex items-center gap-1.5">
                              <span className="font-mono text-xs text-meta">{r.rule_key}</span>
                              {r.is_starred && <StarredBadge />}
                            </span>
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
        {rules.length === 0 && (
          <div className="px-3 py-10 text-center text-sm text-muted">暂无审核项</div>
        )}
      </div>
    </div>
  );
}

/** 分段进度条：绿/红/琥珀/灰按比例，亮档填充（非文本）；计数用 mono 等宽 */
function SegmentedBar({ counts }: { counts: Record<string, number> }) {
  const total = counts.pass + counts.fail + counts.warning + counts.skipped + counts.error + counts.pending || 1;
  const seg = (n: number, cls: string) =>
    n > 0 ? <div className={cn('h-full transition-all duration-slow', cls)} style={{ width: `${(n / total) * 100}%` }} /> : null;
  return (
    <div className="mt-1.5">
      <div className="flex h-2 w-full overflow-hidden rounded-pill bg-[var(--muted-bg)]" role="img" aria-label={`通过 ${counts.pass} 项，不通过 ${counts.fail} 项，待审 ${counts.warning + counts.pending} 项`}>
        {seg(counts.pass, 'bg-success-strong')}
        {seg(counts.fail, 'bg-danger')}
        {seg(counts.error, 'bg-danger opacity-70')}
        {seg(counts.warning, 'bg-warn-strong')}
        {seg(counts.skipped, 'bg-meta')}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1">
        <Count label="通过" n={counts.pass} color="text-success" />
        <Count label="不通过" n={counts.fail} color="text-danger" />
        <Count label="待审" n={counts.warning + counts.pending} color="text-warn" />
        <Count label="不适用" n={counts.skipped} color="text-muted" />
      </div>
    </div>
  );
}

function Count({ label, n, color }: { label: string; n: number; color: string }) {
  return (
    <span className="flex items-center gap-1 font-mono text-xs tabular-nums">
      <span className={cn('font-medium', color)}>{n}</span>
      <span className="text-muted">{label}</span>
    </span>
  );
}

/** 分组行右侧迷你计数胶囊 */
function DomainCounts({ stats }: { stats: { total: number; pass: number; fail: number; warning: number } }) {
  return (
    <span className="flex shrink-0 items-center gap-1 font-mono text-xs tabular-nums">
      {stats.fail > 0 && <span className="font-medium text-danger">{stats.fail}</span>}
      {stats.warning > 0 && <span className="font-medium text-warn">{stats.warning}</span>}
      <span className="text-meta">
        {stats.pass}/{stats.total}
      </span>
    </span>
  );
}
