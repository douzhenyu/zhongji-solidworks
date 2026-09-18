'use client';

import { Textarea } from '@/components/ui/input';

export type CustomerDraft = {
  tech_req: string;
  new_material: string;
};

/**
 * 步骤二：客户输入 2 个字段。
 * 技术要求必填；新材料选填。
 */
export function InputsStep({ value, onChange }: { value: CustomerDraft; onChange: (v: CustomerDraft) => void }) {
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
