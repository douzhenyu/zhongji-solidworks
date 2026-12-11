"""Deterministic adapter between the shared parser and CIMC drawing evidence."""
import hashlib
import json
import math
from pathlib import PureWindowsPath
import shutil


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, document):
    with path.open('w', encoding='utf-8') as stream:
        json.dump(document, stream, ensure_ascii=False, allow_nan=False)


def meters(values):
    return [value / 1000 for value in values] if values is not None else None


def legacy_matrix(matrix):
    if matrix is None or len(matrix) == 0:
        return []
    if len(matrix) != 16 or tuple(matrix[12:]) != (0, 0, 0, 1) or not all(map(math.isfinite, matrix)):
        raise ValueError('Expected a finite affine 4x4 matrix')
    scale = math.hypot(*matrix[:3])
    determinant = (matrix[0] * (matrix[5]*matrix[10] - matrix[6]*matrix[9])
                   - matrix[1] * (matrix[4]*matrix[10] - matrix[6]*matrix[8])
                   + matrix[2] * (matrix[4]*matrix[9] - matrix[5]*matrix[8]))
    if not scale or not determinant:
        raise ValueError('Singular SolidWorks transform')
    # SolidWorks can represent a reflection using a negative uniform scale.
    scale = math.copysign(scale, determinant)
    return [matrix[i] / scale for i in (0, 4, 8, 1, 5, 9, 2, 6, 10)] + [
        matrix[3]/1000, matrix[7]/1000, matrix[11]/1000, scale, 0, 0, 0,
    ]


def transform_point(matrix, point, direction=False):
    return [sum(matrix[row + col] * point[col] for col in range(3)) +
            (0 if direction else matrix[row + 3]) for row in (0, 4, 8)]


def model_properties(model):
    properties = {}
    for prop in sorted(model.get('customProperties') or [], key=lambda row: row.get('scope') == 'configuration'):
        properties[prop['name'].casefold()] = prop
    return list(properties.values())


def component_record(occurrence, model):
    material = model.get('material') or {}
    thicknesses = (model.get('parametricFeatures') or {}).get('sheetMetal') or []
    return dict(occurrenceId=occurrence['occurrenceId'], name=occurrence['name'],
                path=model.get('relativePath'), referencedConfiguration=occurrence.get('configuration'),
                suppressionState=occurrence.get('suppressionState'), suppressed=occurrence['suppressed'],
                lightweight=occurrence.get('lightweight'), resolved=occurrence.get('resolved'),
                hidden=occurrence.get('hidden'), totalTransform=legacy_matrix(occurrence.get('transformToRoot')),
                documentType={'part': 1, 'assembly': 2}.get(model.get('documentType')),
                approximateAssemblyBoundsMm=flatten_box(occurrence.get('approxAssemblyBoundsMm')),
                materialName=material.get('name'), materialDatabase=material.get('database'),
                sheetMetalThicknesses=[dict(item, featureName=item.get('name')) for item in thicknesses],
                customProperties=model_properties(model), massProperties=model.get('massProperties'))


def flatten_box(box):
    if box is None:
        return None
    return dict(zip(('minX', 'minY', 'minZ', 'maxX', 'maxY', 'maxZ'), box['min'] + box['max']),
                center=box['center'], size=box['size'])


def adapt_drawing(drawing, models, assemblies, manifest, mates=()):
    diagnostics = list(drawing.get('diagnostics') or [])
    sheets = []
    components = []
    for sheet in drawing['sheets']:
        views = []
        for view in sheet['views']:
            result = dict(view, position=meters(view.get('positionSheetMm')), outline=meters(view.get('outlineSheetMm')),
                          modelToViewTransform=legacy_matrix(view.get('modelToViewTransform')),
                          modelToViewTransformMm=view.get('modelToViewTransform'))
            for key in ('annotations', 'notes', 'weldSymbols', 'dimensions', 'tables'):
                result[key] = []
                for item in view.get(key) or []:
                    row = dict(item, position=meters(item.get('positionSheetMm')))
                    if key in {'notes', 'weldSymbols'}:
                        row['leaders'] = [dict(leader, points=meters(leader.get('pointsSheetMm')))
                                          for leader in item.get('leaders') or []]
                    elif key == 'dimensions':
                        row['value'] = item.get('displayUnitValues')
                        row['leaders'] = [dict(points=meters(points)) for points in item.get('leadersSheetMm') or []]
                    elif key == 'tables' and max(item.get('totalRowCount') or 0, item.get('rowCount') or 0) > 2000:
                        diagnostics.append(dict(code='BOM_ROWS_TRUNCATED', view=view['name'], limit=2000))
                    result[key].append(row)
            views.append(result)
            root = assemblies.get(view.get('referencedModelKey'))
            if root:
                components.extend(dict(component_record(occ, models.get(occ.get('modelKey'), {})), viewName=view['name'])
                                  for occ in root['occurrences'])
        sheets.append(dict(sheet, views=views, widthMeters=sheet['widthMm']/1000, heightMeters=sheet['heightMm']/1000))
    source = next((row for row in manifest.get('files', []) if row['fileId'] == drawing.get('drawingId')), {})
    return dict(drawing, sheets=sheets, referencedComponents=components,
                sourcePath=source.get('relativePath'), documentType=3, documentTypeName='swDocDRAWING',
                solidWorksRevision=manifest.get('solidWorksRevision'), generatedAtUtc=manifest.get('generatedAtUtc'),
                viewOccurrences=[dict(viewName=row['viewName'], occurrenceId=row['occurrenceId']) for row in components],
                assemblyOccurrences=list({row['occurrenceId']: {key: row[key] for key in
                    ('occurrenceId', 'name', 'path', 'referencedConfiguration')} for row in components}.values()),
                mates=list(mates), diagnostics=diagnostics,
                parserDiagnostics=manifest.get('diagnostics') or [], missingReferences=(
                    manifest.get('missingReferences') or manifest.get('dependencyGraph', {}).get('missingReferences') or []))


def copy_pdf(bundle, drawing, destination):
    pdf = drawing.get('pdfExport') or {}
    expected = f"visuals/{drawing['drawingId']}.pdf"
    if not pdf.get('success') or pdf.get('relativePath') != expected:
        raise ValueError(f"PDF unavailable for {drawing['fileName']}")
    with (bundle / expected).open('rb') as stream:
        if stream.read(5) != b'%PDF-':
            raise ValueError('Invalid parser PDF')
        stream.seek(0)
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if pdf.get('sha256') != digest:
        raise ValueError('Parser PDF SHA-256 mismatch')
    shutil.copyfile(bundle / expected, destination)
    return dict(pdf, path=str(destination))
