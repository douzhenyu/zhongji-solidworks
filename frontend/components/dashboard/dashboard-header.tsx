'use client';

import { Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';

interface Props {
  running: number;
  completed: number;
  total: number;
  onCreate: () => void;
}

/**
 * 仪表盘头部：标题 + 数据条（非三卡套路，用分隔线做密度条）+ 新建入口。
 */
export function DashboardHeader({ running, completed, total, onCreate }: Props) {
  return (
    <header className="flex items-center justify-between border-b border-line bg-surface px-6 py-4">
      <div className="flex items-baseline gap-6">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-fg">审图任务</h1>
          <p className="mt-0.5 text-sm text-muted">40 条规则 × 8 域自动审核，附证据原文与图纸定位</p>
        </div>
        <div className="hidden items-center gap-6 md:flex">
          <Stat label="全部任务" value={total} />
          <div className="h-6 w-px bg-line" aria-hidden />
          <Stat label="审核中" value={running} />
          <div className="h-6 w-px bg-line" aria-hidden />
          <Stat label="已完成" value={completed} />
        </div>
      </div>
      <Button variant="primary" onClick={onCreate}>
        <Plus className="h-4 w-4" aria-hidden />
        新建审图
      </Button>
    </header>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <span className="font-mono text-2xl font-semibold tabular-nums tracking-tight text-fg">{value}</span>
      <span className="text-sm text-muted">{label}</span>
    </div>
  );
}
