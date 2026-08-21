import { useEffect, useMemo, useRef, useState } from "react";

const CHECK_CATALOG = [
  ["C01", "说明书", "说明书、总图、部件图的图号和版本号一致"],
  ["C02", "说明书", "Revision list 包含全部需要更改的信息"],
  ["C03", "说明书", "主要变更点已体现在说明书中"],
  ["C04", "说明书", "说明书引用的标准为最新版本"],
  ["C05", "说明书", "页脚联系人信息已更新"],
  ["C06", "说明书", "外面漆、内面漆颜色正确"],
  ["C07", "说明书", "商标材质正确"],
  ["C08", "说明书", "原材料质保年限正确"],
  ["C09", "总图", "总图内外部尺寸、容积正确"],
  ["C10", "总图", "总图净重、堆码、地板强度正确"],
  ["C11", "总图", "锁杆、通风器、地板钉排布正确"],
  ["C12", "总图", "客户变更的板厚和特殊要求已体现"],
  ["C13", "总图", "前后角柱拉筋、顶底侧梁绳环排布和规格正确"],
  ["C14", "门端图", "门铰链、门绳、门封铆钉选用正确"],
  ["C15", "门端图", "门封胶条大包胶、门封压条 ABS 要求正确"],
  ["C16", "门端图", "密封胶颜色与外面漆颜色相符"],
  ["C17", "门端图", "门铰链打胶注释指向正确位置"],
  ["C18", "门端图", "焊接符号未发生偏移"],
  ["C19", "门端图", "锁杆供货形态、后角柱拉筋排布正确"],
  ["C20", "侧板图", "通风器已标注打胶"],
  ["C21", "侧板图", "通风器铆钉已标注打胶"],
  ["C22", "侧板图", "顶侧梁绳环、通风器排布和数量正确"],
  ["C23", "前端图", "底角件三角板、鹅颈槽封板板厚正确"],
  ["C24", "前端图", "前角柱拉筋排布和规格正确"],
  ["C25", "前端图", "40HC 前端下梁标注焊缝朝向"],
  ["C26", "前端图", "塑料地板支撑打胶或焊接注释正确"],
  ["C27", "底架图", "地板钉下沉深度与说明书相符"],
  ["C28", "底架图", "鹅颈槽地板角钢海绵条要求正确"],
  ["C29", "底架图", "宽/底横梁、短宽/底横梁板厚正确"],
  ["C30", "底架图", "地板钉排布且前端避开塑料角撑"],
  ["C31", "顶板图", "已增加一次成型顶板图"],
  ["C32", "商标图", "四个视图与总图结构一致"],
  ["C33", "商标图", "ISO 标、重量标颜色与外面漆匹配"],
  ["C34", "商标图", "客户 LOGO 与客户技术要求一致"],
  ["C35", "商标图", "重量标数值与说明书、总图一致且格式正确"],
  ["C36", "商标图", "铭牌客户公司名称和地址准确完整"],
  ["C37", "商标图", "铭牌试验数值准确"],
  ["C38", "图纸整体", "所有钣金件均标注厚度尺寸"],
  ["C39", "图纸整体", "打胶注释完整"],
  ["C40", "图纸整体", "焊接注释完整"],
].map(([check_id, section, title]) => ({ check_id, section, title }));

const STATUS = {
  pass: { label: "通过", hint: "证据完整且检查未发现异常" },
  finding: { label: "发现问题", hint: "需要工程师确认" },
  review_required: { label: "待人工复核", hint: "事实已提取，但空间指向或语义仍需工程师确认" },
  not_applicable: { label: "不适用", hint: "当前图纸不存在该检查对象" },
  unreviewable: { label: "缺少判断依据", hint: "已识别部分事实，但字段、覆盖范围或外部基准不足" },
  extraction_failed: { label: "提取失败", hint: "缺页、字段缺失或模型未可靠识别" },
};

const JOB_STATUS = {
  pending: "待执行", running: "执行中", completed: "已完成", failed: "失败",
  partial_error: "部分失败", queued: "等待开始", preparing: "解析 PDF 和说明书",
  page_agents: "逐页审图", cross_page: "跨页综合判断", finalizing: "整理审图结果",
};

