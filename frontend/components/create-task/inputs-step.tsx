'use client';

import { Textarea } from '@/components/ui/input';
import { cn } from '@/lib/utils';

export type RevisionReason = {
  type: '部门要求' | '标准更新' | '其他';
  other_text?: string;
};

export type CustomerDraft = {
  tech_req: string;
  new_material: string;
  revision_reason?: RevisionReason;
};

const REASONS: Array<{ value: '部门要求' | '标准更新' | '其他'; hint: string }> = [
  { value: '部门要求', hint: '内部制度或评审意见驱动' },
  { value: '标准更新', hint: '引用标准版本升级' },
  { value: '其他', hint: '需补充说明' },
];

/**
 * 步骤二：客户输入 3 字段（SPEC §2 / AC-06）。
 * 技术要求必填；常规修改原因至少选一；新材料选填。
 */
export function InputsStep({ value, onChange }: { value: CustomerDraft; onChange: (v: CustomerDraft) => void }) {
  const setReason = (type: RevisionReason['type']) => {
    onChange({ ...value, revision_reason: { type, other_text: value.revision_reason?.other_text } });
  };

  const reasonError = value.tech_req.trim().length > 0 && value.revision_reason == null;

  return (
    <div className="space-y-5">
      <Field label="技术要求" required hint="必填。影响说明书域 5 项与总图客户变更项">
        <Textarea
          value={value.tech_req}
          onChange={(e) => onChange({ ...value, tech_req: e.target.value })}
          placeholder="例如：外漆 RAL1007 铬黄，内漆 RAL7001 灰；地板 28mm 松木；门封胶条 EPDM。"
          rows={4}
          aria-required
        />
        {value.tech_req.trim().length > 0 && value.tech_req.trim().length < 4 && (
          <FieldError msg="技术要求过短，请至少输入 4 个字符" />
        )}
      </Field>

      <Field label="新材料 / 新技术 / 工艺改进" hint="选填。与技术要求一起进入事实提取；无法唯一映射时显示待确认">
        <Textarea
          value={value.new_material ?? ''}
          onChange={(e) => onChange({ ...value, new_material: e.target.value })}
          placeholder="如有新材料、新工艺请在此说明…"
          rows={3}
        />
      </Field>

      <fieldset>
        <legend className="mb-2 flex items-center gap-1 text-base font-medium text-fg">
          常规修改原因
          <span className="text-danger" aria-hidden>
            *
          </span>
          <span className="ml-1 text-xs font-normal text-muted">至少选择一项</span>
        </legend>
        <div className="space-y-2">
          {REASONS.map((r) => {
            const active = value.revision_reason?.type === r.value;
            return (
              <label
                key={r.value}
                className={cn(
                  'flex cursor-pointer items-start gap-2.5 rounded-md border px-3 py-2.5 transition-colors duration-fast',
                  active ? 'border-accent bg-accent-bg-soft' : 'border-line bg-surface hover:bg-surface-warm',
                )}
              >
                <input
                  type="radio"
                  name="revision_reason"
                  className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
                  checked={active}
                  onChange={() => setReason(r.value)}
                />
                <span className="flex-1">
                  <span className="block text-base font-medium text-fg">{r.value}</span>
                  <span className="block text-xs text-muted">{r.hint}</span>
                </span>
              </label>
            );
          })}
        </div>
        {reasonError && <FieldError msg="请至少选择一个常规修改原因（必填）" />}
        {value.revision_reason?.type === '其他' && (
          <div className="mt-2">
            <Textarea
              value={value.revision_reason.other_text ?? ''}
              onChange={(e) =>
                onChange({ ...value, revision_reason: { type: '其他', other_text: e.target.value } })
              }
              placeholder="补充说明修改原因…"
              rows={2}
            />
          </div>
        )}
      </fieldset>
    </div>
  );
}

function Field({
  label,
  required,
  hint,
  children,
}: {
  label: string;
  required?: boolean;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <div className="mb-1.5 flex items-center gap-1">
        <span className="text-base font-medium text-fg">{label}</span>
        {required && (
          <span className="text-danger" aria-hidden>
            *
          </span>
        )}
      </div>
      {hint && <p className="mb-1.5 text-xs text-muted">{hint}</p>}
      {children}
    </div>
  );
}

function FieldError({ msg }: { msg: string }) {
  return <p className="mt-1 text-xs text-danger">{msg}</p>;
}
