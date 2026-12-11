import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: {
    default: '中集智能审图',
    template: '%s | 中集智能审图',
  },
  description:
    '中集集装箱设计文件智能审核：40 条审图规则逐条自动判定，附证据原文与 PDF 定位高亮。',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
