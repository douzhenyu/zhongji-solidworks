'use client';

import { Input } from '@/components/ui/input';
import type { DraftFile } from '@/components/create-task/file-step';
import type { CustomerDraft } from '@/components/create-task/inputs-step';

const KIND_LABEL: Record<string, string> = {
  pdf: '图纸PDF',
  api_json: '结构JSON',
  spatial: '空间JSON',
  docx: '说明书',
  trademark: '商标图',
};

/**
 * 步骤三：确认提交（任务名 + 文件清单 + 客户输入摘要）。
 */
export function ConfirmStep({
  name,
  onNameChange,
  files,
  inputs,
}: {
  name: string;
  onNameChange: (v: string) => void;
  files: DraftFile[];
  inputs: CustomerDraft;
}) {
  return (
    <div className="space-y-5">
      <div>
        <label className="mb-1.5 block text-base font-medium text-fg" htmlFor="task-name">
          任务名称
          <span className="text-danger" aria-hidden>
            {' '}
            *
          </span>
        </label>
        <Input
          id="task-name"
          value={name}
          onChange={(e) => onNameChange(e.target.value)}
          placeholder="例如：20GP 21A-00 总装配出图审核"
          maxLength={120}
        />
      </div>

      <section aria-label="文件清单">
        <h3 className="mb-2 text-sm font-medium uppercase tracking-wide text-meta">文件清单（{files.length}）</h3>
        <ul className="space-y-1.5">
          {files.map((f) => (
            <li key={f.key} className="flex items-center gap-2 text-sm">
              <span className="shrink-0 rounded-sm bg-surface-warm px-1.5 py-0.5 text-xs text-fg-2">
                {KIND_LABEL[f.kind] ?? f.kind}
              </span>
              <span className="truncate font-mono text-fg-2">{f.path}</span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-label="客户输入摘要">
        <h3 className="mb-2 text-sm font-medium uppercase tracking-wide text-meta">客户输入</h3>
        <dl className="space-y-2 text-sm">
          <Row label="技术要求" value={inputs.tech_req} />
          {inputs.new_material && <Row label="新材料/工艺" value={inputs.new_material} />}
          <Row
            label="修改原因"
            value={
              inputs.revision_reason
                ? inputs.revision_reason.type === '其他'
                  ? `${inputs.revision_reason.type}：${inputs.revision_reason.other_text ?? ''}`
                  : inputs.revision_reason.type
                : '未选择'
            }
          />
        </dl>
      </section>

      <p className="rounded-sm bg-surface-warm px-3 py-2 text-xs text-muted">
        提交后系统将校验文件存在性与 sha256 锚定，随后自动开始审图（约 3–5 分钟）。
      </p>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[96px_1fr] gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="break-words text-fg-2">{value}</dd>
    </div>
  );
}
