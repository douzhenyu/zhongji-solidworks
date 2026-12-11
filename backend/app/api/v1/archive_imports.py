"""Upload and poll ZIP/RAR imports without blocking project creation requests."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import FileResponse

from app.api.v1.deps import ok
from app.core.config import settings
from app.schemas.common import ApiError
from app.services.archive_import import MAX_UPLOAD, run_import, save

router = APIRouter(prefix='/archive-imports', tags=['archive imports'])


def import_root() -> Path:
    return settings.db_path.resolve().parent / 'output' / 'archive-imports'


def import_folder(import_id: str) -> Path:
    if not re.fullmatch(r'[0-9a-f]{32}', import_id):
        raise ApiError(4040, '导入任务不存在', 404)
    folder = import_root() / import_id
    if not (folder / 'state.json').is_file():
        raise ApiError(4040, '导入任务不存在', 404)
    return folder


@router.post('', status_code=202)
async def create_import(request: Request, background: BackgroundTasks) -> dict:
    suffix = {'application/zip': '.zip', 'application/vnd.rar': '.rar'}.get(request.headers.get('content-type'))
    if suffix is None:
        raise ApiError(4001, '请选择 ZIP 或 RAR 压缩包', 415)
    size = request.headers.get('content-length')
    if size and (not size.isascii() or not size.isdigit() or len(size) > 9 or int(size) > MAX_UPLOAD):
        raise ApiError(4001, '压缩包不能超过 500 MiB', 413)
    import_id = uuid4().hex
    folder = import_root() / import_id
    folder.mkdir(parents=True)
    upload = folder / 'upload'
    total = 0
    try:
        with upload.open('wb') as output:
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_UPLOAD:
                    raise ApiError(4001, '压缩包不能超过 500 MiB', 413)
                output.write(chunk)
            if not total:
                raise ApiError(4001, '压缩包为空')
    except BaseException:
        upload.unlink(missing_ok=True)
        folder.rmdir()
        raise
    state = dict(id=import_id, status='queued', files=[], directFiles=[], excludedFiles=[], conversionFailures=[],
                 cadCount=0, drawingCount=0, convertedCount=0, hasSeparated=False)
    save(folder, state)
    base_url = (os.getenv('CIMC_CAD_BASE_URL') or 'http://127.0.0.1:8767').rstrip('/')
    background.add_task(run_import, folder, suffix, base_url, state)
    return ok(state)


@router.get('/{import_id}')
def get_import(import_id: str) -> dict:
    return ok(json.loads((import_folder(import_id) / 'state.json').read_bytes()))


@router.get('/{import_id}/separated')
def separated(import_id: str) -> FileResponse:
    folder = import_folder(import_id)
    state = json.loads((folder / 'state.json').read_bytes())
    if not state['hasSeparated']:
        raise ApiError(4040, '没有可下载的分离文件', 404)
    return FileResponse(folder / 'separated.zip', media_type='application/zip', filename='separated-files.zip')
