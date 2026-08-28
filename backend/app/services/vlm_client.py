"""VLM adapter: DashScope OpenAI-compatible mode (qwen-vl-max).

- Semaphore(3) concurrency (SPEC section 4)
- temperature 0, forced JSON output, parse-fail retry <=2 (backoff 3s/9s)
- 429 rate-limit exponential backoff
- PDF pages rendered to PNG at 150 DPI with long edge <= 2200px
- VLM_DRY_RUN=1 returns a deterministic mock; missing key returns skipped
"""

from __future__ import annotations

import asyncio
import base64
import time
from dataclasses import dataclass, field

import pymupdf as fitz
from openai import AsyncOpenAI, RateLimitError

from app.core.config import Settings
from app.core.logging import get_logger
from app.services.prompts import build_prompt, extract_json_payload

logger = get_logger(__name__)

VLM_PRICE_IN_PER_M = 2.0  # CNY per 1M input tokens (qwen-vl-max estimate)
VLM_PRICE_OUT_PER_M = 6.0  # CNY per 1M output tokens

ALLOWED_VERDICTS = {"pass", "fail", "warning"}


@dataclass
class VLMOutcome:
    verdict: str = "error"  # pass/fail/warning/skipped/error
    conclusion: str = ""
    evidence: list[dict] = field(default_factory=list)
    vlm_raw: dict | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_cny: float = 0.0
    latency_ms: int = 0
    error: str | None = None
    status: str = "done"  # done/skipped/error


@dataclass
class RenderedPage:
    page: int
    png_b64: str


def render_pdf_pages(path: str, pages: list[int], dpi: int = 150, max_long_edge: int = 2200) -> list[RenderedPage]:
    """Render selected PDF pages to PNG (base64). Runs in threadpool by caller."""
    rendered: list[RenderedPage] = []
    with fitz.open(path) as pdf:
        for page_no in pages:
            if page_no < 1 or page_no > pdf.page_count:
                continue
            page = pdf[page_no - 1]
            rect = page.rect
            scale = min(1.0, max_long_edge / max(rect.width, rect.height))
            zoom = (dpi / 72.0) * scale
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            rendered.append(
                RenderedPage(page=page_no, png_b64=base64.b64encode(pix.tobytes("png")).decode())
            )
    return rendered


class VLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._semaphore = asyncio.Semaphore(settings.vlm_concurrency)
        self._client: AsyncOpenAI | None = None

    @property
    def configured(self) -> bool:
        return bool(self.settings.dashscope_api_key)

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(
                base_url=self.settings.vlm_base_url,
                api_key=self.settings.dashscope_api_key,
                timeout=60.0,
            )
        return self._client

    async def _chat_once(self, prompt: str, images: list[RenderedPage]) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for img in images:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{img.png_b64}"},
                }
            )
        response = await self._get_client().chat.completions.create(
            model=self.settings.vlm_model,
            messages=[{"role": "user", "content": content}],
            temperature=self.settings.vlm_temperature,
            response_format={"type": "json_object"},
        )
        return response.choices[0].message.content or ""

    async def call(
        self,
        prompt_id: str,
        rule_title: str,
        pdf_path: str,
        pages: list[int],
        doc_anchor: str = "",
        file_id: str = "",
    ) -> VLMOutcome:
        if not self.configured and not self.settings.vlm_dry_run:
            return VLMOutcome(
                verdict="skipped",
                status="skipped",
                error="VLM API key 未配置，该项已跳过（需人工复核）",
                conclusion="VLM API key 未配置，跳过",
            )
        prompt = build_prompt(prompt_id, rule_title, doc_anchor)
        if self.settings.vlm_dry_run:
            await asyncio.sleep(0.05)  # simulate latency
            return self._mock(prompt_id, pdf_path, pages)
        return await self._call_real(prompt, pdf_path, pages, file_id)

    def _mock(self, prompt_id: str, pdf_path: str, pages: list[int]) -> VLMOutcome:
        """Deterministic dry-run result for tests and key-less demos."""
        page = pages[0] if pages else 1
        raw = {"mock": True, "prompt_id": prompt_id, "model": self.settings.vlm_model}
        return VLMOutcome(
            verdict="warning",
            conclusion="VLM dry-run 模拟结果：未调用真实模型，需人工复核",
            evidence=[
                {
                    "type": "pdf",
                    "page": page,
                    "rect": None,
                    "text": f"[VLM dry-run 模拟输出] prompt_id={prompt_id}，未真实读图（{pdf_path.split('/')[-1]} 第 {page} 页）",
                }
            ],
            vlm_raw=raw,
            status="done",
            latency_ms=50,
        )

    async def _call_real(self, prompt: str, pdf_path: str, pages: list[int], file_id: str) -> VLMOutcome:
        rendered = await asyncio.to_thread(render_pdf_pages, pdf_path, pages, self.settings.page_render_dpi)
        if not rendered:
            return VLMOutcome(verdict="skipped", status="skipped", error="PDF 页渲染失败", conclusion="PDF 页渲染失败")
        async with self._semaphore:
            start = time.monotonic()
            backoff = self.settings.vlm_retry_backoff_s
            last_error: str | None = None
            for attempt in range(self.settings.vlm_max_attempts):
                try:
                    text = await self._chat_once(prompt, rendered)
                    raw = extract_json_payload(text)
                    return self._finalize(raw, rendered, file_id, start, attempt + 1)
                except RateLimitError:
                    last_error = "VLM 限速(429)"
                    delay = min(60.0, 5.0 * (2**attempt))
                    logger.warning("vlm 429 backoff %ss (attempt %s)", delay, attempt + 1)
                    await asyncio.sleep(delay)
                except ValueError as exc:  # JSON parse failure -> retry with backoff
                    last_error = f"VLM 返回解析失败: {exc}"
                    if attempt < len(backoff):
                        logger.warning("vlm parse retry in %ss (attempt %s)", backoff[attempt], attempt + 1)
                        await asyncio.sleep(backoff[attempt])
                except Exception as exc:  # noqa: BLE001
                    last_error = f"VLM 调用失败: {type(exc).__name__}: {exc}"
                    if attempt < len(backoff):
                        await asyncio.sleep(backoff[attempt])
            latency = int((time.monotonic() - start) * 1000)
            return VLMOutcome(
                verdict="error",
                status="error",
                error=last_error,
                conclusion="VLM 调用失败，需人工复核",
                latency_ms=latency,
            )

    def _finalize(
        self,
        raw: dict,
        rendered: list[RenderedPage],
        file_id: str,
        start: float,
        attempts: int,
    ) -> VLMOutcome:
        verdict = str(raw.get("verdict", "warning")).lower()
        if verdict not in ALLOWED_VERDICTS:
            verdict = "warning"
        evidence: list[dict] = []
        for item in raw.get("evidence", []) or []:
            evidence.append(
                {
                    "type": "pdf",
                    "file_id": file_id or None,
                    "page": int(item.get("page") or 1),
                    "rect": item.get("rect") or None,
                    "text": str(item.get("text", ""))[:400],
                }
            )
        usage = raw.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        cost = (tokens_in * VLM_PRICE_IN_PER_M + tokens_out * VLM_PRICE_OUT_PER_M) / 1_000_000
        return VLMOutcome(
            verdict=verdict,
            conclusion=str(raw.get("conclusion", ""))[:400],
            evidence=evidence,
            vlm_raw=raw,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_cny=round(cost, 6),
            latency_ms=int((time.monotonic() - start) * 1000),
            status="done",
        )
