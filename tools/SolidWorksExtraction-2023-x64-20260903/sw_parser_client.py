"""Client for the shared SolidWorks parser. POST retries only on explicit rejection."""
import http.client
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

OPTIONS = {
    'capabilities': dict(drawing_2d=True, drawing_pdf=True, drawing_visible_edges=False,
                         model_3d_meta=True, model_face_feature_map=False,
                         feature_params=['SheetMetal', 'Weldment'], assembly_tree_and_mates=True,
                         export_mesh=False, export_brep='step'),
    'runtime': dict(resolve_lightweight=True, use_cache=True),
}
JOB = re.compile(r'[0-9a-f]{32}')
MIN_PARSER_VERSION = (1, 1, 3)


def supported_version(version):
    return isinstance(version, str) and bool(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version)) and (
        tuple(map(int, version.split('.'))) >= MIN_PARSER_VERSION
    )


def bundle_path(name):
    path = PureWindowsPath(name)
    if (not path.parts or path.anchor or '..' in path.parts or '\\' in name
            or any(PureWindowsPath(p).is_reserved() for p in path.parts)
            or any(p.endswith(('.', ' ')) or re.search(r'[<>:"|?*\x00-\x1f]', p) for p in path.parts)):
        raise ValueError(f'Invalid bundle path: {name}')
    return Path(*path.parts)


class SwParserClient:
    def __init__(self, base_url=None):
        self.base_url = (base_url or os.getenv('SW_PARSER_BASE_URL') or 'https://shanghai.idc.matrixorigin.cn:30140').rstrip('/')
        self.timeout = int(os.getenv('SW_PARSER_TIMEOUT_SEC', '900'))
        if not 1 <= self.timeout <= 7200:
            raise ValueError('SW_PARSER_TIMEOUT_SEC must be between 1 and 7200')

    def _get(self, route, destination=None):
        for attempt in range(3):
            try:
                with urlopen(self.base_url + route, timeout=45) as response:
                    if destination is None:
                        return json.load(response)
                    with destination.open('wb') as stream:
                        shutil.copyfileobj(response, stream)
                    length = response.headers.get('Content-Length')
                    if length and destination.stat().st_size != int(length):
                        raise OSError('Incomplete bundle download')
                    return None
            except HTTPError as error:
                if error.code not in {429, 502, 503, 504} or attempt == 2:
                    raise
            except (OSError, http.client.IncompleteRead):
                if attempt == 2:
                    raise
            time.sleep(2 ** attempt)

    def health(self):
        health = self._get('/api/v1/health')
        if health.get('status') != 'ready' or not supported_version(health.get('parserVersion')):
            raise ValueError(f'Expected a ready sw-universal-parser 1.1.3 or later, got {health}')
        return health

    def submit(self, source):
        for attempt in range(3):
            try:
                with source.open('rb') as stream:
                    request = Request(self.base_url + '/api/v1/jobs', stream, method='POST', headers={
                        'Content-Type': 'application/zip', 'Content-Length': str(source.stat().st_size),
                        'X-Parser-Options': json.dumps(dict(OPTIONS, runtime=dict(OPTIONS['runtime'], timeout_sec=self.timeout))),
                    })
                    with urlopen(request, timeout=120) as response:
                        job_id = json.load(response)['id']
                if not JOB.fullmatch(job_id):
                    raise ValueError('Invalid parser job id')
                return job_id
            except HTTPError as error:
                if error.code not in {429, 503} or attempt == 2:
                    raise
                time.sleep(2 ** attempt)

    def wait(self, job_id, timeout=None):
        route = f'/api/v1/jobs/{job_id}'
        deadline = time.monotonic() + (timeout if timeout is not None else 4 * self.timeout + 60)
        while time.monotonic() < deadline:
            state = self._get(route)
            if state['status'] in {'completed', 'partial'}:
                return state
            if state['status'] not in {'queued', 'extracting', 'converting', 'unpacking', 'running', 'packaging'}:
                raise RuntimeError(f'Parser job {job_id}: {state}')
            time.sleep(2)
        raise TimeoutError(f'Parser job {job_id} did not finish before the deadline')

    def download(self, job_id, destination):
        target = destination.parent / 'parser-bundle.zip'
        self._get(f'/api/v1/jobs/{job_id}/bundle', target)
        with ZipFile(target) as archive:
            entries = archive.infolist()
            if len(entries) > 30000 or sum(info.file_size for info in entries) > 12 * 1024**3:
                raise ValueError('Parser bundle is too large')
            manifest = json.loads(archive.read('manifest.json'))
            if (not supported_version(manifest.get('parserVersion')) or manifest.get('status') not in {'COMPLETE', 'PARTIAL'}
                    or not isinstance(manifest.get('files'), list) or not isinstance(manifest.get('dependencyGraph'), dict)):
                raise ValueError('Unexpected parser manifest')
            names = set()
            for info in entries:
                path = bundle_path(info.filename)
                if not info.is_dir():
                    key = str(path).casefold()
                    if key in names:
                        raise ValueError(f'Duplicate bundle member: {path}')
                    names.add(key)
                    output = destination / path
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as reader, output.open('xb') as writer:
                        shutil.copyfileobj(reader, writer)
        return manifest
