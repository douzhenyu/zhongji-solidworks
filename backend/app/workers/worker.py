"""Background worker: asyncio.Queue + Semaphore(3) + SQLite-backed state.

Consumes tasks submitted by the API layer, executes the 40 rules
(22 rule-engine + 18 VLM with concurrency limit), persists results and
emits job_events consumed by the SSE endpoint.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import get_logger
from app.models import Project, RuleResult
from app.services import task_service
from app.services.rule_engine import RULES, build_context, resolve_doc_anchor, run_rule
from app.services.vlm_client import VLMClient, VLMOutcome

logger = get_logger(__name__)


@dataclass
class Job:
    project_id: str
    rule_key: str | None = None  # None => full run


class Runner:
    def __init__(self, vlm_client: VLMClient | None = None) -> None:
        self.queue: asyncio.Queue[Job] = asyncio.Queue()
        self.vlm = vlm_client or VLMClient(settings)
        self._loop_task: asyncio.Task | None = None

    def start(self) -> None:
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._run_loop())

    async def _run_loop(self) -> None:
        while True:
            job = await self.queue.get()
            try:
                if job.rule_key is None:
                    await self.run_project(job.project_id)
                else:
                    await self.run_single(job.project_id, job.rule_key)
            except Exception as exc:  # noqa: BLE001
                logger.exception("job failed project=%s rule=%s", job.project_id, job.rule_key)
                self._mark_failed(job.project_id, str(exc)[:300])
            finally:
                self.queue.task_done()

    # ------------------------------------------------------------------ run

    async def run_project(self, project_id: str) -> None:
        ctx = await asyncio.to_thread(self._build_ctx, project_id)
        if ctx is None:
            self._mark_failed(project_id, "任务上下文构建失败（文件缺失）")
            return
        engine_rules = [r for r in RULES if r.source != "vlm"]
        vlm_rules = [r for r in RULES if r.source == "vlm"]

        for rule in engine_rules:
            outcome = await asyncio.to_thread(run_rule, ctx, rule)
            await asyncio.to_thread(self._persist_engine, project_id, rule, outcome)

        await asyncio.gather(*(self._run_vlm_rule(project_id, rule, ctx) for rule in vlm_rules))

        self._finish(project_id)

    async def run_single(self, project_id: str, rule_key: str) -> None:
        from app.services.rule_engine import rule_by_key

        ctx = await asyncio.to_thread(self._build_ctx, project_id)
        if ctx is None:
            self._mark_failed(project_id, "任务上下文构建失败")
            return
        rule = rule_by_key(rule_key)
        if rule is None:
            self._mark_rule_error(project_id, rule_key, f"unknown rule {rule_key}")
            return
        if rule.source == "vlm":
            await self._run_vlm_rule(project_id, rule, ctx)
        else:
            outcome = await asyncio.to_thread(run_rule, ctx, rule)
            await asyncio.to_thread(self._persist_engine, project_id, rule, outcome)

    # --------------------------------------------------------------- vlm

    async def _run_vlm_rule(self, project_id: str, rule, ctx) -> None:  # noqa: ANN001
        code = next((t for t in rule.target_files if t.startswith("000A22G1") or t == "trademark"), "")
        pdf_path = ctx.pdf_paths.get(code, "") if hasattr(ctx, "pdf_paths") else ""
        file_id = ctx.pdf_file_ids.get(code, "")
        if not pdf_path:
            outcome = VLMOutcome(
                verdict="skipped",
                status="skipped",
                conclusion=f"目标文件缺失，该项跳过（{rule.rule_key}）",
            )
            await asyncio.to_thread(self._persist_vlm, project_id, rule, outcome)
            return
        pages = [1]
        anchor = resolve_doc_anchor(ctx, (rule.params or {}).get("doc_anchor", ""))
        outcome = await self.vlm.call(
            prompt_id=(rule.params or {}).get("prompt_id", ""),
            rule_title=rule.title,
            pdf_path=pdf_path,
            pages=pages,
            doc_anchor=anchor,
            file_id=file_id,
        )
        await asyncio.to_thread(self._persist_vlm, project_id, rule, outcome)

    # ------------------------------------------------------------- persist

    def _build_ctx(self, project_id: str):
        session = SessionLocal()
        try:
            project = session.get(Project, project_id)
            if project is None:
                return None
            return build_context(session, project)
        finally:
            session.close()

    def _persist_engine(self, project_id: str, rule, outcome) -> None:  # noqa: ANN001
        session = SessionLocal()
        try:
            row = (
                session.query(RuleResult)
                .filter_by(project_id=project_id, rule_key=rule.rule_key)
                .one()
            )
            row.verdict = outcome.verdict
            row.status = "done"
            row.evidence = outcome.evidence
            row.conclusion = outcome.conclusion
            row.error = outcome.error
            row.started_at = datetime.now(timezone.utc)
            row.finished_at = datetime.now(timezone.utc)
            task_service.push_event(
                session, project_id, rule.rule_key, "rule_done",
                {"rule_key": rule.rule_key, "verdict": outcome.verdict, "engine": "rule"},
            )
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
            logger.exception("persist engine failed %s", rule.rule_key)
        finally:
            session.close()

    def _persist_vlm(self, project_id: str, rule, outcome) -> None:  # noqa: ANN001
        session = SessionLocal()
        try:
            row = (
                session.query(RuleResult)
                .filter_by(project_id=project_id, rule_key=rule.rule_key)
                .one()
            )
            row.verdict = outcome.verdict
            row.status = "done" if getattr(outcome, "status", "done") == "done" else "pending"
            row.evidence = outcome.evidence
            row.vlm_raw = outcome.vlm_raw
            row.conclusion = outcome.conclusion
            row.error = outcome.error
            row.tokens_in = outcome.tokens_in
            row.tokens_out = outcome.tokens_out
            row.cost_cny = outcome.cost_cny
            row.latency_ms = outcome.latency_ms
            row.finished_at = datetime.now(timezone.utc)
            task_service.push_event(
                session, project_id, rule.rule_key, "rule_done",
                {"rule_key": rule.rule_key, "verdict": outcome.verdict, "engine": "vlm"},
            )
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
            logger.exception("persist vlm failed %s", rule.rule_key)
        finally:
            session.close()

    def _finish(self, project_id: str) -> None:
        session = SessionLocal()
        try:
            task_service.finish_project(session, project_id, "completed")
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
            logger.exception("finish failed %s", project_id)
        finally:
            session.close()

    def _mark_failed(self, project_id: str, reason: str) -> None:
        session = SessionLocal()
        try:
            task_service.finish_project(session, project_id, "failed", reason)
            session.commit()
        finally:
            session.close()

    def _mark_rule_error(self, project_id: str, rule_key: str, error: str) -> None:
        session = SessionLocal()
        try:
            row = (
                session.query(RuleResult)
                .filter_by(project_id=project_id, rule_key=rule_key)
                .one_or_none()
            )
            if row:
                row.verdict = "error"
                row.status = "done"
                row.error = error
                row.finished_at = datetime.now(timezone.utc)
                task_service.push_event(
                    session, project_id, rule_key, "rule_done",
                    {"rule_key": rule_key, "verdict": "error", "engine": "rule"},
                )
            session.commit()
        finally:
            session.close()
