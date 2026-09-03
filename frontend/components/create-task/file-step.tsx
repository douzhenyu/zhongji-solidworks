'use client';

import { useRef } from 'react';
import { FileUp, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { ProjectFileInput } from '@/lib/api';
import { cn } from '@/lib/utils';

export type DraftFile = ProjectFileInput & { key: string };

const KINDS: Array<{ value: DraftFile['kind']; label: string; hint: string }> = [
  { value: 'pdf', label: '图纸PDF', hint: '*_api.pdf' },
  { value: 'api_json', label: '结构JSON', hint: '*_api.json' },
  { value: 'spatial', label: '空间JSON', hint: '*_spatial.json' },
  { value: 'docx', label: '说明书', hint: 'CIMC20-21A.docx' },
  { value: 'trademark', label: '商标图', hint: '商标 PDF' },
];

/** 根据文件名猜测文件类型 */
function guessKind(name: string): DraftFile['kind'] {
  const n = name.toLowerCase();
  if (n.endsWith('.docx')) return 'docx';
  if (n.includes('商标') || n.includes('26a') || n.includes('cimc20gp')) return 'trademark';
  if (n.endsWith('.pdf')) return 'pdf';
  if (n.includes('_spatial')) return 'spatial';
  if (n.endsWith('.json')) return 'api_json';
  return 'pdf';
}

let keySeq = 0;

/**
 * 步骤一：选择文件。后端按本地路径引用（只读，不拷贝），浏览器无法取绝对路径，
 * 故文件选择器回填文件名，路径可手动补全；同时支持手动添加路径行。
 */
export function FileStep({ files, onChange }: { files: DraftFile[]; onChange: (f: DraftFile[]) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);

  const addPicked = (names: string[]) => {
    const next = names.map((n) => ({ key: `f-${keySeq++}`, kind: guessKind(n), path: n }));
    onChange([...files, ...next]);
  };

  const update = (key: string, patch: Partial<DraftFile>) => {
    onChange(files.map((f) => (f.key === key ? { ...f, ...patch } : f)));
  };

  const remove = (key: string) => onChange(files.filter((f) => f.key !== key));

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-medium text-fg">选择图纸文件</h3>
        <p className="mt-0.5 text-sm text-muted">
          至少 1 个文件。建议上传说明书 DOCX + 装配三件套（图纸 PDF / 结构 JSON / 空间 JSON）+ 商标图 PDF。
        </p>
      </div>

      <input
        ref={inputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => {
          const names = Array.from(e.target.files ?? []).map((f) => f.name);
          if (names.length) addPicked(names);
          e.target.value = '';
        }}
      />

      <button
        onClick={() => inputRef.current?.click()}
        className="flex w-full flex-col items-center justify-center gap-2 rounded-md border border-dashed border-line bg-bg px-4 py-8 text-center transition-colors duration-fast hover:border-accent hover:bg-surface"
      >
        <FileUp className="h-6 w-6 text-meta" aria-hidden />
        <span className="text-sm font-medium text-fg-2">选择本地文件</span>
        <span className="text-xs text-meta">支持 docx / pdf / json（*.api.json / *_spatial.json）</span>
      </button>

      {files.length > 0 && (
        <ul className="space-y-2">
          {files.map((f) => (
            <li key={f.key} className="rounded-md border border-line bg-surface p-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <span className="truncate font-mono text-sm text-fg">{f.path || '（未命名）'}</span>
                  <span className="shrink-0 rounded-sm bg-surface-warm px-1.5 py-0.5 text-xs text-muted">
                    {KINDS.find((k) => k.value === f.kind)?.label}
                  </span>
                </div>
                <button
                  onClick={() => remove(f.key)}
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm text-meta transition-colors duration-fast hover:bg-danger-bg hover:text-danger"
                  aria-label={`移除 ${f.path}`}
                >
                  <Trash2 className="h-4 w-4" aria-hidden />
                </button>
              </div>
              <div className="mt-2 flex items-center gap-2">
                <select
                  value={f.kind}
                  onChange={(e) => update(f.key, { kind: e.target.value as DraftFile['kind'] })}
                  className="h-8 rounded-sm border border-line bg-surface px-2 text-sm text-fg focus-visible:shadow-focus"
                  aria-label="文件类型"
                >
                  {KINDS.map((k) => (
                    <option key={k.value} value={k.value}>
                      {k.label}
                    </option>
                  ))}
                </select>
                <Input
                  value={f.path}
                  onChange={(e) => update(f.key, { path: e.target.value })}
                  placeholder="/Users/dou/work/api_json/000A22G1G_总装配_21A-00_api.pdf"
                  className="h-8 flex-1 font-mono text-sm"
                  aria-label="本地绝对路径"
                />
              </div>
            </li>
          ))}
        </ul>
      )}

      <Button variant="outline" size="sm" onClick={() => onChange([...files, { key: `f-${keySeq++}`, kind: 'pdf', path: '' }])}>
        <Plus className="h-4 w-4" aria-hidden />
        手动添加文件路径
      </Button>

      {files.length > 0 && files.some((f) => !f.path.trim()) && (
        <p className={cn('text-sm text-warn')}>存在未填路径的文件，请补全本地绝对路径后再继续。</p>
      )}
    </div>
  );
}
