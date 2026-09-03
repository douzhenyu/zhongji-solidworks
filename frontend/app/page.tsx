'use client';

import { useCallback, useEffect, useState } from 'react';
import { api, USE_MOCK, type ProjectView } from '@/lib/api';
import { AppShell } from '@/components/app-shell';
import { CreateTaskDrawer } from '@/components/create-task/create-task-drawer';
import { DashboardHeader } from '@/components/dashboard/dashboard-header';
import { TaskTable } from '@/components/dashboard/task-table';
import { EmptyState } from '@/components/dashboard/empty-state';
import { AlertCircle, Loader2 } from 'lucide-react';

export default function DashboardPage() {
  const [projects, setProjects] = useState<ProjectView[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    setProjects(null);
    try {
      const { items } = await api.listProjects(1, 50);
      setProjects(items);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载失败');
      setProjects([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const deleteProject = async (project: ProjectView) => {
    if (!window.confirm(`确定删除任务“${project.name}”吗？\n原始图纸文件不会被删除。`)) return;
    try {
      await api.deleteProject(project.id);
      setProjects((current) => current?.filter((item) => item.id !== project.id) ?? []);
    } catch (e) {
      window.alert(`删除失败：${e instanceof Error ? e.message : '未知错误'}`);
    }
  };

  const running = projects?.filter((p) => p.status === 'running' || p.status === 'aggregating').length ?? 0;
  const completed = projects?.filter((p) => p.status === 'completed').length ?? 0;

  return (
    <AppShell>
      <DashboardHeader
        running={running}
        completed={completed}
        total={projects?.length ?? 0}
        onCreate={() => setDrawerOpen(true)}
      />

      <main className="flex-1 overflow-y-auto px-6 pb-10">
        {error && (
          <div className="mb-4 flex items-center gap-2 rounded-md border border-line bg-danger-bg px-4 py-3 text-sm text-danger">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden />
            <span className="flex-1">
              无法连接审图服务{USE_MOCK ? '（mock 模式）' : ''}：{error}
            </span>
            <button className="font-medium underline underline-offset-2" onClick={() => void load()}>
              重试
            </button>
          </div>
        )}

        {projects === null && !error && (
          <div className="flex h-64 flex-col items-center justify-center gap-3 text-muted">
            <Loader2 className="h-6 w-6 icon-spin" aria-hidden />
            <span className="text-sm">正在加载任务列表…</span>
          </div>
        )}

        {projects !== null && projects.length === 0 && !error && (
          <EmptyState onCreate={() => setDrawerOpen(true)} />
        )}

        {projects !== null && projects.length > 0 && (
          <TaskTable projects={projects} onDelete={(project) => void deleteProject(project)} />
        )}
      </main>

      <CreateTaskDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onCreated={() => void load()}
      />
    </AppShell>
  );
}
