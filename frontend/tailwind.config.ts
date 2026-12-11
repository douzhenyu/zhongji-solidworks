import type { Config } from 'tailwindcss';

/**
 * Tailwind 语义层 —— 全部映射到 globals.css :root 中的 Design Token CSS 变量。
 * 禁止在组件中写裸色值；唯一例外 var(--*) 本身。
 * Token 来源：.workbuddy/research/design-tokens.json v1.1.0（浅色优先）。
 */
const config: Config = {
  content: [
    './app/**/*.{ts,tsx}',
    './components/**/*.{ts,tsx}',
    './lib/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        surface: 'var(--surface)',
        'surface-elevated': 'var(--surface-elevated)',
        'surface-warm': 'var(--surface-warm)',
        fg: 'var(--fg)',
        'fg-2': 'var(--fg-2)',
        muted: 'var(--muted)',
        meta: 'var(--meta)',
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          active: 'var(--accent-active)',
          on: 'var(--accent-on)',
        },
        'accent-bg': 'var(--accent-bg)',
        'accent-bg-soft': 'var(--accent-bg-soft)',
        line: 'var(--border)', // 边框
        'line-soft': 'var(--border-soft)',
        success: 'var(--success)',
        'success-strong': 'var(--success-strong)',
        'success-bg': 'var(--success-bg)',
        warn: 'var(--warn)',
        'warn-strong': 'var(--warn-strong)',
        'warn-bg': 'var(--warn-bg)',
        danger: 'var(--danger)',
        'danger-bg': 'var(--danger-bg)',
        info: 'var(--info)',
      },
      fontFamily: {
        sans: ['var(--font-body)'],
        mono: ['var(--font-mono)'],
      },
      fontSize: {
        xs: ['0.75rem', { lineHeight: '1rem', letterSpacing: '0.01em' }],
        sm: ['0.8125rem', { lineHeight: '1.125rem' }],
        base: ['0.875rem', { lineHeight: '1.25rem' }],
        md: ['0.9375rem', { lineHeight: '1.375rem' }],
        lg: ['1rem', { lineHeight: '1.5rem', letterSpacing: '-0.01em' }],
        xl: ['1.125rem', { lineHeight: '1.625rem', letterSpacing: '-0.01em' }],
        '2xl': ['1.25rem', { lineHeight: '1.75rem', letterSpacing: '-0.015em' }],
        '3xl': ['1.5rem', { lineHeight: '2rem', letterSpacing: '-0.02em' }],
      },
      borderRadius: {
        sm: '6px',
        md: '8px',
        lg: '12px',
        pill: '9999px',
      },
      boxShadow: {
        ring: 'var(--elev-ring)',
        raised: 'var(--elev-raised)',
        focus: 'var(--focus-ring)',
      },
      spacing: {
        nav: 'var(--sidebar-width)',
        'panel-mid': 'var(--panel-middle)',
        'panel-right': 'var(--panel-right)',
      },
      transitionDuration: {
        fast: '150ms',
        DEFAULT: '200ms',
        slow: '300ms',
      },
      transitionTimingFunction: {
        standard: 'cubic-bezier(0.2, 0, 0, 1)',
      },
    },
  },
  plugins: [],
};

export default config;