const DISPOSITION = {
  unreviewed: "未处置", confirmed: "已确认", acknowledged: "已确认",
  ignored: "已忽略", dismissed: "已忽略",
};

const SOURCE_NAMES = {
  specification: "说明书", general: "总图", general_arrangement: "总图", door_end: "门端图",
  side: "侧板图", side_panel: "侧板图", front_end: "前端图", underframe: "底架图",
  roof: "顶板图", marking: "商标图", trademark: "商标图", trademark_drawing: "商标图", drawing: "图纸",
};

const FAILURE_LABELS = {
  agent_error: "页面 Agent 执行失败", missing_page: "PDF 缺少必要页面",
  low_confidence: "识别置信度不足", incomplete_fact: "必要字段不完整",
};

function Icon({ name, size = 20 }) {
  const paths = {
    file: <><path d="M6 2h8l4 4v16H6z"/><path d="M14 2v5h5M9 12h6M9 16h6"/></>,
    rules: <><path d="M6 5h14M6 12h14M6 19h14"/><circle cx="3" cy="5" r="1"/><circle cx="3" cy="12" r="1"/><circle cx="3" cy="19" r="1"/></>,
    history: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v6l4 2"/></>,
    upload: <><path d="M12 16V4M7 9l5-5 5 5"/><path d="M5 15v5h14v-5"/></>,
    play: <path d="m8 5 11 7-11 7z"/>, locate: <><circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></>,
    minus: <path d="M5 12h14"/>, plus: <path d="M12 5v14M5 12h14"/>,
    left: <path d="m15 18-6-6 6-6"/>, right: <path d="m9 18 6-6-6-6"/>,
    check: <path d="m5 12 4 4L19 6"/>, close: <path d="M6 6l12 12M18 6 6 18"/>,
  };
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

async function readJson(response) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || payload.error || `请求失败：${response.status}`);
  return payload;
}

function normalizeEvidence(item = {}) {
  const raw = item.bbox;
  const bbox = Array.isArray(raw)
    ? { x: raw[0], y: raw[1], width: raw[2], height: raw[3] }
    : raw;
  return { ...item, page: Number(item.page) || null, bbox };
}

function normalizeCheck(item, fallback) {
  const status = STATUS[item?.status] ? item.status : "extraction_failed";
  return {
    ...fallback,
    ...item,
    check_id: item?.check_id || item?.finding_id || fallback.check_id,
    title: item?.title || fallback.title,
    section: item?.section || fallback.section,
    status,
    reason: item?.reason || (status === "extraction_failed" ? "未返回可靠的提取或检查结果。" : ""),
    confidence: typeof item?.confidence === "number" ? item.confidence : null,
    evidence: Array.isArray(item?.evidence) ? item.evidence.map(normalizeEvidence) : [],
    user_disposition: item?.user_disposition || item?.disposition || "unreviewed",
  };
}

function normalizeChecks(result) {
  const canonical = Array.isArray(result?.checks) ? result.checks : null;
  if (canonical) {
    const byId = new Map(canonical.map((item) => [item.check_id, item]));
    const catalogIds = new Set(CHECK_CATALOG.map((entry) => entry.check_id));
    const extras = canonical.filter((item) => !catalogIds.has(item.check_id));
    return CHECK_CATALOG.map((entry) => normalizeCheck(byId.get(entry.check_id), entry)).concat(
      extras.map((item, index) => normalizeCheck(item, { check_id: item.check_id || `extra-${index}`, section: "兼容结果", title: item.title || "历史问题" })),
    );
  }
  const legacy = Array.isArray(result?.findings) ? result.findings : [];
  const placeholders = CHECK_CATALOG.map((entry) => normalizeCheck(null, entry));
  return placeholders.concat(legacy.map((item, index) => normalizeCheck(
    { ...item, status: "finding" },
    { check_id: item.finding_id || `legacy-${index}`, section: "兼容结果", title: item.title || "历史问题" },
  )));
}

