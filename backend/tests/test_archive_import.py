from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app.main import app


def archive(entries):
    output = BytesIO()
    with ZipFile(output, 'w') as bundle:
        for name, content in entries.items():
            bundle.writestr(name, content)
    return output.getvalue()


def test_mixed_zip_only_sends_cad_and_retains_separated_files(tmp_path, monkeypatch):
    from app.api.v1 import archive_imports
    from app.services import archive_import

    monkeypatch.setattr(archive_imports, 'import_root', lambda: tmp_path)

    def convert(folder, state, base_url):
        with ZipFile(folder / 'cad.zip') as bundle:
            assert set(bundle.namelist()) == {'工程/drawing.SLDDRW', '工程/parts/model.SLDPRT'}
        state['convertedCount'] = 3

    monkeypatch.setattr(archive_import, 'adapter_results', convert)
    data = archive({'工程/drawing.SLDDRW': b'drawing', '工程/parts/model.SLDPRT': b'part',
                    '工程/说明书.docx': b'manual', '工程/旧图.dwg': b'unsupported'})
    with TestClient(app) as client:
        response = client.post('/api/v1/archive-imports', content=data, headers={'Content-Type': 'application/zip'})
        assert response.status_code == 202
        route = '/api/v1/archive-imports/' + response.json()['data']['id']
        state = client.get(route).json()['data']
        assert state['status'] == 'completed'
        assert state['drawingCount'] == 1 and state['cadCount'] == 2
        assert [item['kind'] for item in state['files']] == ['docx']
        assert state['excludedFiles'] == ['工程/旧图.dwg']
        with ZipFile(BytesIO(client.get(route + '/separated').content)) as bundle:
            assert set(bundle.namelist()) == {'工程/说明书.docx', '工程/旧图.dwg'}


def test_archive_rejects_traversal_without_importing_files(tmp_path, monkeypatch):
    from app.api.v1 import archive_imports

    monkeypatch.setattr(archive_imports, 'import_root', lambda: tmp_path)
    with TestClient(app) as client:
        response = client.post('/api/v1/archive-imports', content=archive({'../escape.docx': b'bad'}),
                               headers={'Content-Type': 'application/zip'})
        route = '/api/v1/archive-imports/' + response.json()['data']['id']
        state = client.get(route).json()['data']
        assert state['status'] == 'failed' and state['files'] == []
        assert not list(tmp_path.rglob('escape.docx'))
