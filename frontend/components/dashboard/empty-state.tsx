'use client';

import { ClipboardCheck, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';

interface Props {
  onCreate: () => void;
}

/**
 * 空状态引导（无任务时）：说明价值 + 明确下一步动作。
 */
export function EmptyState({ onCreate }: Props) {
  return (
    <div className="flex flex-col items-center justify-center gap-5 rounded-md border border-dashed border-line bg-surface px-6 py-16 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-md bg-surface-warm text-muted">
        <ClipboardCheck className="h-6 w-6" aria-hidden />
      </div>
      <div className="max-w-sm">
        <h2 className="text-lg font-semibold text-fg">还没有审图任务</h2>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">
          上传说明书 DOCX、6 套装配三件套与商标图，系统按 40 条规则逐条审核，
          不通过项附证据原文并定位到图纸位置。
        </p>
      </div>
      <Button variant="primary" onClick={onCreate}>
        <Plus className="h-4 w-4" aria-hidden />
        新建第一个审图任务
      </Button>
    </div>
  );
}
