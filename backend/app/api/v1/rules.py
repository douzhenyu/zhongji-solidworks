"""Rules endpoints: list results / single detail / rerun."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import get_session, ok
from app.models import RuleResult
from app.schemas.common import ApiError
from app.services import task_service
from app.workers.worker import Job, Runner

router = APIRouter(tags=["rules"])

_runner: Runner | None = None


def set_runner(runner: Runner) -> None:
    global _runner
    _runner = runner


def _result_to_dict(row: RuleResult) -> dict:
    return {
        "rule_key": row.rule_key,
        "domain": row.domain,
        "title": row.title,
        "verdict": row.verdict,
        "engine": row.engine,
        "status": row.status,
        "is_starred": row.is_starred,
        "priority": row.priority,
        "evidence": row.evidence or [],
        "vlm_raw": row.vlm_raw,
        "conclusion": row.conclusion,
        "tokens_in": row.tokens_in,
        "tokens_out": row.tokens_out,
        "cost_cny": float(row.cost_cny) if row.cost_cny is not None else None,
        "latency_ms": row.latency_ms,
        "attempts": row.attempts,
        "error": row.error,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


@router.get("/projects/{project_id}/rules")
def list_rule_results(
    project_id: str,
    domain: str | None = Query(None),
    verdict: str | None = Query(None),
    session: Session = Depends(get_session),
) -> dict:
    _ensure_project(session, project_id)
    query = session.query(RuleResult).filter_by(project_id=project_id)
    filters: dict[str, str] = {}
    if domain:
        query = query.filter(RuleResult.domain == domain)
        filters["domain"] = domain
    if verdict:
        query = query.filter(RuleResult.verdict == verdict)
        filters["verdict"] = verdict
    rows = query.order_by(RuleResult.rule_key).all()
    return ok(
        {
            "items": [_result_to_dict(r) for r in rows],
            "total": len(rows),
            "filters_applied": filters,
        }
    )


@router.get("/projects/{project_id}/rules/{rule_key}")
def get_rule_result(
    project_id: str,
    rule_key: str,
    session: Session = Depends(get_session),
) -> dict:
    row = _load_rule(session, project_id, rule_key)
    return ok(_result_to_dict(row))


@router.post("/projects/{project_id}/rules/{rule_key}/rerun", status_code=202)
def rerun_rule(
    project_id: str,
    rule_key: str,
    session: Session = Depends(get_session),
) -> dict:
    result = task_service.rerun_rule(session, project_id, rule_key)
    session.commit()
    if _runner is not None:
        _runner.queue.put_nowait(Job(project_id=project_id, rule_key=rule_key))
    return ok(result)


# ------------------------------------------------------------------ helpers


def _ensure_project(session: Session, project_id: str) -> None:
    from app.models import Project

    if session.get(Project, project_id) is None:
        raise ApiError(404, "project not found", http_status=404)


def _load_rule(session: Session, project_id: str, rule_key: str) -> RuleResult:
    _ensure_project(session, project_id)
    row = (
        session.query(RuleResult)
        .filter_by(project_id=project_id, rule_key=rule_key)
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, f"rule {rule_key} not found", http_status=404)
    return row
