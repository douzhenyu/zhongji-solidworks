'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { FileSearch, LayoutDashboard } from 'lucide-react';
import { cn } from '@/lib/utils';

/**
 * 全局左侧图标导航（56px，Icon-only）。MVP 仅仪表盘一个入口。
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isDashboard = pathname === '/';

  return (
    <div className="flex h-dvh overflow-hidden">
      <nav className="flex w-nav shrink-0 flex-col items-center gap-1 border-r border-line bg-surface py-3">
        <div className="mb-4 flex h-8 w-8 items-center justify-center rounded-md bg-accent text-accent-on" title="中集智能审图">
          <FileSearch className="h-[18px] w-[18px]" aria-hidden />
        </div>
        <Link
          href="/"
          title="仪表盘"
          aria-current={isDashboard ? 'page' : undefined}
          className={cn(
            'flex h-9 w-9 items-center justify-center rounded-sm transition-colors duration-fast ease-standard',
            isDashboard ? 'bg-surface-warm text-accent' : 'text-muted hover:bg-surface-warm hover:text-fg-2',
          )}
        >
          <LayoutDashboard className="h-5 w-5" aria-hidden />
        </Link>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">{children}</div>
    </div>
  );
}
