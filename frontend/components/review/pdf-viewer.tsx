'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Maximize2,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import type { EvidenceAnchor, ProjectFileView } from '@/lib/api';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';

/* pdfjs-dist 4.x 类型导出面不稳定，用结构化接口承接（鸭子类型，运行时不依赖） */
interface PdfViewport {
  width: number;
  height: number;
  convertToViewportRectangle(rect: number[]): number[];
}
interface PdfPage {
  getViewport(opts: { scale: number }): PdfViewport;
  render(opts: {
    canvasContext: CanvasRenderingContext2D;
    viewport: PdfViewport;
    canvas: HTMLCanvasElement;
  }): { promise: Promise<void> };
}
interface PdfDoc {
  numPages: number;
  getPage(n: number): Promise<PdfPage>;
  destroy(): Promise<void>;
}

export interface PdfTarget {
  fileId: string;
  page: number;
  rect: EvidenceAnchor['rect'];
  label: string;
  evidenceIndex: number;
}

interface Props {
  files: ProjectFileView[];
  defaultFileId: string;
  target: PdfTarget | null;
  onTargetConsumed: () => void;
  onBadgeClick: (evidenceIndex: number) => void;
}

type Phase = 'enter' | 'active' | 'fade' | 'anchor';
interface Highlight {
  id: number;
  left: number;
  top: number;
  width: number;
  height: number;
  label: string;
  evidenceIndex: number;
  phase: Phase;
  pulse?: boolean;
}

let seq = 0;

/**
 * 左栏 PDF 渲染器（pdfjs-dist 4.6.82）：
 * - 多 PDF 标签切换 / 页码导航 / 缩放 / 适应宽度
 * - 证据锚点：切换文件 → 跳页 → 琥珀矩形高亮（150ms 入场，2.5s 淡出留 dotted 锚点，首帧脉冲）
 * - 多证据数字角标（点击回切右栏对应证据）
 * rect 语义：PDF 用户空间坐标（原点左下），经 page.getViewport 换算为 CSS 像素。
 */
