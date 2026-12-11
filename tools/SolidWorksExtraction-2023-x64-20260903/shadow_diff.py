"""Compare two CIMC three-piece directories and optionally execute the existing 40-rule worker."""
import argparse
import asyncio
from collections import Counter, defaultdict
import hashlib
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile

from bundle_to_cimc_api import read_json, write_json

KINDS = ('api.json', 'spatial.json', 'api.pdf')
KEYS = ('notes', 'weldSymbols', 'dimensions', 'tables', 'annotations')


def index(directory):
    result = {}
    for api in sorted(directory.rglob('*_api.json')):
        code = api.name.split('_', 1)[0]
        if code in result:
            raise ValueError(f'Duplicate drawing {code} in {directory}')
        stem = api.name[:-len('api.json')]
        files = tuple(api.with_name(stem + kind) for kind in KINDS)
        if all(path.is_file() for path in files):
            result[code] = files
    return result


def keyed(values, field):
    return {item.get(field): item for item in values}


def metrics(values):
    return dict(samples=len(values), mean=statistics.fmean(values) if values else None,
                median=statistics.median(values) if values else None, max=max(values, default=None))


def different(a, b, path='', counts=None):
    if counts is None:
        counts = Counter()
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            if key not in a or key not in b:
                counts[path + '/' + key] += 1
            else:
                different(a[key], b[key], path + '/' + key, counts)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            counts[path + '/#length'] += 1
        for left, right in zip(a, b):
            different(left, right, path + '[]', counts)
    elif a != b:
        counts[path] += 1
    return counts


