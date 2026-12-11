'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowLeft, ArrowRight, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { FileStep, type DraftFile } from '@/components/create-task/file-step';
import { InputsStep, type CustomerDraft } from '@/components/create-task/inputs-step';
import { ConfirmStep } from '@/components/create-task/confirm-step';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}

const STEPS = ['选择文件', '客户输入', '确认提交'];

/**
 * 任务创建 Drawer（560px 右滑，三步分步表单）。
 * 提交后创建任务 → 触发 start → 跳转详情页（自动开审）。
 */
export function CreateTaskDrawer({ open, onClose, onCreated }: Props) {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [files, setFiles] = useState<DraftFile[]>([]);
  const [inputs, setInputs] = useState<CustomerDraft>({ tech_req: '', new_material: '' });
  const [name, setName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // 打开时重置（每次新建独立表单，按次输入不持久化）
  useEffect(() => {
    if (open) {
      setStep(0);
      setFiles([]);
      setImporting(false);
      setInputs({ tech_req: '', new_material: '' });
      setName('');
      setSubmitError(null);
    }
  }, [open]);

  const close = useCallback(() => {
    if (!submitting) onClose();
  }, [submitting, onClose]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, close]);

  const canNext =
    step === 0
      ? !importing && files.length > 0 && files.every((f) => f.path.trim().length > 0)
      : step === 1
        ? inputs.tech_req.trim().length > 0
        : name.trim().length > 0;

  const handleSubmit = async () => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const project = await api.createProject({
        name: name.trim(),
        customer_inputs: {
          tech_req: inputs.tech_req.trim(),
          new_material: inputs.new_material?.trim() || '',
        },
        files: files.map((f) => ({ kind: f.kind, path: f.path.trim() })),
      });
      if (!project.id) throw new Error('创建任务失败：未返回任务 ID');
      await api.startProject(project.id);
      onCreated();
      router.push(`/projects/${project.id}`);
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : '提交失败，请重试');
      setSubmitting(false);
    }
  };

  return (
    <div className={cn('fixed inset-0 z-40', open ? 'pointer-events-auto' : 'pointer-events-none')} aria-hidden={!open}>
      {/* 遮罩 */}
      <div
        className={cn(
          'absolute inset-0 bg-black/20 transition-opacity duration-200 ease-standard',
          open ? 'opacity-100' : 'opacity-0',
        )}
        onClick={close}
      />
      {/* Drawer 面板 */}
      <aside
        role="dialog"
        aria-label="新建审图任务"
        className={cn(
          'absolute inset-y-0 right-0 flex w-[560px] max-w-full flex-col bg-surface shadow-raised',
          'transition-transform duration-300 ease-standard',
          open ? 'translate-x-0' : 'translate-x-full',
        )}
      >
        <header className="flex items-center justify-between border-b border-line px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold tracking-tight text-fg">新建审图任务</h2>
            <p className="mt-0.5 text-xs text-muted">按次输入，不保存为客户主数据</p>
          </div>
          <button
            onClick={close}
            className="flex h-8 w-8 items-center justify-center rounded-sm text-muted transition-colors duration-fast hover:bg-surface-warm hover:text-fg"
            aria-label="关闭"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </header>

        {/* Stepper */}
        <div className="flex items-center gap-2 border-b border-line px-6 py-3">
          {STEPS.map((label, i) => (
            <div key={label} className="flex items-center gap-2">
              <button
                onClick={() => i < step && setStep(i)}
                className={cn(
                  'flex items-center gap-1.5 rounded-pill px-2.5 py-1 text-sm transition-colors duration-fast',
                  i === step
                    ? 'bg-accent text-accent-on'
                    : i < step
                      ? 'bg-success-bg text-success hover:bg-success-bg'
                      : 'bg-surface-warm text-muted',
                )}
              >
                <span className="font-mono text-xs">{i + 1}</span>
                {label}
              </button>
              {i < STEPS.length - 1 && <div className="h-px w-4 bg-line" aria-hidden />}
            </div>
          ))}
        </div>

        {/* 步骤内容 */}
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {open && <div hidden={step !== 0}>
            <FileStep files={files} onChange={setFiles} onImporting={setImporting} />
          </div>}
          {step === 1 && <InputsStep value={inputs} onChange={setInputs} />}
          {step === 2 && (
            <ConfirmStep
              name={name}
              onNameChange={setName}
              files={files}
              inputs={inputs}
            />
          )}

          {submitError && (
            <p className="mt-4 rounded-sm bg-danger-bg px-3 py-2 text-sm text-danger">{submitError}</p>
          )}
        </div>

        <footer className="flex items-center justify-between border-t border-line px-6 py-4">
          <Button variant="ghost" onClick={() => (step === 0 ? close() : setStep(step - 1))} disabled={submitting}>
            <ArrowLeft className="h-4 w-4" aria-hidden />
            {step === 0 ? '取消' : '上一步'}
          </Button>
          {step < 2 ? (
            <Button variant="primary" onClick={() => setStep(step + 1)} disabled={!canNext}>
              下一步
              <ArrowRight className="h-4 w-4" aria-hidden />
            </Button>
          ) : (
            <Button variant="primary" onClick={() => void handleSubmit()} loading={submitting} disabled={!canNext}>
              创建并开始审核
            </Button>
          )}
        </footer>
      </aside>
    </div>
  );
}