export function PdfViewer({ files, defaultFileId, target, onTargetConsumed, onBadgeClick }: Props) {
  const pdfFiles = useMemo(() => files.filter((f) => f.kind === 'pdf' || f.kind === 'trademark' || f.kind === 'docx'), [files]);
  const [fileId, setFileId] = useState(defaultFileId || pdfFiles[0]?.id || '');
  const [doc, setDoc] = useState<PdfDoc | null>(null);
  const [pageNum, setPageNum] = useState(1);
  const [numPages, setNumPages] = useState(0);
  const [scale, setScale] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [highlights, setHighlights] = useState<Highlight[]>([]);
  const [pageSize, setPageSize] = useState({ w: 0, h: 0 });

  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const viewportRef = useRef<PdfViewport | null>(null);
  const timeoutsRef = useRef<ReturnType<typeof setTimeout>[]>([]);
  const pulseDoneRef = useRef(false);
  const pendingRef = useRef<Omit<PdfTarget, 'fileId'> | null>(null);

  /* ---------- 加载文档 ---------- */
  useEffect(() => {
    let cancelled = false;
    let loaded: PdfDoc | null = null;
    setDoc(null);
    setLoading(true);
    setError(null);
    // 有待处理证据跳转时直接落到目标页（跨文件跳页：pendingRef.page 优先于默认第 1 页）
    setPageNum(pendingRef.current?.page ?? 1);
    setHighlights([]);
    viewportRef.current = null;

    (async () => {
      try {
        const pdfjs = await import('pdfjs-dist');
        pdfjs.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs';
        const res = await fetch(api.fileUrl(fileId));
        if (!res.ok) throw new Error(`文档加载失败（HTTP ${res.status}）`);
        const buf = await res.arrayBuffer();
        // pdfjs-dist 实际返回 PDFDocumentProxy；结构性接口经双重断言承接（鸭子类型）
        loaded = (await pdfjs.getDocument({ data: buf }).promise) as unknown as PdfDoc;
        if (cancelled) return;
        setDoc(loaded);
        setNumPages(loaded.numPages);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : '文档加载失败');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
      void loaded?.destroy();
    };
  }, [fileId]);

  /* ---------- 渲染当前页并缓存视口换算器 ---------- */
  useEffect(() => {
    if (!doc) return;
    let cancelled = false;
    // 翻页/缩放后旧页高亮锚点失效，一律清空（证据跳转的高亮在渲染完成后重新挂载）
    setHighlights([]);
    (async () => {
      try {
        const page = await doc.getPage(pageNum);
        const viewport = page.getViewport({ scale });
        viewportRef.current = viewport;
        const dpr = window.devicePixelRatio || 1;
        const canvas = canvasRef.current;
        if (!canvas) return;
        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        await page.render({ canvasContext: ctx, viewport, canvas }).promise;
        if (!cancelled) setPageSize({ w: viewport.width, h: viewport.height });
        if (!cancelled && pendingRef.current) {
          const p = pendingRef.current;
          pendingRef.current = null;
          addHighlight(p);
        }
      } catch {
        /* 页面切换竞态：忽略 */
      }
    })();
    return () => {
      cancelled = true;
    };
    // addHighlight 为稳定引用（useCallback []），此处仅为等待渲染完成后补挂待处理高亮
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc, pageNum, scale]);

  /* ---------- 卸载清理定时器 ---------- */
  useEffect(() => {
    const timers = timeoutsRef.current;
    return () => timers.forEach(clearTimeout);
  }, []);

  /* ---------- 外部证据锚点 ---------- */
  useEffect(() => {
    if (!target) return;
    const { fileId: tf, page, rect, label, evidenceIndex } = target;
    const fileChanged = !!tf && tf !== fileId;
    const pageChanged = page !== pageNum;
    if (fileChanged || pageChanged) {
      // 跨文件 / 跨页：先落 pendingRef，待目标页渲染完成后由渲染 effect 补挂高亮
      // （不能用当前页 viewport 换算目标页 rect，否则高亮错位）
      pendingRef.current = { page, rect, label, evidenceIndex };
      if (fileChanged) setFileId(tf);
      else setPageNum(page);
    } else {
      addHighlight({ page, rect, label, evidenceIndex });
    }
    onTargetConsumed();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);

  /** 将 PDF 用户空间矩形换算为 CSS 像素并加入高亮层（含时序动画） */
  const addHighlight = useCallback((h: Omit<PdfTarget, 'fileId'>) => {
    const vp = viewportRef.current;
    const rect = h.rect;
    if (!vp || !rect) return;
    const x = rect.x ?? 0;
    const y = rect.y ?? 0;
    const w = rect.w ?? 0;
    const ht = rect.h ?? 0;
    const [rx1, ry1, rx2, ry2] = vp.convertToViewportRectangle([x, y, x + w, y + ht]);
    // pdfjs 角点顺序不保证（y 轴翻转场景可能交换），归一化后再定位
    const id = ++seq;
    const hl: Highlight = {
      id,
      left: Math.min(rx1, rx2),
      top: Math.min(ry1, ry2),
      width: Math.max(Math.abs(rx2 - rx1), 8),
      height: Math.max(Math.abs(ry2 - ry1), 8),
      label: h.label,
      evidenceIndex: h.evidenceIndex,
      phase: 'enter',
    };
    // 同组证据的旧锚点清除，新高亮入场
    setHighlights((prev) => [
      ...prev.filter((p) => !(p.evidenceIndex === h.evidenceIndex && p.phase === 'anchor')),
      hl,
    ]);
    const wrap = wrapRef.current;
    const page = canvasRef.current?.parentElement;
    if (wrap && page) {
      wrap.scrollTo({
        top: Math.max(0, page.offsetTop + hl.top - wrap.clientHeight / 3),
        left: Math.max(0, page.offsetLeft + hl.left - wrap.clientWidth / 3),
        behavior: 'smooth',
      });
    }
    timeoutsRef.current.push(
      setTimeout(() => setPhase(id, 'active'), 30),
      setTimeout(() => setPhase(id, 'fade'), 2500),
      setTimeout(() => setPhase(id, 'anchor'), 2900),
    );
    if (!pulseDoneRef.current) {
      pulseDoneRef.current = true;
      setTimeout(() => {
        setHighlights((prev) => prev.map((p) => (p.id === id ? { ...p, pulse: true } : p)));
      }, 40);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setPhase = (id: number, phase: Phase) => {
    setHighlights((prev) => prev.map((p) => (p.id === id ? { ...p, phase } : p)));
  };

  /* ---------- 缩放 ---------- */
  const zoom = (delta: number) => setScale((s) => Math.min(3, Math.max(0.3, Number((s + delta).toFixed(2)))));
  const fitWidth = () => {
    const wrap = wrapRef.current;
    if (!wrap || !doc) return;
    void doc.getPage(pageNum).then((p) => {
      const vp = p.getViewport({ scale: 1 });
      const next = Math.max(0.3, (wrap.clientWidth - 48) / vp.width);
      setScale(Number(next.toFixed(2)));
    });
  };

  return (
    <div className="flex h-full min-w-0 flex-col bg-bg">
      {/* 文件切换 */}
      <div className="flex min-w-0 items-center gap-1 overflow-x-auto border-b border-line bg-surface px-3 py-2">
        {pdfFiles.map((f) => (
          <button
            key={f.id}
            onClick={() => setFileId(f.id)}
            className={cn(
              'flex shrink-0 items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-sm transition-colors duration-fast',
              f.id === fileId ? 'border-accent bg-accent-bg-soft text-accent' : 'border-transparent text-muted hover:bg-surface-warm hover:text-fg-2',
            )}
          >
            <FileText className="h-3.5 w-3.5" aria-hidden />
            <span className="max-w-[150px] truncate">{f.kind === 'docx' ? '说明书' : f.path.split('/').pop()}</span>
          </button>
        ))}
      </div>

      {/* 页面工具栏 */}
      <div className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-surface px-5">
        <IconBtn label="上一页" disabled={pageNum <= 1} onClick={() => setPageNum((p) => Math.max(1, p - 1))}>
          <ChevronLeft className="h-5 w-5" aria-hidden />
        </IconBtn>
        <span className="flex h-9 min-w-[76px] items-center justify-center gap-1 whitespace-nowrap rounded-md border border-line bg-surface px-2 font-mono text-sm text-fg-2 shadow-ring">
          <input
            className="h-7 w-9 bg-transparent text-center text-sm"
            value={pageNum}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (v >= 1 && v <= numPages) setPageNum(v);
            }}
            aria-label="页码"
          />
          <span className="text-meta">/ {numPages}</span>
        </span>
        <IconBtn label="下一页" disabled={pageNum >= numPages} onClick={() => setPageNum((p) => Math.min(numPages, p + 1))}>
          <ChevronRight className="h-5 w-5" aria-hidden />
        </IconBtn>
        <div className="mx-2 h-8 w-px bg-line" aria-hidden />
        <IconBtn label="缩小" onClick={() => zoom(-0.1)}>
          <ZoomOut className="h-4 w-4" aria-hidden />
        </IconBtn>
        <span className="w-12 text-center font-mono text-sm text-fg-2">{Math.round(scale * 100)}%</span>
        <IconBtn label="放大" onClick={() => zoom(0.1)}>
          <ZoomIn className="h-4 w-4" aria-hidden />
        </IconBtn>
        <IconBtn label="适应宽度" onClick={fitWidth}>
          <Maximize2 className="h-4 w-4" aria-hidden />
        </IconBtn>
      </div>

      {/* 画布区 */}
      <div ref={wrapRef} className="relative flex-1 overflow-auto bg-surface-warm p-6">
        {loading && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-muted">
            <Loader2 className="h-6 w-6 icon-spin" aria-hidden />
            <span className="text-sm">正在加载文档…</span>
          </div>
        )}
        {error && <div className="absolute inset-0 flex items-center justify-center text-sm text-danger">{error}</div>}
        {pdfFiles.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-muted">该项目暂无可预览文档</div>
        )}
        <div
          className={cn('relative mx-auto w-fit shadow-ring', !loading && !error ? 'visible' : 'invisible')}
          style={{ width: pageSize.w || undefined }}
        >
          <canvas ref={canvasRef} className="bg-white" />
          {highlights.map((h) => (
            <button
              key={h.id}
              type="button"
              onClick={() => onBadgeClick(h.evidenceIndex)}
              className={cn(
                h.phase === 'anchor' ? 'ev-anchor' : 'ev-rect',
                h.phase === 'enter' && 'ev-rect--enter',
                h.phase === 'active' && 'ev-rect--active',
                h.phase === 'fade' && 'ev-rect--fade',
                h.pulse && h.phase !== 'anchor' && 'ev-pulse',
              )}
              style={{ left: h.left, top: h.top, width: h.width, height: h.height }}
              aria-label={h.label}
              title={h.label}
            >
              <span className="ev-badge">{h.evidenceIndex + 1}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function IconBtn({
  children,
  label,
  onClick,
  disabled,
}: {
  children: React.ReactNode;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className="flex h-9 w-9 items-center justify-center rounded-sm text-fg-2 transition-colors duration-fast hover:bg-surface-warm disabled:opacity-40"
    >
      {children}
    </button>
  );
}