function PdfViewer({ url, pageNumber, zoom, evidence, onPageCount }) {
  const canvasRef = useRef(null);
  const loadingRef = useRef(null);
  const [pdfDocument, setPdfDocument] = useState(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [error, setError] = useState("");

  useEffect(() => {
    if (!url) return undefined;
    let disposed = false;
    let loadedDocument;
    (async () => {
      const [pdfjs, worker] = await Promise.all([
        import("pdfjs-dist"),
        import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
      ]);
      pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
      const response = await fetch(url);
      if (!response.ok) throw new Error(`PDF 下载失败：${response.status}`);
      const task = pdfjs.getDocument({ data: await response.arrayBuffer() });
      loadingRef.current = task;
      loadedDocument = await task.promise;
      if (disposed) return loadedDocument.destroy();
      setPdfDocument(loadedDocument);
      onPageCount(loadedDocument.numPages);
      setError("");
    })().catch((loadError) => { if (!disposed) setError(loadError.message || "PDF 加载失败"); });
    return () => {
      disposed = true;
      loadingRef.current?.destroy();
      loadingRef.current = null;
      loadedDocument?.destroy();
    };
  }, [url, onPageCount]);

  useEffect(() => {
    if (!pdfDocument || !canvasRef.current) return undefined;
    let cancelled = false;
    let renderTask;
    pdfDocument.getPage(Math.min(pageNumber, pdfDocument.numPages)).then((page) => {
      if (cancelled) return;
      const viewport = page.getViewport({ scale: zoom });
      const canvas = canvasRef.current;
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.floor(viewport.width * ratio);
      canvas.height = Math.floor(viewport.height * ratio);
      canvas.style.width = `${viewport.width}px`;
      canvas.style.height = `${viewport.height}px`;
      setSize({ width: viewport.width, height: viewport.height });
      renderTask = page.render({
        canvasContext: canvas.getContext("2d"), viewport,
        transform: ratio === 1 ? null : [ratio, 0, 0, ratio, 0, 0],
      });
      return renderTask.promise;
    }).catch((renderError) => {
      if (renderError?.name !== "RenderingCancelledException") setError(renderError.message || "页面渲染失败");
    });
    return () => { cancelled = true; renderTask?.cancel(); };
  }, [pdfDocument, pageNumber, zoom]);

  const box = evidence?.bbox;
  return (
    <div className="pdf-stage">
      <div className="pdf-page" style={size}>
        <canvas ref={canvasRef} />
        {box && box.width > 0 && box.height > 0 ? <div className="evidence-box" style={{ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.width * 100}%`, height: `${box.height * 100}%` }} /> : null}
      </div>
      {error ? <div className="viewer-error">{error}</div> : null}
    </div>
  );
}

function UploadDialog({ busy, error, onSubmit }) {
  const [file, setFile] = useState(null);
  const [userRequirements, setUserRequirements] = useState("");
  const inputRef = useRef(null);
  function submit(event) { event.preventDefault(); if (file) onSubmit(file, userRequirements); }
  return (
    <div className="upload-backdrop">
      <form className="upload-dialog" onSubmit={submit}>
        <h2>上传审图文件</h2>
        <p>一次审查一份 PDF；说明书需包含可提取文字层。</p>
        <button className="drop-zone" type="button" onClick={() => inputRef.current?.click()}>
          <Icon name="upload" size={32} />
          <strong>{file ? file.name : "选择一个 PDF 文件"}</strong>
          <span>标题识别页面类型，不依赖固定页码</span>
        </button>
        <input ref={inputRef} hidden type="file" accept="application/pdf,.pdf" onChange={(event) => setFile(event.target.files?.[0] || null)} />
        <label className="requirements-field" htmlFor="user-requirements">
          <span>用户确定性要求 <em>可选</em></span>
          <textarea id="user-requirements" maxLength={4000} rows={4} value={userRequirements} onChange={(event) => setUserRequirements(event.target.value)} placeholder="例如：外漆颜色为 RAL 5010；客户 LOGO 使用指定版本；联系人信息应为……" />
          <small>用于补充 PDF 外部的客户、订单或工艺依据，最多 4000 字。</small>
        </label>
        {error ? <div className="form-error">{error}</div> : null}
        <button className="primary wide" disabled={!file || busy} type="submit"><Icon name="play" />{busy ? "正在提交…" : "上传并开始审图"}</button>
      </form>
    </div>
  );
}

function CheckDetail({ check, onEvidence, onDisposition }) {
  if (!check) return <div className="empty-panel">当前筛选下没有检查项。</div>;
  const meta = STATUS[check.status];
  const disposition = DISPOSITION[check.user_disposition] || check.user_disposition;
  return (
    <div className="check-detail">
      <div className="check-heading">
        <span className={`status-dot ${check.status}`} />
        <div><small>{check.check_id} · {check.section}</small><h3>{check.title}</h3></div>
      </div>
      <div className="state-line"><span className={`state-badge ${check.status}`}>{meta.label}</span><span className="disposition">处置：{disposition}</span></div>
      <p className="check-reason">{check.reason || meta.hint}</p>
      {check.confidence !== null ? <p className="confidence">提取置信度：{Math.round(check.confidence * 100)}%</p> : null}
      {check.status === "extraction_failed" && check.extraction_failure ? <div className="failure-guide">
        <strong>{check.extraction_failure.label || FAILURE_LABELS[check.extraction_failure.code] || "提取未完成"}</strong>
        {check.extraction_failure.role_labels?.length ? <span>涉及内容：{check.extraction_failure.role_labels.join("、")}{check.extraction_failure.pages?.length ? `（第 ${check.extraction_failure.pages.join("、")} 页）` : ""}</span> : null}
        <p>处理建议：{check.extraction_failure.next_action}</p>
      </div> : null}
      <h4>证据（{check.evidence.length}）</h4>
      {check.evidence.length ? <div className="evidence-list">{check.evidence.map((item, index) => (
        <button key={`${item.source}-${item.page}-${index}`} type="button" onClick={() => item.page && onEvidence(item)} disabled={!item.page}>
          <span><strong>{SOURCE_NAMES[item.source] || item.source || "PDF"}</strong><small>{item.page ? `第 ${item.page} 页` : "无页码"} · {String(item.value ?? item.raw_value ?? "")}</small></span>
          {item.page ? <Icon name="locate" size={18} /> : null}
        </button>
      ))}</div> : <div className="no-evidence">没有可定位证据</div>}
      {check.status === "finding" ? <div className="check-actions">
        <button className="primary" type="button" onClick={() => onDisposition("confirmed")}><Icon name="check" />确认问题</button>
        <button type="button" onClick={() => onDisposition("ignored")}><Icon name="close" />忽略</button>
      </div> : null}
    </div>
  );
}

function ProgressOverview({ progress }) {
  const units = progress?.units || [];
  const stages = progress?.stages || [];
  if (!units.length && !stages.length) return null;
  const done = units.filter((item) => ["completed", "partial_error", "extraction_failed"].includes(item.status)).length;
  return <div className="progress-overview">
    {units.length ? <><div><strong>已处理 {done}/{units.length} 个页面任务</strong></div><progress value={done} max={units.length} /></> : null}
    <div className="stage-chips">{stages.map((stage) => <span key={stage.stage_id || stage.label} className={stage.status}>{stage.label || stage.stage_id}</span>)}</div>
  </div>;
}

function LiveProgress({ job }) {
  const progress = typeof job?.progress === "number" ? job.progress : 0;
  const step = Number(job?.step) || 0;
  const total = Number(job?.total_steps) || 4;
  const label = job?.stage_label || JOB_STATUS[job?.stage] || "正在启动";
  return <div className="progress-overview live-progress" role="status" aria-live="polite">
    <div className="live-progress-heading"><strong>{label}</strong><span>{step ? `第 ${step}/${total} 步` : "准备中"} · {progress}%</span></div>
    <progress aria-label="审图进度" value={progress} max="100" />
    <small>{job?.detail || "正在准备审图任务"}</small>
  </div>;
}

function SummaryOverview({ summary }) {
  if (!summary?.headline) return null;
  return <div className="summary-overview"><strong>统一汇总</strong><p>{summary.headline}</p><small>问题 {summary.counts?.finding || 0} · 人工复核 {summary.counts?.review_required || 0} · 待补提取 {summary.counts?.extraction_failed || 0} · 缺少依据 {summary.counts?.unreviewable || 0} · 不适用 {summary.counts?.not_applicable || 0}</small>{summary.extraction_failures?.length ? <small className="failure-summary">提取失败：{summary.extraction_failures.map((item) => `${item.label} ${item.count}`).join(" · ")}</small> : null}</div>;
}

function PageMap({ profile, onPage }) {
  const specification = profile?.specification_pages || [];
  const drawings = profile?.drawings || [];
  if (!specification.length && !drawings.length) return null;
  return <div className="page-map"><h3>页面识别</h3><div>
    {specification.map((page) => <button key={`spec-${page}`} type="button" onClick={() => onPage(page)}>说明书 · {page}</button>)}
    {drawings.map((drawing, index) => <button key={`${drawing.role}-${drawing.page}-${index}`} type="button" onClick={() => onPage(drawing.page)}>{drawing.title || SOURCE_NAMES[drawing.role] || drawing.role} · {drawing.page}</button>)}
  </div></div>;
}

function RulesOverview() {
  const sections = Object.entries(CHECK_CATALOG.reduce((groups, item) => {
    (groups[item.section] ||= []).push(item);
    return groups;
  }, {}));
  return <section className="content-page"><div className="page-heading"><span>固定版本清单</span><h1>40 项检查范围</h1><p>按 PDF 内容分组展示；缺少页面、字段、证据或外部基准时，不会判定为通过。</p></div><div className="rules-sections">{sections.map(([section, items]) => <section className="rule-section" key={section}><header><h2>{section}</h2><span>{items.length} 项</span></header><div className="rules-grid">{items.map((item) => <article key={item.check_id}><span>{item.check_id}</span><h3>{item.title}</h3></article>)}</div></section>)}</div></section>;
}

function HistoryList({ onOpen }) {
  const [reviews, setReviews] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/reviews", { signal: controller.signal }).then(readJson).then((data) => setReviews(data.reviews || data || [])).catch((requestError) => { if (requestError.name !== "AbortError") setError(requestError.message); });
    return () => controller.abort();
  }, []);
  return <section className="content-page"><div className="page-heading"><span>本地保存</span><h1>审图历史</h1><p>重新打开可查看证据和处置状态。</p></div>
    {reviews === null ? <div className="empty-panel">加载中…</div> : reviews.length ? <div className="history-list">{reviews.map((item) => {
      const counts = item.status_counts || item.check_counts || {};
      return <button key={item.review_id} type="button" onClick={() => onOpen(item)}><span><strong>{item.filename}</strong><small>{item.created_at ? new Date(item.created_at).toLocaleString() : ""} · 问题 {counts.finding ?? item.finding_count ?? 0}</small></span><em className={item.status}>{JOB_STATUS[item.status] || item.status}</em></button>;
    })}</div> : <div className="empty-panel">还没有审图记录。</div>}
    {error ? <div className="form-error">{error}</div> : null}
  </section>;
}

export default function App() {
  const [reviewId, setReviewId] = useState(null);
  const [filename, setFilename] = useState("尚未上传 PDF");
  const [job, setJob] = useState(null);
  const [result, setResult] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [evidence, setEvidence] = useState(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [pageCount, setPageCount] = useState(0);
  const [zoom, setZoom] = useState(1.05);
  const [busy, setBusy] = useState(false);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState("");
  const [view, setView] = useState("review");
  const [filter, setFilter] = useState("all");
  const initializedRef = useRef(false);
  const checks = useMemo(() => result ? normalizeChecks(result) : [], [result]);
  const counts = useMemo(() => checks.reduce((all, check) => ({ ...all, [check.status]: (all[check.status] || 0) + 1 }), {}), [checks]);
  const filtered = filter === "all" ? checks : checks.filter((check) => check.status === filter);
  const grouped = filtered.reduce((groups, check) => {
    (groups[check.section] ||= []).push(check);
    return groups;
  }, {});
  const selected = filtered.find((check) => check.check_id === selectedId) || filtered[0] || null;

  useEffect(() => {
    if (!reviewId || !polling) return undefined;
    let disposed = false;
    let timeout;
    async function poll() {
      try {
        const nextJob = await fetch(`/api/reviews/${reviewId}`).then(readJson);
        if (disposed) return;
        setJob(nextJob);
        if (nextJob.result_available || nextJob.status === "completed") {
          const nextResult = await fetch(`/api/reviews/${reviewId}/results`).then(readJson);
          if (disposed) return;
          setResult(nextResult);
          const normalized = normalizeChecks(nextResult);
          setSelectedId((current) => normalized.some((item) => item.check_id === current) ? current : normalized[0]?.check_id || null);
          if (!initializedRef.current) {
            const firstEvidence = normalized.flatMap((item) => item.evidence).find((item) => item.page);
            const fallbackPage = nextResult.metadata?.profile?.drawings?.[0]?.page || nextResult.metadata?.profile?.specification_pages?.[0] || 1;
            setPageNumber(firstEvidence?.page || fallbackPage);
            setEvidence(firstEvidence || null);
            initializedRef.current = true;
          }
        }
        if (nextJob.status === "completed") { setBusy(false); setPolling(false); return; }
        if (nextJob.status === "failed") throw new Error(nextJob.error || "审图失败");
        timeout = window.setTimeout(poll, 800);
      } catch (requestError) {
        if (!disposed) { setError(requestError.message); setBusy(false); setPolling(false); }
      }
    }
    poll();
    return () => { disposed = true; window.clearTimeout(timeout); };
  }, [reviewId, polling]);

  async function startReview(file, userRequirements) {
    setBusy(true); setError(""); setResult(null); setJob(null); setEvidence(null); setPageCount(0); setSelectedId(null); initializedRef.current = false;
    const body = new FormData(); body.append("pdf_file", file); body.append("user_requirements", userRequirements);
    try {
      const payload = await fetch("/api/reviews", { method: "POST", body }).then(readJson);
      setFilename(file.name); setReviewId(payload.review_id); setJob(payload); setPolling(true);
    } catch (requestError) { setError(requestError.message); setBusy(false); }
  }

  function chooseCheck(check) {
    setSelectedId(check.check_id);
    const first = check.evidence.find((item) => item.page);
    if (first) { setEvidence(first); setPageNumber(first.page); }
  }

  async function setDisposition(disposition) {
    if (!selected || !reviewId) return;
    try {
      const updated = await fetch(`/api/reviews/${reviewId}/findings/${selected.check_id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ disposition }),
      }).then(readJson);
      const next = updated.check || updated.finding || updated;
      setResult((current) => ({ ...current, checks: normalizeChecks(current).map((item) => item.check_id === selected.check_id ? normalizeCheck(next, item) : item) }));
    } catch (requestError) { setError(requestError.message); }
  }

  async function openReview(item) {
    setBusy(true); setError("");
    try {
      const nextResult = await fetch(`/api/reviews/${item.review_id}/results`).then(readJson);
      const normalized = normalizeChecks(nextResult);
      setReviewId(item.review_id); setFilename(item.filename); setResult(nextResult); setJob({ status: "completed", progress: 100 }); setPolling(false);
      setSelectedId(normalized[0]?.check_id || null); setEvidence(null); setPageNumber(nextResult.metadata?.profile?.specification_pages?.[0] || 1); setView("review"); initializedRef.current = true;
    } catch (requestError) { setError(requestError.message); } finally { setBusy(false); }
  }

  function newReview() {
    setReviewId(null); setFilename("尚未上传 PDF"); setResult(null); setJob(null); setPolling(false); setEvidence(null); setSelectedId(null); setPageCount(0); setView("review"); setError(""); initializedRef.current = false;
  }

  const progressValue = typeof job?.progress === "number" ? job.progress : job?.progress?.percent || 0;
  const pdfUrl = reviewId ? `/api/reviews/${reviewId}/pdf` : null;
  return <div className="app-shell">
    <header className="topbar"><div className="brand">中集智能审图</div><div className="current-file"><Icon name="file" />{filename}</div><button className="primary" type="button" onClick={newReview}><Icon name="play" />新建审图</button></header>
    <aside className="nav-rail">
      <button className={view === "review" ? "active" : ""} type="button" onClick={() => setView("review")}><Icon name="file" /><span>审图任务</span></button>
      <button className={view === "history" ? "active" : ""} type="button" onClick={() => setView("history")}><Icon name="history" /><span>审图历史</span></button>
      <button className={view === "rules" ? "active" : ""} type="button" onClick={() => setView("rules")}><Icon name="rules" /><span>检查范围</span></button>
    </aside>
    {view === "history" ? <HistoryList onOpen={openReview} /> : view === "rules" ? <RulesOverview /> : <>
      <main className="workspace"><div className="viewer-toolbar">
        <button type="button" aria-label="上一页" onClick={() => setPageNumber((page) => Math.max(1, page - 1))}><Icon name="left" /></button>
        <div className="page-control"><input aria-label="当前页" value={pageNumber} onChange={(event) => setPageNumber(Math.min(pageCount || 1, Math.max(1, Number(event.target.value) || 1)))} /> / {pageCount || "—"}</div>
        <button type="button" aria-label="下一页" onClick={() => setPageNumber((page) => Math.min(pageCount || 1, page + 1))}><Icon name="right" /></button><span className="divider" />
        <button type="button" aria-label="缩小" onClick={() => setZoom((value) => Math.max(.5, value - .1))}><Icon name="minus" /></button><span>{Math.round(zoom * 100)}%</span><button type="button" aria-label="放大" onClick={() => setZoom((value) => Math.min(2, value + .1))}><Icon name="plus" /></button>
        {busy ? <span className="progress-label">{job?.stage_label || JOB_STATUS[job?.stage] || "正在启动"} · {progressValue}%</span> : null}
      </div>
      {pdfUrl ? <PdfViewer url={pdfUrl} pageNumber={pageNumber} zoom={zoom} evidence={evidence?.page === pageNumber ? evidence : null} onPageCount={setPageCount} /> : <div className="viewer-empty">上传 PDF 后在这里查看文档和图纸</div>}</main>
      <aside className="inspector"><div className="inspector-scroll"><div className="inspector-header"><h2>审图结果</h2><span>{busy ? `处理中 · ${progressValue}%` : `${checks.length} 项`}</span></div>
        {busy ? <LiveProgress job={job} /> : <SummaryOverview summary={result?.summary} />}
        <div className="status-tabs"><button className={filter === "all" ? "active" : ""} onClick={() => setFilter("all")} type="button">全部 {checks.length}</button>{Object.entries(STATUS).map(([key, meta]) => <button className={`${filter === key ? "active" : ""} ${key}`} key={key} onClick={() => setFilter(key)} type="button">{meta.label} {counts[key] || 0}</button>)}</div>
        <div className="result-columns"><section className="result-list-pane"><h3>检查项</h3><div className="check-list">{Object.entries(grouped).map(([section, items]) => <section className="check-group" key={section}><div className="check-group-title"><strong>{section}</strong><span>{items.length} 项</span></div>{items.map((check) => <button className={check.check_id === selected?.check_id ? "selected" : ""} key={check.check_id} type="button" onClick={() => chooseCheck(check)}><span className={`status-dot ${check.status}`} /><span><strong>{check.title}</strong><small>{check.check_id} · {DISPOSITION[check.user_disposition] || check.user_disposition}</small></span><Icon name="right" size={17} /></button>)}</section>)}</div></section>
          <section className="result-detail-pane"><h3>详细说明</h3><CheckDetail check={selected} onEvidence={(item) => { setEvidence(item); setPageNumber(item.page); }} onDisposition={setDisposition} /></section></div>
      </div><div className="inspector-fixed"><ProgressOverview progress={result?.progress} /><PageMap profile={result?.metadata?.profile} onPage={(page) => { setEvidence(null); setPageNumber(page); }} /></div></aside>
    </>}
    <footer className="statusbar"><span className={`mode-dot ${result?.run_mode || "idle"}`} />{result ? `${result.metadata?.provider === "codex_cli" ? "Codex CLI" : result.run_mode === "live" ? "Live" : result.run_mode || "本地"} · 规则版本 ${result.metadata?.rule_version || "—"}` : "等待上传"}</footer>
    {!reviewId && view === "review" ? <UploadDialog busy={busy} error={error} onSubmit={startReview} /> : null}{error && reviewId ? <div className="toast-error">{error}</div> : null}
  </div>;
}