def compare(old, new):
    a, s, apdf = old
    b, t, bpdf = new
    a, b, s, t = map(read_json, (a,b,s,t))
    views = lambda drawing: [view for sheet in drawing['sheets'] for view in sheet['views']]
    counts = lambda drawing: dict(sheets=len(drawing['sheets']), views=len(views(drawing)),
        properties=len(drawing.get('customProperties', [])), referencedComponents=len(drawing.get('referencedComponents', [])),
        **{key: sum(len(view.get(key) or []) for view in views(drawing)) for key in KEYS})
    legacy_views, new_views = (keyed(views(drawing),'name') for drawing in (a,b))
    positions, calibrated, position_outliers = [], [], []
    for name in legacy_views.keys() & new_views.keys():
        for kind in ('notes','weldSymbols','dimensions','tables'):
            old_rows = legacy_views[name].get(kind, [])
            new_rows = new_views[name].get(kind, [])
            if kind != 'tables':
                lookup = defaultdict(list)
                def identity(row):
                    return row.get('annotationName'), row.get('selectionName'), row.get('dimensionFullName')
                for row in new_rows:
                    lookup[identity(row)].append(row)
                row_pairs = ((row, lookup[identity(row)].pop(0) if lookup[identity(row)] else {}) for row in old_rows)
            else:
                row_pairs = zip(old_rows, new_rows)
            for left,right in row_pairs:
                if left.get('position') and right.get('position'):
                    delta = math.dist(left['position'][:2],right['position'][:2])*72/.0254
                    positions.append(delta)
                    if delta > .1:
                        position_outliers.append(dict(view=name, kind=kind, annotation=left.get('annotationName'), deltaPt=delta))
    for sheet in b['sheets']:
        cal = (sheet.get('pdfCalibration') or {})
        transform = cal.get('sheetMmToPdfPt')
        if not transform:
            continue
        sx,sy,tx,ty = transform
        for view in sheet['views']:
            for kind in ('notes','weldSymbols','dimensions','tables'):
                for row in view.get(kind) or []:
                    if row.get('positionSheetMm'):
                        x,y = row['positionSheetMm'][:2]
                        calibrated.append(math.dist((x*72/25.4,y*72/25.4),
                            (sx*x+tx,cal['pdfSizePt'][1]-(sy*y+ty))))
    components_a,components_b = (keyed(doc['components'],'name') for doc in (s,t))
    legacy_mates,new_mates = ({row['key'].casefold(): row for row in doc['mates']} for doc in (s,t))
    mate_a,mate_b = legacy_mates.keys(),new_mates.keys()
    mate_params = []
    for key in mate_a & mate_b:
        def endpoints(mate):
            return sorted(mate['entities'], key=lambda item: (item.get('componentId') or '').casefold())
        for left,right in zip(endpoints(legacy_mates[key]),endpoints(new_mates[key])):
            a_params,b_params = left.get('entityParametersAssembly') or [],right.get('entityParametersAssembly') or []
            if len(a_params) >= 3 and len(b_params) >= 3:
                mate_params.append(math.dist(a_params[:3],b_params[:3])*1000)
    def pair_index(doc):
        return {tuple(sorted((row['nameA'],row['nameB']))): row for row in doc['pairRelations']}
    pa,pb = map(pair_index,(s,t))
    both = pa.keys() & pb.keys()
    numeric = lambda x: isinstance(x,(int,float)) and not isinstance(x,bool)
    distance = [abs(pa[k]['exactMinimumDistanceMm']-pb[k]['exactMinimumDistanceMm']) for k in both
                if all(numeric(row[k].get('exactMinimumDistanceMm')) for row in (pa,pb))]
    def classifications(field):
        values = Counter((str(pa[k].get(field)), str(pb[k].get(field))) for k in both)
        known = [(pa[k][field], pb[k][field]) for k in both
                 if isinstance(pa[k].get(field), bool) and isinstance(pb[k].get(field), bool)]
        return dict(samples=len(both), agreement=sum(v for (a,b),v in values.items() if a==b)/len(both) if both else None,
                    knownSamples=len(known), knownAgreement=sum(a==b for a,b in known)/len(known) if known else None,
                    transitions={f'{a}->{b}': v for (a,b),v in sorted(values.items())})
    volume_samples = [(pa[k]['interfering'], pb[k]['interferenceVolumeMm3']) for k in both
                      if isinstance(pa[k].get('interfering'), bool) and numeric(pb[k].get('interferenceVolumeMm3'))]
    epsilon_sweep = {str(epsilon): sum(old == (volume > epsilon) for old,volume in volume_samples)
                     for epsilon in (0, 1e-8, 1e-6, 1e-4, 1e-2, 1)}
    def projection_error():
        errors = []
        for key in both:
            for seam in pa[key].get('seamCandidates', []):
                if not all(seam.get(field) for field in ('startAssemblyMm','endAssemblyMm')):
                    continue
                candidates = []
                for new_seam in pb[key].get('seamCandidates', []):
                    for reverse in (False,True):
                        ends = ('end','start') if reverse else ('start','end')
                        error = max(math.dist(seam[old+'AssemblyMm'],new_seam[new+'AssemblyMm']) for old,new in zip(('start','end'),ends))
                        candidates.append((error,new_seam,ends))
                best = min(candidates,key=lambda item:item[0],default=None)
                if best is None or best[0] > .05:
                    continue
                new_views = keyed(best[1]['viewProjections'],'viewName')
                for view in seam.get('viewProjections', []):
                    if view['viewName'] in new_views:
                        other = new_views[view['viewName']]
                        errors.extend(math.dist(view[old+'SheetMm'],other[new+'SheetMm']) for old,new in zip(('start','end'),best[2]))
        return metrics(errors)
    match = components_a.keys() & components_b.keys()
    return dict(sourceHashMatch=a['sourceSha256']==b['sourceSha256'],
                spatialStrategies={'legacy': s.get('pairAnalysisStrategy'), 'unified': t.get('pairAnalysisStrategy')},
                apiCounts=dict(legacy=counts(a),unified=counts(b)), apiFieldDifferences=different(a,b),
                annotationPositionDifferencePt=metrics(positions), annotationPositionOutliers=position_outliers,
                calibratedHighlightOffsetPt=metrics(calibrated),
                pdfHashes=[hashlib.sha256(path.read_bytes()).hexdigest() for path in (apdf,bpdf)],
                components=dict(old=len(components_a),new=len(components_b),matched=len(match),
                    matrixError=metrics([max(abs(x-y) for x,y in zip(components_a[k]['transformToRoot'],components_b[k]['transformToRoot']))
                         for k in match if components_a[k].get('transformToRoot') and components_b[k].get('transformToRoot')]),
                    materialDifferences=sorted(k for k in match if (components_a[k].get('materialName') or '')!=(components_b[k].get('materialName') or '')),
                    thicknessDifferences=sorted(k for k in match if sorted(x['thicknessMm'] for x in components_a[k].get('sheetMetalThicknesses',[])) !=
                                                  sorted(x['thicknessMm'] for x in components_b[k].get('sheetMetalThicknesses',[])))),
                mates=dict(legacy=len(mate_a),unified=len(mate_b),matched=len(mate_a&mate_b),legacyOnly=sorted(mate_a-mate_b),
                           unifiedOnly=sorted(mate_b-mate_a), endpointPositionErrorMm=metrics(mate_params)),
                pairs=dict(legacy=len(pa),unified=len(pb),matched=len(both),legacyCoverage=len(both)/len(pa) if pa else None,
                    legacyOnly=sorted(pa.keys()-pb.keys()),unifiedOnly=sorted(pb.keys()-pa.keys()),
                    classification={field:classifications(field) for field in ('adjacent','touching','interfering')},
                    minimumDistanceErrorMm=metrics(distance),seamCountError=metrics([abs(pa[k].get('seamSegmentCount',0)-pb[k].get('seamSegmentCount',0)) for k in both]),
                    seamLengthErrorMm=metrics([abs(pa[k].get('totalSeamLengthMm',0)-pb[k].get('totalSeamLengthMm',0)) for k in both]),
                    projectedEndpointErrorMm=projection_error(),distanceStatuses=Counter(row['distanceStatus'] for row in pb.values()),
                    geometryDiagnostics=Counter(message for row in pb.values() for message in row.get('diagnostics',[])),
                    interferenceEpsilonMm3=t.get('interferenceVolumeEpsilonMm3'),
                    epsilonCalibration=dict(samples=len(volume_samples), matching=epsilon_sweep,
                        positiveLegacySamples=sum(old for old,_ in volume_samples)),
                    observedInterferenceVolumesMm3=sorted(row['interferenceVolumeMm3'] for row in pb.values() if (row.get('interferenceVolumeMm3') or 0)>0)),
                spatialFieldDifferences=different(s,t), spatialDiagnostics=t.get('diagnostics'),
                parserDiagnostics=b.get('parserDiagnostics'), missingReferences=b.get('missingReferences'))


