from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .review import ReviewPipeline, validate_pdf


DATA_DIR = Path(os.getenv("REVIEW_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()

app = FastAPI(title="PDF 智能审图", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class DispositionUpdate(BaseModel):
    disposition: str
    comment: str = ""


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _update_job(review_id: str, **changes: object) -> None:
    with LOCK:
        JOBS[review_id].update(changes)
        _write_json(DATA_DIR / review_id / "job.json", JOBS[review_id])


def _load_job(review_id: str) -> dict | None:
    if review_id in JOBS:
        return JOBS[review_id]
    path = DATA_DIR / review_id / "job.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
    return None


def run_review(review_id: str, filename: str, user_requirements: str = "") -> None:
    directory = DATA_DIR / review_id
    try:
        _update_job(review_id, status="running", stage="preparing", stage_label="准备审图", detail="正在启动审图任务", progress=1, step=1, total_steps=4)
        result = ReviewPipeline().run(
            directory / "original.pdf", filename, user_requirements,
            progress_callback=lambda progress: _update_job(review_id, status="running", **progress),
        )
        _write_json(directory / "result.json", result)
        _update_job(review_id, status="completed", stage="completed", stage_label="审图完成", detail="40 项检查结果已生成", progress=100, step=4, total_steps=4, result_available=True)
    except Exception as exc:
        _update_job(review_id, status="failed", stage="failed", stage_label="审图失败", detail="任务未能完成", progress=100, error=str(exc))


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/reviews", status_code=202)
async def submit_review(background_tasks: BackgroundTasks, pdf_file: UploadFile = File(...), user_requirements: str = Form("")) -> dict:
    data = await pdf_file.read()
    user_requirements = user_requirements.strip()
    if len(user_requirements) > 4000:
        raise HTTPException(status_code=400, detail="User requirements must be 4000 characters or fewer")
    try:
        validate_pdf(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    review_id = uuid.uuid4().hex
    directory = DATA_DIR / review_id
    directory.mkdir()
    filename = pdf_file.filename or "drawing.pdf"
    (directory / "original.pdf").write_bytes(data)
    _write_json(directory / "meta.json", {"review_id": review_id, "filename": filename, "user_requirements": user_requirements, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    job = {
        "review_id": review_id, "filename": filename, "status": "queued", "stage": "queued",
        "stage_label": "等待开始", "detail": "任务已进入队列", "progress": 0, "step": 0,
        "total_steps": 4, "result_available": False,
    }
    with LOCK:
        JOBS[review_id] = job
        _write_json(directory / "job.json", job)
    background_tasks.add_task(run_review, review_id, filename, user_requirements)
    return job


@app.get("/api/reviews/{review_id}")
def get_review(review_id: str) -> dict:
    job = _load_job(review_id)
    if not job:
        raise HTTPException(status_code=404, detail="Review not found")
    return job


def _history() -> dict:
    reviews = []
    for directory in sorted((item for item in DATA_DIR.iterdir() if item.is_dir()), key=lambda item: item.stat().st_mtime, reverse=True):
        meta_path, result_path = directory / "meta.json", directory / "result.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
        except (OSError, json.JSONDecodeError):
            continue
        job = _load_job(directory.name) or {}
        reviews.append({**meta, "status": job.get("status", "completed" if result else "unknown"), "progress": job.get("progress", 100 if result else 0), "finding_count": sum(item.get("status") == "finding" for item in result.get("checks", []))})
    return {"reviews": reviews[:50]}


@app.get("/api/reviews")
def list_reviews() -> dict:
    return _history()


@app.get("/api/history")
def history() -> dict:
    return _history()


@app.get("/api/reviews/{review_id}/results")
def get_results(review_id: str) -> dict:
    path = DATA_DIR / review_id / "result.json"
    if not path.exists():
        raise HTTPException(status_code=409, detail="Review is not complete")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/reviews/{review_id}/pdf")
def get_pdf(review_id: str) -> FileResponse:
    path = DATA_DIR / review_id / "original.pdf"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Review not found")
    return FileResponse(path, media_type="application/pdf", filename="drawing.pdf")


@app.patch("/api/reviews/{review_id}/findings/{check_id}")
def set_disposition(review_id: str, check_id: str, update: DispositionUpdate) -> dict:
    if update.disposition not in {"unreviewed", "confirmed", "ignored"}:
        raise HTTPException(status_code=400, detail="Invalid disposition")
    path = DATA_DIR / review_id / "result.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Result not found")
    result = json.loads(path.read_text(encoding="utf-8"))
    check = next((item for item in result.get("checks", []) if item["check_id"] == check_id), None)
    if not check:
        raise HTTPException(status_code=404, detail="Check not found")
    check["user_disposition"] = update.disposition
    check["comment"] = update.comment
    result["findings"] = [item for item in result["checks"] if item["status"] in {"finding", "review_required", "extraction_failed"}]
    _write_json(path, result)
    return check
