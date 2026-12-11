"""Projects endpoints: create/list/detail/start/events/report."""

from __future__ import annotations

import asyncio
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.api.v1.deps import get_session, ok, project_to_dict, project_with_files_to_dict
from app.models import JobEvent, Project, ProjectFile, RuleResult
from app.schemas.common import ApiError
from app.schemas.project import CreateProjectRequest
from app.services import task_service
from app.services.annotated_pdf import build_annotated_pdf
from app.workers.worker import Job, Runner

router = APIRouter(tags=["projects"])

_runner: Runner | None = None


def set_runner(runner: Runner) -> None:
    global _runner
    _runner = runner


@router.post("/projects", status_code=201)
def create_project(req: CreateProjectRequest) -> dict:
    project = task_service.create_project(req)
    return ok(project_to_dict(project))


@router.get("/projects")
def list_projects(
    session: Session = Depends(get_session),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> dict:
    total = session.query(Project).count()
    rows = (
        session.query(Project)
        .order_by(Project.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    items = []
    for project in rows:
        files = session.query(ProjectFile).filter_by(project_id=project.id).all()
        items.append(project_with_files_to_dict(project, files))
    return ok(
        {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
            "has_more": page * limit < total,
        }
    )


@router.get("/projects/{project_id}")
def get_project(project_id: str, session: Session = Depends(get_session)) -> dict:
    project, files = _load_project(session, project_id)
    detail = task_service.get_project_detail(session, project)
    return ok(
        {
            "project": project_with_files_to_dict(project, files),
            "summary": detail["summary"],
            "per_domain_summary": detail["per_domain_summary"],
        }
    )


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, session: Session = Depends(get_session)) -> dict:
    project, _ = _load_project(session, project_id)
    if project.status in ("running", "aggregating"):
        raise ApiError(4090, "任务正在执行，不能删除", http_status=409)
    session.delete(project)
    session.commit()
    return ok({"project_id": project_id, "deleted": True})


@router.post("/projects/{project_id}/start")
def start_project(project_id: str, session: Session = Depends(get_session)) -> dict:
    result = task_service.start_project(session, project_id)
    session.commit()
    if _runner is not None:
        _runner.queue.put_nowait(Job(project_id=project_id))
    return ok(result)


@router.get("/projects/{project_id}/events")
async def stream_events(
    project_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> StreamingResponse:
    resume_id = request.headers.get("last-event-id", "")
    last_id = int(resume_id) if resume_id.isdigit() else _last_event_id(session, project_id)

    async def event_stream():
        nonlocal last_id
        heartbeat_elapsed = 0.0
        while True:
            if await request.is_disconnected():
                break
            rows = (
                session.query(JobEvent)
                .filter(JobEvent.project_id == project_id, JobEvent.id > last_id)
                .order_by(JobEvent.id)
                .all()
            )
            for row in rows:
                payload = {"rule_key": row.rule_key, **row.payload}
                yield (
                    f"id: {row.id}\nevent: {row.event_type}\n"
                    f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                )
                last_id = row.id
                heartbeat_elapsed = 0.0
            if not rows:
                heartbeat_elapsed += 0.5
                if heartbeat_elapsed >= 30:
                    yield "event: heartbeat\ndata: {}\n\n"
                    heartbeat_elapsed = 0.0
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/projects/{project_id}/report", response_model=None)
def get_report(
    project_id: str,
    format: str = Query("md", pattern="^(md|json|pdf)$"),
    session: Session = Depends(get_session),
) -> dict | Response:
    project, files = _load_project(session, project_id)
    if format == "pdf":
        results = (
            session.query(RuleResult)
            .filter_by(project_id=project.id)
            .order_by(RuleResult.rule_key)
            .all()
        )
        content = build_annotated_pdf(project.name, files, results)
        filename = quote(f"审图批注-{project.name}.pdf")
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )
    return ok(task_service.report_data(session, project, format))


# ------------------------------------------------------------------ helpers


def _load_project(session: Session, project_id: str):
    project = session.get(Project, project_id)
    if project is None:
        raise ApiError(404, "project not found", http_status=404)
    files = session.query(ProjectFile).filter_by(project_id=project_id).all()
    return project, files


def _last_event_id(session: Session, project_id: str) -> int:
    row = (
        session.query(JobEvent.id)
        .filter_by(project_id=project_id)
        .order_by(JobEvent.id.desc())
        .first()
    )
    return row[0] if row else 0