def run_rules(legacy, unified, directory):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(DB_PATH=str(Path(temp)/'audit.db'), PNG_CACHE_DIR=str(Path(temp)/'cache'),
                          VLM_DRY_RUN='1', TRADEMARK_VLM_PROVIDER='openai', STANDARDS_LIVE_LOOKUP='0')
        from app.core.db import engine, SessionLocal
        from app.models.base import Base
        from app.models.project import ProjectFile
        from app.models.rule import RuleResult
        from app.schemas.project import CreateProjectRequest
        from app.services.task_service import create_project
        from app.workers.worker import Runner
        Base.metadata.create_all(engine)

        def run(index, name):
            files = [dict(kind=kind,path=str(path.resolve())) for rows in index.values()
                     for kind,path in zip(('api_json','spatial','pdf'),rows)]
            files.extend([dict(kind='docx',path=str(next(directory.glob('*.docx')).resolve())),
                          dict(kind='trademark',path=str(next(directory.glob('CIMC20GP*.pdf')).resolve()))])
            req = CreateProjectRequest(name=name,files=files,customer_inputs=dict(
                tech_req='外部颜色 RAL 9016，板厚 4.0mm，质保 5 年，商标材质 FRP', new_material='',
                revision_reason=dict(type='标准更新',other_text='')))
            pid = create_project(req).id
            asyncio.run(Runner().run_project(pid))
            with SessionLocal() as session:
                file_map = {row.id: Path(row.path).name for row in session.query(ProjectFile).filter_by(project_id=pid)}
                def anchors(row):
                    return [dict(file=file_map.get(item.get('file_id'),'') ,page=item.get('page'),rect=item.get('rect'),
                                 side=item.get('side'),type=item.get('type')) for item in row.evidence or []]
                return {row.rule_key: dict(verdict=row.verdict or 'pending',status=row.status,anchors=anchors(row),
                            conclusion=row.conclusion) for row in session.query(RuleResult).filter_by(project_id=pid)}
        try:
            a,b = run(legacy,'Legacy'),run(unified,'Unified')
            assert len(a)==len(b)==40
            return dict(mode='identical inputs and dry-run VLM, live standards disabled', count=40,
                        results={k:dict(legacy=a[k],unified=b[k],verdictMatch=a[k]['verdict']==b[k]['verdict'],
                                       anchorsMatch=a[k]['anchors']==b[k]['anchors']) for k in sorted(a)})
        finally:
            engine.dispose()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy',type=Path,required=True)
    parser.add_argument('--unified',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--run-rules',action='store_true')
    parser.add_argument('--timings',type=Path)
    parser.add_argument('--legacy-front-rerun',type=Path)
    parser.add_argument('--front-unified',type=Path)
    args=parser.parse_args()
    old,new=map(index,(args.legacy,args.unified))
    codes=sorted(old.keys()&new.keys())
    if not codes:
        raise ValueError('No shared drawing codes to compare')
    report=dict(status='pending-review', legacyOnly=sorted(old.keys()-new.keys()), unifiedOnly=sorted(new.keys()-old.keys()),
                drawings={code:compare(old[code],new[code]) for code in codes},
                timings=read_json(args.timings) if args.timings else None)
    if args.legacy_front_rerun and args.front_unified:
        fresh_old, fresh_new = map(index,(args.legacy_front_rerun,args.front_unified))
        if '000A22G1F' in fresh_old and '000A22G1F' in fresh_new:
            report['frontSameRulesRerun'] = compare(fresh_old['000A22G1F'],fresh_new['000A22G1F'])
        timing = args.legacy_front_rerun / 'timing.json'
        if timing.exists():
            report['legacyFrontRerunTiming'] = read_json(timing)
    if args.run_rules:
        report['ruleComparison']=run_rules(old,old|{code:new[code] for code in codes},args.legacy)
        report['ruleComparison']['unifiedReplacementCodes']=codes
        results = report['ruleComparison']['results'].values()
        report['ruleComparison']['verdictMatches'] = sum(row['verdictMatch'] for row in results)
        report['ruleComparison']['anchorMatches'] = sum(row['anchorsMatch'] for row in results)
    write_json(args.output,report)


if __name__=='__main__':
    main()
