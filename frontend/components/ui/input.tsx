import { forwardRef } from 'react';
import { cn } from '@/lib/utils';

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return (
      <input
        ref={ref}
        className={cn(
          'h-9 w-full rounded-sm border border-line bg-surface px-3 text-base text-fg',
          'placeholder:text-meta',
          'transition-colors duration-fast ease-standard',
          'hover:border-meta focus:border-accent focus-visible:shadow-focus',
          'disabled:cursor-not-allowed disabled:bg-surface-warm disabled:opacity-60',
          className,
        )}
        {...props}
      />
    );
  },
);

export const Textarea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...props }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(
          'w-full rounded-sm border border-line bg-surface px-3 py-2 text-base text-fg',
          'placeholder:text-meta',
          'transition-colors duration-fast ease-standard',
          'hover:border-meta focus:border-accent focus-visible:shadow-focus',
          'disabled:cursor-not-allowed disabled:bg-surface-warm disabled:opacity-60',
          'min-h-[88px] resize-y',
          className,
        )}
        {...props}
      />
    );
  },
);
