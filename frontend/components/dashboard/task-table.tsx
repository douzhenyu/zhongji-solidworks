'use client';

import { FileText, FolderOpen, Trash2 } from 'lucide-react';
import { TaskStatusBadge } from '@/components/ui/badges';
import { Button } from '@/components/ui/button';
import type { ProjectView } from '@/lib/api';
import { formatBytes, formatDateTime } from '@/lib/utils';

interface Props {
  projects: ProjectView[];
  onDelete: (project: ProjectView) => void;
}

const KIND_LABEL: Record<string, string> = {
  api_json: '结构JSON',
  spatial: '空间JSON',
  pdf: '图纸PDF',
  docx: '说明书',
  trademark: '商标图',
};

/**
 * 最近任务表格（行含文件摘要 + 状态徽章 + 分段进度条）。行点击进入审图详情。
 * <768px 降级为卡片列表（桌面表格仍展示，宽度自适应）。
 */
export function TaskTable({ projects, onDelete }: Props) {
  return (
    <div className="overflow-hidden rounded-md border border-line bg-surface shadow-ring">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-line text-xs font-medium uppercase tracking-wide text-meta">
            <th className="px-4 py-2.5">任务名称</th>
            <th className="hidden px-4 py-2.5 lg:table-cell">文件</th>
            <th className="px-4 py-2.5">状态</th>
            <th className="hidden px-4 py-2.5 md:table-cell">创建时间</th>
            <th className="px-4 py-2.5 text-right">操作</th>
          </tr>
        </thead>
        <tbody>
          {projects.map((p) => (
            <tr
              key={p.id}
              className="group cursor-pointer border-b border-line-soft last:border-b-0 transition-colors duration-fast ease-standard hover:bg-surface-warm"
              onClick={() => {
                window.location.href = `/projects/${p.id}`;
              }}
            >
              <td className="px-4 py-3">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 shrink-0 text-meta" aria-hidden />
                  <div className="min-w-0">
                    <div className="truncate text-base font-medium text-fg group-hover:text-accent">{p.name}</div>
                    <div className="mt-0.5 text-xs text-meta">
                      {p.files?.length ?? 0} 个文件
                      {p.finished_at ? ` · ${formatDateTime(p.finished_at)}` : ''}
                    </div>
                  </div>
                </div>
              </td>
              <td className="hidden px-4 py-3 lg:table-cell">
                <FileChips files={p.files ?? []} />
              </td>
              <td className="px-4 py-3">
                <TaskStatusBadge status={p.status} />
              </td>
              <td className="hidden px-4 py-3 text-sm text-muted md:table-cell">{formatDateTime(p.created_at)}</td>
              <td className="px-4 py-3">
                <div className="flex items-center justify-end gap-1">
                  <span className="text-sm text-accent opacity-0 transition-opacity duration-fast group-hover:opacity-100">
                    查看
                  </span>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="text-meta hover:bg-danger-bg hover:text-danger"
                    disabled={p.status === 'running' || p.status === 'aggregating'}
                    title={p.status === 'running' || p.status === 'aggregating' ? '任务执行中，不能删除' : '删除任务'}
                    aria-label={`删除任务 ${p.name}`}
                    onClick={(event) => {
                      event.stopPropagation();
                      onDelete(p);
                    }}
                  >
                    <Trash2 className="h-4 w-4" aria-hidden />
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {projects.length === 0 && (
        <div className="hidden px-4 py-8 text-center text-sm text-muted">暂无任务</div>
      )}
    </div>
  );
}

function FileChips({ files }: { files: ProjectView['files'] }) {
  const kinds = new Set(files.map((f) => f.kind));
  const totalBytes = files.reduce((acc, f) => acc + (f.size_bytes ?? 0), 0);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {[...kinds].map((k) => (
        <span
          key={k}
          className="inline-flex items-center gap-1 rounded-sm bg-surface-warm px-1.5 py-0.5 text-xs text-fg-2"
        >
          <FolderOpen className="h-3 w-3 text-meta" aria-hidden />
          {KIND_LABEL[k] ?? k}
        </span>
      ))}
      <span className="text-xs text-meta">{formatBytes(totalBytes)}</span>
    </div>
  );
}
