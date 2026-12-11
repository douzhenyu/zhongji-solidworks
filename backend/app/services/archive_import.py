"""Split uploaded drawing archives and import the CIMC adapter's result."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tarfile
import time
from pathlib import Path, PureWindowsPath
from threading import Timer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile

from app.services.indexer import infer_code

MAX_UPLOAD = 500 * 1024**2
MAX_EXPANDED = 8 * 1024**3
CAD = {'.slddrw', '.sldasm', '.sldprt'}
KINDS = {'_api.pdf': 'pdf', '_api.json': 'api_json', '_spatial.json': 'spatial'}
logger = logging.getLogger(__name__)


def safe_path(name: str) -> Path:
    path = PureWindowsPath(name)
    if (not path.parts or path.anchor or any(
        part == '..' or part.endswith(('.', ' ')) or PureWindowsPath(part).is_reserved()
        or re.search(r'[<>:"|?*\x00-\x1f]', part) for part in path.parts
    )):
        raise ValueError(f'压缩包包含无效路径：{name}')
    return Path(*path.parts)


def save(folder: Path, state: dict) -> None:
    temporary = folder / 'state.tmp'
    temporary.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
    temporary.replace(folder / 'state.json')


def files_in(archive_path: Path, suffix: str):
    if suffix == '.zip':
        with ZipFile(archive_path) as archive:
            for item in archive.infolist():
                if item.is_dir():
                    continue
                if (item.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('压缩包包含符号链接')
                name = item.filename
                if not item.flag_bits & 0x800:
                    try:
                        name = name.encode('cp437').decode('utf-8')
                    except UnicodeError:
                        pass
                with archive.open(item) as source:
                    yield name, item.file_size, source
        return
    tar = shutil.which('bsdtar') or (shutil.which('tar') if os.name == 'nt' else None)
    if not tar:
        raise ValueError('服务器需要安装 bsdtar 才能导入 RAR')
    # Stream a TAR representation. Paths are checked before any member is written.
    with subprocess.Popen([tar, '-cf', '-', '@' + str(archive_path)], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        timeout = Timer(180, process.kill)
        timeout.start()
        try:
            with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
                for item in archive:
                    if item.isdir():
                        continue
                    if not item.isfile():
                        raise ValueError('压缩包包含链接或非普通文件')
                    with archive.extractfile(item) as source:
                        yield item.name, item.size, source
            if process.wait(timeout=15):
                raise ValueError('RAR 解包失败，文件可能已损坏或加密')
        finally:
            timeout.cancel()
            if process.poll() is None:
                process.kill()


def direct_kind(path: Path) -> str | None:
    name = path.name.lower()
    if path.suffix.lower() == '.docx':
        return 'docx'
    if name.endswith('.pdf') and ('商标' in name or '26a' in name or 'cimc20gp' in name):
        return 'trademark'
    return next((kind for suffix, kind in KINDS.items() if name.endswith(suffix) and infer_code(path.name, kind)), None)


def split(folder: Path, suffix: str, state: dict) -> None:
    seen = set()
    expanded = 0
    count = 0
    with (ZipFile(folder / 'cad.zip', 'w', ZIP_DEFLATED, compresslevel=1) as cad,
          ZipFile(folder / 'separated.zip', 'w', ZIP_DEFLATED, compresslevel=1) as other):
        for name, size, source in files_in(folder / 'upload', suffix):
            expanded += size
            count += 1
            if expanded > MAX_EXPANDED or count > 20000:
                raise ValueError('压缩包超过解包大小或文件数限制')
            path = safe_path(name)
            if '__MACOSX' in path.parts or path.name.startswith('._'):
                continue
            key = path.as_posix().casefold()
            if key in seen:
                raise ValueError(f'压缩包含重复路径：{path}')
            seen.add(key)
            extension = path.suffix.lower()
            if extension in CAD:
                with cad.open(path.as_posix(), 'w', force_zip64=True) as output:
                    shutil.copyfileobj(source, output)
                state['cadCount'] += 1
                state['drawingCount'] += extension == '.slddrw'
                continue
            kind = direct_kind(path)
            if kind:
                target = folder / 'originals' / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                state['files'].append({'kind': kind, 'path': str(target)})
                state['directFiles'].append(path.as_posix())
                with other.open(path.as_posix(), 'w', force_zip64=True) as output, target.open('rb') as reader:
                    shutil.copyfileobj(reader, output)
            else:
                state['excludedFiles'].append(path.as_posix())
                with other.open(path.as_posix(), 'w', force_zip64=True) as output:
                    shutil.copyfileobj(source, output)


def adapter_results(folder: Path, state: dict, base_url: str) -> None:
    cad = folder / 'cad.zip'
    with cad.open('rb') as stream:
        request = Request(base_url + '/api/v1/jobs', stream, method='POST', headers={
            'Content-Type': 'application/zip', 'Content-Length': str(cad.stat().st_size),
        })
        with urlopen(request, timeout=120) as response:
            job = json.load(response)
    job_id = job['id']
    if not re.fullmatch(r'[0-9a-f]{32}', job_id):
        raise ValueError('CAD 服务返回无效任务编号')
    state['cadJobId'] = job_id
    save(folder, state)
    route = base_url + '/api/v1/jobs/' + job_id
    deadline = time.monotonic() + 3600
    while True:
        with urlopen(route, timeout=30) as response:
            status = json.load(response)
        if status.get('processed') != state.get('processedDrawings'):
            state['processedDrawings'] = status.get('processed', 0)
            save(folder, state)
        if status['status'] in {'completed', 'partial', 'failed'}:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError('CAD 转换等待超时')
        time.sleep(3)
    state['conversionFailures'] = [row['drawing'] for row in status['files'] if row['status'] == 'failed']
    if status['status'] == 'failed':
        raise ValueError(status.get('error') or 'CAD 服务没有生成图纸')
    download = folder / 'result.zip'
    with urlopen(route + '/bundle', timeout=120) as response, download.open('wb') as output:
        shutil.copyfileobj(response, output)
    imported = {}
    with ZipFile(download) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED:
            raise ValueError('CAD 结果包超过解包大小限制')
        for item in archive.infolist():
            if item.is_dir() or item.filename == 'manifest.json':
                continue
            path = safe_path(item.filename)
            kind = direct_kind(path)
            if kind not in KINDS.values():
                continue
            key = (kind, infer_code(path.name, kind))
            if key in imported:
                raise ValueError(f'CAD 结果包含重复图号和类型：{path.name}')
            target = folder / 'converted' / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)
            imported[key] = {'kind': kind, 'path': str(target)}
    complete = {code for _, code in imported if all((kind, code) in imported for kind in KINDS.values())}
    incomplete = {code for _, code in imported} - complete
    state['conversionFailures'].extend(sorted(incomplete))
    imported = {key: value for key, value in imported.items() if key[1] in complete}
    if not imported:
        raise ValueError('CAD 服务没有生成可登记的图纸三件套')
    state['files'] = [item for item in state['files']
                      if (item['kind'], infer_code(item['path'], item['kind'])) not in imported]
    state['files'].extend(imported.values())
    state['convertedCount'] = len(imported)


def run_import(folder: Path, suffix: str, base_url: str, state: dict) -> None:
    try:
        try:
            split(folder, suffix, state)
        except Exception:
            state['files'] = []
            raise
        state['hasSeparated'] = bool(state['directFiles'] or state['excludedFiles'])
        if state['drawingCount']:
            state['status'] = 'converting'
            save(folder, state)
            adapter_results(folder, state, base_url)
        elif state['cadCount']:
            raise ValueError('包内有 SolidWorks 零件或装配体，但缺少 .SLDDRW 工程图')
        if not state['files']:
            raise ValueError('压缩包中没有可用于审图的文件')
        state['status'] = 'partial' if state['conversionFailures'] else 'completed'
    except HTTPError as error:
        state.update(status='partial' if state['files'] else 'failed', error=f'CAD 服务请求失败（HTTP {error.code}）')
    except Exception as error:
        if not isinstance(error, (ValueError, TimeoutError)):
            logger.exception('Archive import failed: %s', folder.name)
        state.update(status='partial' if state['files'] else 'failed', error=str(error))
    finally:
        save(folder, state)
        (folder / 'upload').unlink(missing_ok=True)
        (folder / 'cad.zip').unlink(missing_ok=True)
