'use client';

import { useMemo, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Clock3,
  Crosshair,
  RotateCcw,
  ScanText,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { EngineBadge, VerdictBadge } from '@/components/ui/badges';
import { Button } from '@/components/ui/button';
import type { EvidenceAnchor, ProjectFileView, RuleResultView } from '@/lib/api';
import { cn } from '@/lib/utils';

interface Props {
  rule: RuleResultView | null;
  files: ProjectFileView[];
  activeEvidenceIndex: number;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
  onRerun: (ruleKey: string) => void;
  rerunning: boolean;
}

/**
 * 右栏（420px）：单条规则详情 + 证据区 + VLM 原始返回 / tokens / cost。
 * 一致性项显示「说明书取值 X / 图纸取值 Y」双方证据（AC-03）。
 * 点击证据「定位」→ 左栏 PDF 跳转 + 琥珀高亮（AC-02）。
 */
const DRAWING_NAMES: Record<string, string> = {
  '000A22G1B': '底架图',
  '000A22G1E': '门端图',
  '000A22G1F': '前端图',
  '000A22G1G': '总图',
  '000A22G1R': '顶板图',
  '000A22G1S': '侧板图',
};

const GROUPED_RULES = new Set(['GEN-01', 'GEN-02', 'GEN-03']);

interface IndexedEvidence {
  anchor: EvidenceAnchor;
  index: number;
}

interface DrawingEvidenceGroup {
  fileId: string;
  code: string;
  label: string;
  entries: IndexedEvidence[];
}

export function EvidencePanel({ rule, files, activeEvidenceIndex, onJump, onRerun, rerunning }: Props) {
  const [vlmOpen, setVlmOpen] = useState(false);
  const [selectedDrawing, setSelectedDrawing] = useState('');

  const drawingGroups = useMemo(
    () => groupEvidenceByDrawing(rule, files),
    [files, rule],
  );
  const grouped = !!rule && GROUPED_RULES.has(rule.rule_key) && drawingGroups.length > 0;
  const activeGroup = drawingGroups.find((group) => group.fileId === selectedDrawing) ?? drawingGroups[0];

  if (!rule) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 bg-surface px-8 text-center">
        <ScanText className="h-8 w-8 text-meta" aria-hidden />
        <p className="text-sm leading-relaxed text-muted">
          在左侧选择一个审核项，此处展示判定详情与证据原文
        </p>
      </div>
    );
  }

  const canRerun = rule.verdict === 'fail' || rule.verdict === 'error' || rule.verdict === 'warning';

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      <div className="border-b border-line px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm font-medium text-meta">{rule.rule_key}</span>
          <span className="text-sm text-muted">{rule.domain}</span>
          <span className="ml-auto flex items-center gap-1.5">
            <EngineBadge engine={rule.engine} />
            {rule.priority === 'P0' && (
              <span className="rounded-pill bg-danger-bg px-1.5 py-0.5 text-xs font-medium text-danger">P0</span>
            )}
          </span>
        </div>
        <h2 className="mt-1.5 text-base font-medium leading-snug text-fg">{rule.title}</h2>
        <div className="mt-2 flex items-center justify-between gap-2">
          <VerdictBadge verdict={rule.verdict} status={rule.status} />
          {canRerun && (
            <Button variant="outline" size="sm" onClick={() => onRerun(rule.rule_key)} loading={rerunning}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              重跑此项
            </Button>
          )}
        </div>
        {grouped && (
          <div className="mt-3">
            <p className="mb-1.5 text-xs font-medium text-meta">按图纸查看</p>
            <div className="flex gap-1.5 overflow-x-auto pb-1">
              {drawingGroups.map((group) => (
                <button
                  key={group.fileId}
                  type="button"
                  onClick={() => setSelectedDrawing(group.fileId)}
                  aria-pressed={activeGroup?.fileId === group.fileId}
                  className={cn(
                    'shrink-0 rounded-sm border px-2.5 py-1.5 text-left transition-colors duration-fast',
                    activeGroup?.fileId === group.fileId
                      ? 'border-accent bg-accent-bg-soft text-accent'
                      : 'border-line bg-surface text-fg-2 hover:bg-surface-warm',
                  )}
                >
                  <span className="block text-xs font-medium">{group.label}</span>
                  <span className="block font-mono text-xs opacity-70">{group.code || `${group.entries.length} 条证据`}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4">
        {/* 判定结论 */}
        {rule.conclusion && (
          <section className="mb-4">
            <SectionTitle>判定结论</SectionTitle>
            <p className="text-sm leading-relaxed text-fg-2">{rule.conclusion}</p>
          </section>
        )}

        {rule.error && (
          <section className="mb-4 flex items-start gap-2 rounded-sm bg-danger-bg px-3 py-2 text-sm text-danger">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            <span>{rule.error}</span>
          </section>
        )}

        {/* 三项全局检查按图纸分类；厚度、打胶、焊接均按对象成对展示依据和图面证据 */}
        {grouped && activeGroup && (
          <section className="mb-4">
            <SectionTitle>
              {activeGroup.label}证据
              <span className="font-mono text-xs font-normal text-meta">({activeGroup.entries.length})</span>
            </SectionTitle>
            {rule.rule_key === 'GEN-01' ? (
              <ThicknessEvidenceCards
                entries={activeGroup.entries}
                activeEvidenceIndex={activeEvidenceIndex}
                onJump={onJump}
              />
            ) : (
              <SealantEvidenceCards
                entries={activeGroup.entries}
                activeEvidenceIndex={activeEvidenceIndex}
                onJump={onJump}
              />
            )}
          </section>
        )}

        {/* 其他规则沿用同一证据卡样式，但不按图纸分类 */}
        {!grouped && rule.verdict !== 'pending' && (
          <section className="mb-4">
            <GenericEvidenceCards
              rule={rule}
              activeEvidenceIndex={activeEvidenceIndex}
              onJump={onJump}
            />
          </section>
        )}

        {/* VLM 原始返回 */}
        {rule.vlm_raw && (
          <section className="mb-4">
            <button
              onClick={() => setVlmOpen((v) => !v)}
              className="flex w-full items-center gap-2 rounded-sm bg-surface-warm px-3 py-2 text-sm font-medium text-fg-2 transition-colors duration-fast hover:bg-surface-warm"
            >
              {vlmOpen ? <ChevronDown className="h-4 w-4 text-meta" aria-hidden /> : <ChevronRight className="h-4 w-4 text-meta" aria-hidden />}
              VLM 原始返回
              <span className="ml-auto font-mono text-xs text-meta">{rule.engine}</span>
            </button>
            {vlmOpen && (
              <pre className="mt-2 max-h-64 overflow-auto rounded-sm border border-line bg-bg p-3 font-mono text-xs leading-relaxed text-fg-2">
                {JSON.stringify(rule.vlm_raw, null, 2)}
              </pre>
            )}
          </section>
        )}

        {/* 元数据 */}
        <section className="mb-4">
          <SectionTitle>执行信息</SectionTitle>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <MetaRow label="Tokens in" value={rule.tokens_in != null ? rule.tokens_in.toLocaleString() : '—'} mono />
            <MetaRow label="Tokens out" value={rule.tokens_out != null ? rule.tokens_out.toLocaleString() : '—'} mono />
            <MetaRow label="成本 (CNY)" value={rule.cost_cny != null ? `¥${rule.cost_cny.toFixed(3)}` : '—'} mono />
            <MetaRow label="延迟" value={rule.latency_ms != null ? `${rule.latency_ms} ms` : '—'} mono />
            <MetaRow
              label={rule.engine === 'vlm' ? '模型尝试' : '人工重跑'}
              value={String(rule.engine === 'vlm' ? rule.vlm_attempts : rule.attempts)}
              mono
            />
            <MetaRow label="引擎" value={rule.engine === 'vlm' ? '视觉大模型' : '规则引擎'} />
          </dl>
        </section>
      </div>
    </div>
  );
}

function groupEvidenceByDrawing(rule: RuleResultView | null, files: ProjectFileView[]): DrawingEvidenceGroup[] {
  if (!rule || !GROUPED_RULES.has(rule.rule_key)) return [];
  const fileById = new Map(files.map((file) => [file.id, file]));
  const groups = new Map<string, DrawingEvidenceGroup>();

  rule.evidence.forEach((anchor, index) => {
    const fileId = anchor.file_id || 'other';
    let group = groups.get(fileId);
    if (!group) {
      const fileName = fileById.get(fileId)?.path.split(/[\\/]/).pop() ?? '';
      const code = fileName.match(/000A22G1[A-Z]/)?.[0] ?? anchor.text.match(/000A22G1[A-Z]/)?.[0] ?? '';
      group = {
        fileId,
        code,
        label: DRAWING_NAMES[code] ?? (fileName ? fileName.replace(/_api\.pdf$/i, '') : '其他证据'),
        entries: [],
      };
      groups.set(fileId, group);
    }
    group.entries.push({ anchor, index });
  });

  return [...groups.values()];
}

interface ThicknessCard {
  bom: IndexedEvidence;
  drawing?: IndexedEvidence;
  item: string;
  partCode: string;
  thickness: string;
}

function buildThicknessCards(entries: IndexedEvidence[]): ThicknessCard[] {
  const cards: ThicknessCard[] = [];
  for (const entry of entries) {
    const match = entry.anchor.text.match(
      /BOM 序号\s*(\d+).*?图号\s*([A-Z]\d{6}).*?厚度\/规格\s*([^；\s]+)/,
    );
    if (match) {
      cards.push({ bom: entry, item: match[1], partCode: match[2], thickness: match[3] });
    } else if (cards.length > 0 && !cards[cards.length - 1].drawing) {
      cards[cards.length - 1].drawing = entry;
    }
  }
  return cards;
}

function ThicknessEvidenceCards({
  entries,
  activeEvidenceIndex,
  onJump,
}: {
  entries: IndexedEvidence[];
  activeEvidenceIndex: number;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
}) {
  const cards = buildThicknessCards(entries);
  if (cards.length === 0) {
    return <p className="rounded-sm border border-danger bg-danger-bg px-3 py-2 text-sm text-danger">未提取到可配对的 BOM 钣金件证据。</p>;
  }

  return (
    <div className="space-y-2.5">
      {cards.map((card) => {
        const missingThickness = card.drawing?.anchor.text.includes('图中序号') ?? false;
        const complete = !!card.drawing && !missingThickness;
        const active = card.bom.index === activeEvidenceIndex || card.drawing?.index === activeEvidenceIndex;
        const StatusIcon = complete ? CheckCircle2 : XCircle;
        return (
          <article
            key={card.bom.index}
            className={cn(
              'rounded-md border p-3',
              complete ? 'border-success bg-success-bg' : 'border-danger bg-danger-bg',
              active && 'shadow-focus',
            )}
          >
            <header className="mb-2 flex items-center gap-2">
              <StatusIcon className={cn('h-4 w-4 shrink-0', complete ? 'text-success' : 'text-danger')} aria-hidden />
              <span className="font-medium text-fg">序号 {card.item}</span>
              <span className="font-mono text-xs text-fg-2">{card.partCode}</span>
              <span className={cn('ml-auto text-xs font-medium', complete ? 'text-success' : 'text-danger')}>
                {complete ? '标注一致' : '缺少图面标注'}
              </span>
            </header>
            <div className="space-y-2">
              <PairedEvidenceRow
                label={`BOM 表 · ${card.thickness} mm`}
                entry={card.bom}
                onJump={onJump}
              />
              {card.drawing ? (
                <PairedEvidenceRow
                  label={missingThickness ? '图中序号定位' : '图面厚度标注'}
                  entry={card.drawing}
                  partCode={card.partCode}
                  onJump={onJump}
                />
              ) : (
                <div className="rounded-sm border border-danger bg-surface px-2.5 py-2 text-sm text-danger">
                  图中未找到与 BOM 厚度一致且绑定到该零件的标注
                </div>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

function PairedEvidenceRow({
  label,
  entry,
  partCode,
  onJump,
}: {
  label: string;
  entry: IndexedEvidence;
  partCode?: string;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
}) {
  const { anchor, index } = entry;
  const locatable = (anchor.type === 'pdf' || anchor.type === 'doc') && !!anchor.file_id && !!anchor.rect && anchor.page != null;
  const text = compactEvidenceText(anchor.text, partCode);
  return (
    <div className="flex items-start gap-2 rounded-sm border border-line bg-surface px-2.5 py-2">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-medium text-fg-2">{label}</span>
          {anchor.page != null && <span className="font-mono text-xs text-meta">P{anchor.page}</span>}
        </div>
        <p className="mt-1 break-words text-sm leading-relaxed text-fg-2" title={anchor.text}>{text}</p>
        {anchor.source_url && (
          <a
            href={anchor.source_url}
            target="_blank"
            rel="noreferrer"
            className="mt-1 inline-block text-xs font-medium text-accent hover:underline"
          >
            官方来源{anchor.checked_at ? ` · ${anchor.checked_at}` : ''}
          </a>
        )}
      </div>
      {locatable && (
        <button
          type="button"
          onClick={() => onJump(anchor, index)}
          className="flex shrink-0 items-center gap-1 rounded-sm px-1.5 py-1 text-xs font-medium text-accent hover:bg-surface-warm"
        >
          <Crosshair className="h-3.5 w-3.5" aria-hidden />
          定位
        </button>
      )}
    </div>
  );
}

function compactEvidenceText(text: string, partCode?: string): string {
  if (/^TM-01 (VIEW|WAVE|VENT) /.test(text)) {
    const detail = text.slice(text.indexOf(':') + 1).trim();
    return detail.replace(/^(总图|商标图)切片：/, '');
  }
  if (!text.includes('；绑定=')) return text;
  if (!partCode) return compactAttachmentList(text);
  const [value, bindings = ''] = text.split('；绑定=', 2);
  const boundPart = bindings.split(' | ').find((name) => name.includes(partCode)) ?? bindings.split(' | ')[0];
  return boundPart ? `${value}；绑定=${boundPart.trim()}` : value;
}

interface SealantCard {
  entry: IndexedEvidence;
  status: string;
  label: string;
  basis: string;
  drawing: string;
}

function buildSealantCards(entries: IndexedEvidence[]): SealantCard[] {
  return entries.map((entry) => {
    const fields = Object.fromEntries(
      entry.anchor.text.split('｜').slice(1).map((field) => {
        const separator = field.indexOf('=');
        return separator < 0 ? [field, ''] : [field.slice(0, separator), field.slice(separator + 1)];
      }),
    );
    return {
      entry,
      status: fields['状态'] || '已标注',
      label: fields['部位'] || '图面工艺标注',
      basis: fields['依据'] || '图纸原有标注',
      drawing: compactAttachmentList(fields['图面'] || entry.anchor.text),
    };
  });
}

function compactAttachmentList(text: string): string {
  if (!text.includes('；绑定=')) return text;
  const [value, bindings = ''] = text.split('；绑定=', 2);
  const names = [...new Set(bindings.split(' | ').map((item) => item.split('/').pop()?.trim()).filter(Boolean))];
  return `${value}；绑定=${names.slice(0, 3).join(' / ')}${names.length > 3 ? ` 等${names.length}处` : ''}`;
}

function SealantEvidenceCards({
  entries,
  activeEvidenceIndex,
  onJump,
}: {
  entries: IndexedEvidence[];
  activeEvidenceIndex: number;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
}) {
  const cards = buildSealantCards(entries);
  return (
    <div className="space-y-2.5">
      {cards.map((card) => {
        const failed = card.status === '缺失' || card.status === '绑定无效';
        const review = card.status === '待确认';
        const Icon = failed ? XCircle : review ? CircleAlert : CheckCircle2;
        const locatable = card.entry.anchor.type === 'pdf' && !!card.entry.anchor.rect && card.entry.anchor.page != null;
        return (
          <article
            key={card.entry.index}
            className={cn(
              'rounded-md border p-3',
              failed ? 'border-danger bg-danger-bg' : review ? 'border-warn bg-warn-bg' : 'border-success bg-success-bg',
              card.entry.index === activeEvidenceIndex && 'shadow-focus',
            )}
          >
            <header className="mb-2 flex items-start gap-2">
              <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', failed ? 'text-danger' : review ? 'text-warn' : 'text-success')} aria-hidden />
              <span className="min-w-0 flex-1 font-medium text-fg">{card.label}</span>
              <span className={cn('shrink-0 text-xs font-medium', failed ? 'text-danger' : review ? 'text-warn' : 'text-success')}>
                {card.status}
              </span>
            </header>
            <div className="space-y-2 text-sm">
              <div className="rounded-sm border border-line bg-surface px-2.5 py-2 text-fg-2">
                <span className="text-xs font-medium text-meta">判定依据</span>
                <p className="mt-1">{card.basis}</p>
              </div>
              <div className="flex items-start gap-2 rounded-sm border border-line bg-surface px-2.5 py-2 text-fg-2">
                <div className="min-w-0 flex-1">
                  <span className="text-xs font-medium text-meta">图面证据</span>
                  <p className="mt-1 break-words leading-relaxed">{card.drawing}</p>
                </div>
                {locatable && (
                  <button
                    type="button"
                    onClick={() => onJump(card.entry.anchor, card.entry.index)}
                    className="flex shrink-0 items-center gap-1 rounded-sm px-1.5 py-1 text-xs font-medium text-accent hover:bg-surface-warm"
                  >
                    <Crosshair className="h-3.5 w-3.5" aria-hidden />
                    定位
                  </button>
                )}
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-meta">{children}</h3>;
}

const TYPE_LABEL: Record<string, string> = {
  doc: '说明书原文',
  json: 'JSON 字段',
  pdf: '图面区域',
  input: '客户输入',
};

interface CheckpointDefinition {
  label: string;
  keywords?: string[];
  basisIndexes?: number[];
  drawingIndexes?: number[];
  basisNote?: string;
  drawingNote?: string;
}

interface GenericCheckpointCard {
  label: string;
  basis: IndexedEvidence[];
  basisNote?: string;
  drawing: IndexedEvidence[];
  drawingNote?: string;
  verdict: RuleResultView['verdict'];
}

const CHECKPOINTS: Record<string, CheckpointDefinition[]> = {
  'MAN-01': [
    { label: '图号一致性', keywords: ['图号', 'Drawing No'] },
    { label: '版本号一致性', keywords: ['版本', 'Revision'] },
  ],
  'MAN-06': [{ label: '外面漆颜色' }, { label: '内面漆颜色' }],
  'TOT-01': [
    {
      label: '外部尺寸',
      basisIndexes: [0, 1, 2],
      drawingIndexes: [7, 8, 9],
      basisNote: '说明书外部长、宽、高',
      drawingNote: '总图外部长、宽、高标注',
    },
    {
      label: '内部尺寸',
      basisIndexes: [3, 4, 5],
      drawingIndexes: [10, 11, 12],
      basisNote: '说明书内部长、宽、高',
      drawingNote: '总图内部长、宽、高标注',
    },
    {
      label: '内部容积',
      basisIndexes: [6],
      drawingIndexes: [13],
      basisNote: '说明书额定内部容积',
      drawingNote: '依据总图内部尺寸计算',
    },
    {
      label: '外部容积',
      basisIndexes: [0, 1, 2],
      drawingIndexes: [7, 8, 9],
      basisNote: '依据说明书外部尺寸计算',
      drawingNote: '依据总图外部尺寸计算',
    },
  ],
  'TOT-02': [
    { label: '净重', keywords: ['tare_weight', '净重'] },
    { label: '最大总重', keywords: ['max_gross', '总重'] },
    { label: '载重', keywords: ['payload', '载重'] },
    { label: '堆码试验载荷', keywords: ['stacking', '堆码'] },
    { label: '地板强度', keywords: ['floor_strength', '地板强度'] },
  ],
  'TOT-03': [
    { label: '锁杆数量与门扇分布', keywords: ['锁杆'] },
    { label: '通风器数量、侧板覆盖和端部位置', keywords: ['通风器'] },
    { label: '地板钉总数与每组 4/6 颗模式', keywords: ['地板钉'] },
    { label: '地板钉纵向标准间距', keywords: ['地板钉'] },
  ],
  'TOT-04': [{ label: '变更板厚' }, { label: '客户特殊要求' }],
  'TOT-05': [
    { label: '前角柱拉筋排布与规格', keywords: ['前角柱'] },
    { label: '后角柱拉筋排布与规格', keywords: ['后角柱'] },
    { label: '顶侧梁绳环排布与规格', keywords: ['顶侧梁'] },
    { label: '底侧梁绳环排布与规格', keywords: ['底侧梁'] },
  ],
  'DOOR-01': [
    { label: '门铰链选用', keywords: ['铰链'] },
    { label: '门绳选用', keywords: ['门绳'] },
    { label: '门封铆钉选用', keywords: ['铆钉'] },
  ],
  'DOOR-02': [
    { label: '门封胶条包角', keywords: ['包角', 'E100007'] },
    { label: '门封压条 ABS 材质', keywords: ['压条', 'ABS'] },
  ],
  'DOOR-06': [
    { label: '锁杆整套或散件', keywords: ['锁杆'] },
    { label: '后角柱拉筋排布', keywords: ['后角柱', '拉筋'] },
  ],
  'SIDE-03': [
    { label: '顶侧梁绳环排布与数量', keywords: ['绳环'] },
    { label: '通风器排布与数量', keywords: ['通风器'] },
  ],
  'FRONT-01': [
    { label: '底角件三角板板厚', keywords: ['三角板'] },
    { label: '鹅颈槽封板板厚', keywords: ['鹅颈槽', '封板'] },
  ],
  'FRONT-02': [
    { label: '前角柱拉筋排布', keywords: ['排布'] },
    { label: '前角柱拉筋规格', keywords: ['材质', '板厚', '规格'] },
  ],
  'FRONT-04': [
    { label: '塑料地板支撑打胶注释', keywords: ['SEALING', '打胶'] },
    { label: '塑料地板支撑多余焊接注释', keywords: ['WELD', '焊接'] },
  ],
  'CHAS-03': [
    { label: '宽／底横梁板厚', keywords: ['宽横梁', '底横梁'] },
    { label: '短宽／底横梁板厚', keywords: ['短宽', '短底'] },
  ],
  'CHAS-04': [
    { label: '地板钉排布', keywords: ['地板钉'] },
    { label: '前端避开塑料角撑', keywords: ['角撑', '地板支撑', 'F240102', 'F241002'] },
  ],
  'TM-01': [
    { label: '门端视图', keywords: ['door_end'], basisNote: '对比两张切片的门板波形与通风器数量、位置。' },
    { label: '侧板视图', keywords: [' side:'], basisNote: '对比两张切片的侧板波形与通风器数量、位置。' },
    { label: '前端视图', keywords: ['front_end'], basisNote: '对比两张切片的前端波形与通风器数量、位置。' },
    { label: '顶板视图', keywords: [' roof:'], basisNote: '对比两张切片的顶板波形与通风器数量、位置。' },
  ],
  'TM-02': [{ label: 'ISO 标颜色' }, { label: '重量标颜色' }],
  'TM-04': [{ label: '重量标数值一致性' }, { label: '重量标格式' }],
  'TM-05': [{ label: '客户公司名称' }, { label: '客户公司地址' }],
  'TM-06': [
    { label: '允许堆码载荷（1.8g）', keywords: ['allowable_stacking_load_1_8g', '堆码'] },
    { label: '横向刚性试验力', keywords: ['transverse_racking_test_force', '横向刚性'] },
  ],
};

function buildGenericCheckpointCards(rule: RuleResultView): GenericCheckpointCard[] {
  const evidenceCheckpoints = [...new Set(rule.evidence.map((anchor) => anchor.checkpoint).filter((value): value is string => !!value))];
  const definitions = CHECKPOINTS[rule.rule_key]
    ?? (evidenceCheckpoints.length > 0
      ? evidenceCheckpoints.map((label) => ({ label }))
      : [{ label: rule.title.replace(/^\*/, '') }]);
  const entries = rule.evidence.map((anchor, index) => ({ anchor, index }));
  const basisPool = entries.filter(({ anchor }) => anchor.side === 'manual' || anchor.type === 'input');
  const drawingPool = entries.filter(({ anchor }) => anchor.side !== 'manual' && anchor.type !== 'input');

  return definitions.map((definition) => {
    const checkpointEntries = entries.filter(({ anchor }) => anchor.checkpoint === definition.label);
    const select = (pool: IndexedEvidence[], indexes?: number[]) => {
      if (indexes) return indexes.map((index) => entries[index]).filter((entry): entry is IndexedEvidence => !!entry);
      if (checkpointEntries.length > 0) return pool.filter((entry) => entry.anchor.checkpoint === definition.label);
      if (!definition.keywords) return pool;
      return pool.filter(({ anchor }) => definition.keywords?.some((keyword) => anchor.text.toLowerCase().includes(keyword.toLowerCase())));
    };
    const basisEntries = select(basisPool, definition.basisIndexes);
    const checkpointVerdict = checkpointEntries.find(({ anchor }) => anchor.checkpoint_verdict)?.anchor.checkpoint_verdict;
    return {
      label: definition.label,
      basis: basisEntries,
      basisNote: definition.basisNote,
      drawing: select(drawingPool, definition.drawingIndexes),
      drawingNote: definition.drawingNote,
      verdict: checkpointVerdict ?? rule.verdict,
    };
  });
}

function GenericEvidenceCards({
  rule,
  activeEvidenceIndex,
  onJump,
}: {
  rule: RuleResultView;
  activeEvidenceIndex: number;
  onJump: (anchor: EvidenceAnchor, index: number) => void;
}) {
  const cards = buildGenericCheckpointCards(rule);

  return (
    <div className="space-y-2.5">
      {cards.map((card) => {
        const failed = card.verdict === 'fail' || card.verdict === 'error';
        const review = card.verdict === 'warning' || card.verdict === 'skipped' || card.drawing.length === 0;
        const Icon = failed ? XCircle : review ? CircleAlert : CheckCircle2;
        const status = failed ? (card.verdict === 'error' ? '执行失败' : '未通过') : review ? (card.verdict === 'skipped' ? '已跳过' : '待确认') : '已通过';
        const active = card.drawing.some(({ index }) => index === activeEvidenceIndex);
        return (
          <article
            key={card.label}
            className={cn(
              'rounded-md border p-3',
              failed ? 'border-danger bg-danger-bg' : review ? 'border-warn bg-warn-bg' : 'border-success bg-success-bg',
              active && 'shadow-focus',
            )}
          >
            <header className="mb-2 flex items-start gap-2">
              <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', failed ? 'text-danger' : review ? 'text-warn' : 'text-success')} aria-hidden />
              <span className="min-w-0 flex-1 font-medium text-fg">{card.label}</span>
              <span className={cn('shrink-0 text-xs font-medium', failed ? 'text-danger' : review ? 'text-warn' : 'text-success')}>
                {status}
              </span>
            </header>
            <div className="space-y-2 text-sm">
              <div className="rounded-sm border border-line bg-surface px-2.5 py-2 text-fg-2">
                <span className="text-xs font-medium text-meta">判定依据</span>
                {card.basisNote && <p className="mt-1 break-words leading-relaxed">{card.basisNote}</p>}
                {card.basis.length > 0 ? (
                  <div className="mt-1 space-y-1.5">
                    {card.basis.map((entry) => (
                      <PairedEvidenceRow key={entry.index} label={TYPE_LABEL[entry.anchor.type] ?? '判定依据'} entry={entry} onJump={onJump} />
                    ))}
                  </div>
                ) : !card.basisNote ? (
                  <p className="mt-1 break-words leading-relaxed">审核要求：{card.label}</p>
                ) : null}
              </div>
              <div className="rounded-sm border border-line bg-surface px-2.5 py-2 text-fg-2">
                <span className="text-xs font-medium text-meta">{rule.domain === '说明书' ? '资料证据' : '图面证据'}</span>
                {card.drawingNote && <p className="mt-1 leading-relaxed">{card.drawingNote}</p>}
                {card.drawing.length > 0 ? (
                  <div className={cn('mt-1 gap-2', rule.rule_key === 'TM-01' ? 'grid grid-cols-2' : 'space-y-1.5')}>
                    {card.drawing.map((entry) => (
                      <PairedEvidenceRow
                        key={entry.index}
                        label={rule.rule_key === 'TM-01'
                          ? tm01EvidenceLabel(entry.anchor.text)
                          : (TYPE_LABEL[entry.anchor.type] ?? '审查证据')}
                        entry={entry}
                        onJump={onJump}
                      />
                    ))}
                  </div>
                ) : (
                  <p className="mt-1 text-warn">未找到与该审查点对应的证据。</p>
                )}
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}

function tm01EvidenceLabel(text: string): string {
  const source = text.includes(' general ') ? '总图切片' : '商标图切片';
  if (text.startsWith('TM-01 WAVE ')) return `${source} · 波形`;
  if (text.startsWith('TM-01 VENT ')) return `${source} · 通风器`;
  return source;
}

function MetaRow({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="flex items-center gap-1 text-xs text-muted">
        <Clock3 className="h-3 w-3" aria-hidden />
        {label}
      </dt>
      <dd className={cn('mt-0.5 text-fg-2', mono && 'font-mono tabular-nums')}>{value}</dd>
    </div>
  );
}
