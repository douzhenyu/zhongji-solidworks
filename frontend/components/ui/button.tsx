'use client';

import { forwardRef } from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';

type Variant = 'primary' | 'outline' | 'ghost' | 'danger';
type Size = 'sm' | 'md' | 'icon';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
}

const variantCls: Record<Variant, string> = {
  primary:
    'bg-accent text-accent-on hover:bg-accent-hover active:bg-accent-active disabled:bg-accent disabled:opacity-50',
  outline:
    'bg-surface text-fg-2 border border-line hover:bg-surface-warm active:bg-surface-warm disabled:opacity-50',
  ghost: 'bg-transparent text-fg-2 hover:bg-surface-warm active:bg-surface-warm disabled:opacity-50',
  danger: 'bg-danger text-white hover:opacity-90 active:opacity-80 disabled:opacity-50',
};

const sizeCls: Record<Size, string> = {
  sm: 'h-8 px-3 text-sm gap-1.5',
  md: 'h-9 px-4 text-base gap-2',
  icon: 'h-8 w-8 justify-center',
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant = 'outline', size = 'md', loading = false, disabled, children, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        'inline-flex items-center rounded-sm font-medium',
        'transition-colors duration-fast ease-standard',
        'focus-visible:shadow-focus disabled:cursor-not-allowed',
        'select-none whitespace-nowrap',
        variantCls[variant],
        sizeCls[size],
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 icon-spin" aria-hidden />}
      {children}
    </button>
  );
});
