"""SolidWorks-compatible assembly evidence derived from STEP and the parser bundle."""
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor, TimeoutError
from concurrent.futures.process import BrokenProcessPool
import hashlib
import math
import multiprocessing
import os
import time
from pathlib import PureWindowsPath
from contextlib import ExitStack

from bundle_to_cimc_api import component_record, flatten_box, legacy_matrix, meters, transform_point


def root_occurrences(root_key, assemblies, models):
    rows = assemblies[root_key]['occurrences']
    by_id = {row['occurrenceId']: row for row in rows}
    ids = {}
    root_name = PureWindowsPath(models[root_key]['relativePath']).stem
    for row in sorted(rows, key=lambda item: item['depth']):
        parent = by_id.get(row['parentOccurrenceId'])
        parent_id = ids[parent['occurrenceId']] if parent else None
        parent_model = models.get(parent['modelKey'], {}) if parent else {}
        assembly_name = PureWindowsPath(parent_model.get('relativePath') or root_name).stem
        segment = row['name'].rsplit('/', 1)[-1] + '@' + assembly_name
        ids[row['occurrenceId']] = (parent_id + '/' if parent_id else '') + segment
    return rows, ids


def expand_mates(root_key, assemblies, models):
    root, ids = root_occurrences(root_key, assemblies, models)
    root_by_name = {row['name']: row for row in root}
    unique = {}
    diagnostics = []
    visited = set()

    def visit(key, instance=None):
        identity = key, instance['occurrenceId'] if instance else None
        if identity in visited:
            return
        visited.add(identity)
        source = assemblies[key]
        root_name = PureWindowsPath(models[key]['relativePath']).stem
        root_endpoint = hashlib.sha256(f'{key}|{root_name}'.lower().encode()).hexdigest()[:24]
        local = {row['occurrenceId']: row for row in source['occurrences']}
        for mate in source['mates']:
            if mate.get('suppressed'):
                continue
            entities = []
            leaves = []
            unresolved = []
            for entity in mate['entities']:
                occurrence = local.get(entity['occurrenceId'])
                prefix = instance['name'] + '/' if instance else ''
                main = root_by_name.get(prefix + occurrence['name']) if occurrence else None
                is_root = entity['occurrenceId'] == root_endpoint
                if entity['occurrenceId'] and main is None and not is_root:
                    unresolved.append(dict(code='MATE_ENDPOINT_UNRESOLVED', mate=mate.get('name'),
                                           occurrenceId=entity['occurrenceId']))
                if main and not main['suppressed'] and main['leaf']:
                    leaves.append(main['name'])
                endpoint_id = ''
                if main:
                    # GetMates exposes names relative to the owning assembly.
                    endpoint_id = ids[main['occurrenceId']].split('/')[-len(occurrence['name'].split('/')):]
                    endpoint_id = '/'.join(endpoint_id)
                point, direction = entity.get('pointAssemblyMm'), entity.get('directionAssembly')
                # IMateEntity2.EntityParams in the legacy payload uses the owning assembly's frame.
                # The explicit Mm fields below carry main-root coordinates for spatial consumers.
                local_parameters = (meters(point) or []) + (direction or []) + (meters(entity.get('radiiMm')) or [])
                if instance and instance.get('transformToRoot'):
                    matrix = instance['transformToRoot']
                    point = transform_point(matrix, point) if point is not None else None
                    direction = transform_point(matrix, direction, True) if direction is not None else None
                    if direction and math.hypot(*direction):
                        norm = math.hypot(*direction)
                        direction = [x / norm for x in direction]
                entities.append(dict(componentId=endpoint_id, componentName=occurrence['name'] if occurrence else root_name if is_root else None,
                                     componentPath=models.get(main['modelKey'], {}).get('relativePath') if main else models[key]['relativePath'] if is_root else None,
                                     componentOccurrenceId=main['occurrenceId'] if main else instance['occurrenceId'] if is_root and instance else None,
                                     referenceType=entity['referenceType'], pointAssemblyMm=point, directionAssembly=direction,
                                     entityParametersAssembly=local_parameters))
            if not leaves:
                continue
            diagnostics.extend(unresolved)
            parts = sorted((item['componentId'] for item in entities), key=str.casefold)
            dedup = (mate.get('typeName') or '') + '|' + '|'.join(parts)
            unique.setdefault(dedup.casefold(), dict(key=dedup, type=mate.get('type'), typeName=mate.get('typeName'),
                                                    alignment=mate.get('alignment'), entities=entities,
                                                    owningModelKey=key,
                                                    owningOccurrenceId=instance['occurrenceId'] if instance else None))
        for row in source['occurrences']:
            if row['leaf'] or row['suppressed'] or row['modelKey'] not in assemblies:
                continue
            name = (instance['name'] + '/' if instance else '') + row['name']
            if name in root_by_name:
                visit(row['modelKey'], root_by_name[name])

    visit(root_key)
    return sorted(unique.values(), key=lambda mate: mate['key'].casefold()), diagnostics


def candidate_pairs(components, config):
    leaves = sorted((row for row in components if row['leaf'] and not row['suppressed'] and row['assemblyBoundsMm']),
                    key=lambda row: row['id'].casefold())
    potential = len(leaves) * (len(leaves) - 1) // 2
    if config is None:
        return potential, [(a, b, [], []) for i, a in enumerate(leaves) for b in leaves[i+1:]], []
    limit = config.get('maxCandidatePairs', 0) or 500
    if limit < 0:
        limit = 500
    unique, coverage = {}, []
    if not config.get('candidateGroups'):
        coverage.append(dict(ruleId='__RULESET__', process=None, leftCandidateCount=len(leaves),
                             rightCandidateCount=len(leaves), potentialPairCount=potential,
                             configuredLimit=config.get('maxCandidatePairs', 0), generatedPairCount=0,
                             status='NOT_COVERED', reasonCode='NO_CANDIDATE_GROUPS_CONFIGURED'))
    exclusions = [x.casefold() for x in config.get('mechanicalFastenerExclusionPathContains', []) if x]
    text = {row['id']: '|'.join(str(row.get(key) or '') for key in ('id', 'name', 'path')).casefold() for row in leaves}
    for group in config.get('candidateGroups', []):
        matches = []
        for field in ('componentAPathContains', 'componentBPathContains'):
            terms = [x.casefold() for x in group.get(field, []) if x]
            matches.append([row for row in leaves if not any(x in text[row['id']] for x in exclusions)
                            and any(x in text[row['id']] for x in terms)])
        left, right = matches
        rule_limit = group.get('maxPairs', 0)
        rule_limit = rule_limit if rule_limit > 0 else limit
        count = 0
        for a in left:
            for b in right:
                if a is b:
                    continue
                first, second = sorted((a, b), key=lambda row: row['id'].casefold())
                pair = unique.setdefault((first['id'], second['id']), (first, second, [], []))
                if group.get('id') and group['id'] not in pair[2]:
                    pair[2].append(group['id'])
                    count += 1
                if group.get('process') and group['process'] not in pair[3]:
                    pair[3].append(group['process'])
                if count >= rule_limit or len(unique) >= limit:
                    break
            if count >= rule_limit or len(unique) >= limit:
                break
        coverage.append(dict(ruleId=group.get('id'), process=group.get('process'), leftCandidateCount=len(left),
                             rightCandidateCount=len(right), potentialPairCount=len(left)*len(right),
                             configuredLimit=rule_limit, generatedPairCount=count,
                             status='COVERED' if count else 'NOT_COVERED',
                             reasonCode=None if count else ('NO_COMPONENT_A_MATCH' if not left else
                                                            'NO_COMPONENT_B_MATCH' if not right else 'NO_DISTINCT_PAIR')))
        if len(unique) >= limit:
            break
    pairs = sorted(unique.values(), key=lambda pair: '|'.join(x['id'] for x in pair[:2]).casefold())
    return potential, pairs, coverage


def box_gap(a, b):
    return math.hypot(*(max(0, b['min'+axis]-a['max'+axis], a['min'+axis]-b['max'+axis]) for axis in 'XYZ'))


def axis_relation(a, b, tolerance):
    result = {}
    for axis, less, greater in zip('XYZ', ('LEFT_OF', 'BELOW', 'BEHIND'), ('RIGHT_OF', 'ABOVE', 'IN_FRONT_OF')):
        low = b['min'+axis]-a['max'+axis]
        high = a['min'+axis]-b['max'+axis]
        result[axis.lower()] = 'A_'+less+'_B' if low > tolerance else 'A_'+greater+'_B' if high > tolerance else 'OVERLAP_OR_TOUCH'
        result['gap'+axis+'mm'] = max(0, low, high)
        result['overlap'+axis+'mm'] = max(0, min(a['max'+axis], b['max'+axis])-max(a['min'+axis], b['min'+axis]))
    return result


PROTOTYPES = OrderedDict()
MOVED = OrderedDict()
STEP_FAILURES = {}
STEP_WARNINGS = {}


def check_step_size(actual, expected):
    if not actual or not all(math.isfinite(x) and x >= 0 for x in actual) or max(actual) <= 0:
        raise ValueError('STEP has empty bounds')
    for a, b in zip(actual, expected or []):
        ratio = max(a, b) / min(a, b) if min(a, b) > 0 else math.inf
        if (ratio > 1.1 and abs(a-b) > 20) or (500 <= ratio <= 2000):
            raise ValueError(f'STEP bounds {actual} do not agree with model bounds {expected}')
    if expected and any(abs(a-b) > .1 for a,b in zip(actual, expected)):
        return f'STEP exact bounds {actual} differ from approximate model bounds {expected}'


def shape_box(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    values = box.CornerMin().Coord() + box.CornerMax().Coord()
    return dict(zip(('minX','minY','minZ','maxX','maxY','maxZ'), values),
                center=[(a+b)/2 for a,b in zip(values[:3], values[3:])],
                size=[b-a for a,b in zip(values[:3], values[3:])])


def transformed(shape, matrix):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    transform = gp_Trsf()
    transform.SetValues(*matrix[:12])
    return BRepBuilderAPI_Transform(shape, transform, True).Shape()


def shape_for(spec):
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    occurrence, key, path, matrix, expected = spec
    if occurrence in MOVED:
        MOVED.move_to_end(occurrence)
        return MOVED[occurrence]
    if not path or not matrix:
        raise ValueError('STEP or occurrence transform missing')
    if key in STEP_FAILURES:
        raise ValueError(STEP_FAILURES[key])
    if key not in PROTOTYPES:
        try:
            reader = STEPControl_Reader()
            if reader.ReadFile(path) != IFSelect_RetDone or not reader.TransferRoots():
                raise ValueError(f'Cannot read STEP for model {key}')
            shape = reader.OneShape()
            size = shape_box(shape)['size']
            warning = check_step_size(size, expected)
            if warning:
                STEP_WARNINGS[key] = warning
        except Exception as error:
            STEP_FAILURES[key] = str(error)
            raise
        PROTOTYPES[key] = shape
    shape = transformed(PROTOTYPES[key], matrix)
    MOVED[occurrence] = shape
    if len(MOVED) > 16:
        MOVED.popitem(last=False)
    return shape


def topology(shape, kind):
    from OCP.TopExp import TopExp_Explorer
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def closest(a, b):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    result = BRepExtrema_DistShapeShape(a, b)
    if not result.IsDone() or not result.NbSolution():
        raise ValueError('B-Rep distance has no solution')
    return result.Value(), list(result.PointOnShape1(1).Coord()), list(result.PointOnShape2(1).Coord())


def face_contact(a, b, tolerance):
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
    from OCP.TopoDS import TopoDS

    def faces(shape):
        for index, item in enumerate(topology(shape, TopAbs_FACE)):
            face = TopoDS.Face(item)
            surface = BRepAdaptor_Surface(face)
            if surface.GetType() == GeomAbs_Plane:
                normal = list(surface.Plane().Axis().Direction().Coord())
                if face.Orientation() == TopAbs_REVERSED:
                    normal = [-x for x in normal]
                props = GProp_GProps()
                BRepGProp.SurfaceProperties_s(face, props)
                yield index, face, normal, shape_box(face), props.Mass()

    right = list(faces(b))
    results = []
    for ai, af, an, ab, aa in faces(a):
        for bi, bf, bn, bb, ba in right:
            dot = sum(x*y for x,y in zip(an,bn))
            if abs(dot) < 0.9999 or box_gap(ab,bb) > tolerance:
                continue
            small, large = (af,bf) if aa <= ba else (bf,af)
            vertices = {}
            for item in topology(small, TopAbs_VERTEX):
                vertex = TopoDS.Vertex(item)
                point = BRep_Tool.Pnt_s(vertex)
                vertices[tuple(round(x, 6) for x in point.Coord())] = vertex
            if len(vertices) < 3 or any(closest(vertex, large)[0] > tolerance for vertex in vertices.values()):
                continue
            area = min(aa,ba)
            results.append(dict(faceIndexA=ai, faceIndexB=bi, surfaceTypeA='Plane', surfaceTypeB='Plane',
                                areaAmm2=aa, areaBmm2=ba, normalA=an, normalB=bn, normalDot=dot,
                                estimatedOverlapAreaMm2=area, coverageOfFaceA=area/aa if aa else 0,
                                coverageOfFaceB=area/ba if ba else 0,
                                orientation='OPPOSING' if dot < 0 else 'SAME_DIRECTION',
                                overlapMethod='CONTAINED_COPLANAR_FACE_MIN_AREA', evidence='STEP B-Rep'))
    return results


def seams(a, b, tolerance):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.GCPnts import GCPnts_AbscissaPoint
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopoDS import TopoDS
    result = {}

    def add(item, index, other=None):
        curve = BRepAdaptor_Curve(TopoDS.Edge(item))
        kind = curve.GetType()
        if other is not None and kind != GeomAbs_Line:
            return
        u, v = curve.FirstParameter(), curve.LastParameter()
        length = GCPnts_AbscissaPoint.Length_s(curve, u, v)
        if length < 0.1:
            return
        points = [curve.Value(u), curve.Value(v)]
        start, end = (list(point.Coord()) for point in points)
        key = tuple(sorted(tuple(round(coord/0.01) for coord in point) for point in (start,end)))
        if key in result:
            return
        if other is not None:
            bounds = shape_box(item)
            vertices = [BRepBuilderAPI_MakeVertex(point).Vertex() for point in points]
            if not any(box_gap(bounds, face_bounds) <= tolerance and
                       all(closest(vertex, face)[0] <= tolerance for vertex in vertices)
                       for face, face_bounds in other):
                return
        result[key] = dict(edgeIndex=index, curveType=str(kind).split('.')[-1], lengthMm=length,
                           evidence='edge-face' if other is not None else 'section',
                           startAssemblyMm=start, endAssemblyMm=end)

    section = BRepAlgoAPI_Section(a,b)
    if not section.IsDone():
        raise ValueError('STEP section failed')
    for index, edge in enumerate(topology(section.Shape(), TopAbs_EDGE)):
        add(edge,index)
    for first, second in ((a,b),(b,a)):
        faces = [(face,shape_box(face)) for face in topology(second, TopAbs_FACE)]
        for index, edge in enumerate(topology(first, TopAbs_EDGE)):
            add(edge,index,faces)
    return list(result.values())


def analyze_geometry(a, b, tolerance, volume_epsilon):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    distance, p, q = closest(a,b)
    interfering, volume, interference_status = False, 0.0, 'OK'
    interference_bounds = None
    diagnostics = []
    if distance <= tolerance:
        try:
            common = BRepAlgoAPI_Common(a,b)
            if not common.IsDone():
                raise ValueError('STEP common failed')
            props = GProp_GProps()
            for solid in topology(common.Shape(), TopAbs_SOLID):
                BRepGProp.VolumeProperties_s(solid, props)
                volume += abs(props.Mass())
            interfering = volume > volume_epsilon
            if interfering:
                interference_bounds = shape_box(common.Shape())
        except Exception as error:
            interfering, volume, interference_status = None, None, 'FAILED'
            diagnostics.append(str(error))
    adjacent = distance <= 1 + tolerance or interfering is True
    touching = None if interfering is None else not interfering and distance <= tolerance
    contacts, segments = [], []
    contact_status = seam_status = 'NOT_APPLICABLE'
    if adjacent:
        try:
            contacts = face_contact(a,b,tolerance)
            contact_status = 'OK'
        except Exception as error:
            contact_status = 'FAILED'
            diagnostics.append(str(error))
        try:
            segments = seams(a,b,tolerance)
            seam_status = 'OK'
        except Exception as error:
            seam_status = 'FAILED'
            diagnostics.append(str(error))
    return dict(exactMinimumDistanceMm=distance, closestPointAAssemblyMm=p, closestPointBAssemblyMm=q,
                distanceStatus='OK', distanceMethod='BRepExtrema_DistShapeShape', geometryStatus='exact-step',
                adjacent=adjacent, touching=touching, interfering=interfering, interferenceVolumeMm3=volume,
                interferenceBoundsMm=interference_bounds,
                interferenceStatus=interference_status, interferenceMethod='BRepAlgoAPI_Common', contactStatus=contact_status,
                seamStatus=seam_status, seamReasonCode=('GEOMETRY_COMPUTATION_FAILED' if seam_status == 'FAILED' else
                    'PAIR_NOT_ADJACENT' if not adjacent else 'NO_QUALIFYING_SEAM_GEOMETRY' if not segments else None),
                contactFaces=contacts, seamCandidates=segments, seamSegmentCount=len(segments),
                totalSeamLengthMm=sum(s['lengthMm'] for s in segments), diagnostics=diagnostics)


def geometry_work(task):
    kind, first, second, setting = task
    shape = shape_for(first)
    if kind == 'box':
        return shape_box(shape), shape_box(transformed(shape, second)) if second else None, STEP_WARNINGS.get(first[1])
    return analyze_geometry(shape, shape_for(second), *setting)


def geometry_results(tasks, workers, timeout, pools=None):
    if not tasks:
        return
    if pools is None:
        with ExitStack() as stack:
            yield from geometry_results(tasks, workers, timeout, (stack, {}))
        return
    # One in-flight pair per worker makes the deadline independent of executor queue time.
    stack, executors = pools
    pending = {}
    next_task = 0

    def schedule(slot):
        nonlocal next_task
        if next_task >= len(tasks):
            return
        if slot not in executors:
            executors[slot] = stack.enter_context(ProcessPoolExecutor(1, mp_context=multiprocessing.get_context('spawn')))
        pending[next_task] = slot, executors[slot].submit(geometry_work, tasks[next_task]), time.monotonic() + timeout
        next_task += 1

    for slot in range(min(workers,len(tasks))):
        schedule(slot)
    for index in range(len(tasks)):
        slot, future, deadline = pending.pop(index)
        try:
            result = future.result(timeout=max(0, deadline - time.monotonic()))
        except (TimeoutError, BrokenProcessPool) as error:
            pool = executors.pop(slot)
            # Python 3.12 has no terminate_workers API. Stop only the isolated worker.
            for process in list((pool._processes or {}).values()):
                process.terminate()
            pool.shutdown(wait=True, cancel_futures=True)
            result = error
        except Exception as error:
            result = error
        schedule(slot)
        yield result


def project_segment(segment, views):
    projections = []
    for view in views:
        matrix, outline = view.get('modelToViewTransform'), view.get('outlineSheetMm')
        if not matrix:
            continue
        start, end = (transform_point(matrix, segment[key]) for key in ('startAssemblyMm','endAssemblyMm'))
        def within(point):
            return bool(outline and outline[0] <= point[0] <= outline[2] and outline[1] <= point[1] <= outline[3])
        projections.append(dict(viewName=view['name'], viewUniqueName=view.get('uniqueName'), startSheetMm=start,
                                endSheetMm=end, projectedLengthMm=math.dist(start,end),
                                startWithinOutline=within(start), endWithinOutline=within(end)))
    return projections


def analyze(bundle, drawing, models, assemblies, config, *, tolerance=0.05, distance_limit=25,
            workers=None, timeout=None, volume_epsilon=None):
    with ExitStack() as stack:
        return _analyze(bundle, drawing, models, assemblies, config, tolerance, distance_limit,
                        workers, timeout, volume_epsilon, (stack, {}))


def _analyze(bundle, drawing, models, assemblies, config, tolerance, distance_limit, workers, timeout,
             volume_epsilon, pools):
    workers = workers if workers is not None else int(os.getenv('CIMC_OCP_WORKERS', '4'))
    timeout = timeout if timeout is not None else float(os.getenv('CIMC_OCP_PAIR_TIMEOUT', '90'))
    volume_epsilon = volume_epsilon if volume_epsilon is not None else float(os.getenv('CIMC_OCP_VOLUME_EPSILON_MM3', '0.000001'))
    if workers < 1 or not math.isfinite(timeout) or timeout <= 0 or not math.isfinite(volume_epsilon) or volume_epsilon < 0:
        raise ValueError('Invalid offline geometry settings')
    all_views = [view for sheet in drawing['sheets'] for view in sheet['views']]
    root_key = next((view.get('referencedModelKey') for view in all_views if view.get('referencedModelKey') in assemblies), None)
    if root_key is None:
        raise ValueError('Drawing has no resolved assembly view')
    views = [view for view in all_views if view.get('referencedModelKey') == root_key]
    reference = views[0]
    rows, ids = root_occurrences(root_key, assemblies, models)
    components = []
    specs = {}
    for row in rows:
        model = models.get(row.get('modelKey'), {})
        component = component_record(row, model)
        identity = ids[row['occurrenceId']]
        box = flatten_box(row.get('approxAssemblyBoundsMm'))
        if row['suppressed']:
            box = None
        components.append(dict(component, id=identity, componentId=identity,
                               parentId=ids.get(row['parentOccurrenceId']), depth=row['depth'], leaf=row['leaf'],
                               transformToRoot=component.pop('totalTransform'), assemblyBoundsMm=box,
                               transformEvidenceApi='parser occurrence transformToRoot',
                               originalSuppressionState=row.get('initialSuppressionState'),
                               currentSuppressionState=row.get('suppressionState'), currentLightweight=row.get('lightweight'),
                               currentResolved=row.get('resolved'), assemblyBoundsStatus='available-approximate' if box else 'unavailable',
                               assemblyBoundsEvidenceApi='parser approxAssemblyBoundsMm' if box else None,
                               geometryFidelity='APPROX_COMPONENT_BOX' if box else None, viewBoundsMm=None))
        if row['leaf']:
            key = row['modelKey']
            expected = f'geometry/{key}.step'
            path = str(bundle / expected) if (model.get('geometryExports') or {}).get('brepPath') == expected else None
            specs[identity] = (row['occurrenceId'], key, path, row.get('transformToRoot'),
                               (model.get('localBoundingBoxMm') or {}).get('size'))
    children_by_parent = {}
    for item in sorted(components, key=lambda row: row['depth'], reverse=True):
        children = children_by_parent.get(item['id'], [])
        if not item['leaf']:
            item['assemblyBoundsMm'] = None
        if children:
            lo = [min(box['min'+axis] for box in children) for axis in 'XYZ']
            hi = [max(box['max'+axis] for box in children) for axis in 'XYZ']
            item['assemblyBoundsMm'] = flatten_box(dict(min=lo,max=hi,center=[(a+b)/2 for a,b in zip(lo,hi)],size=[b-a for a,b in zip(lo,hi)]))
            item['assemblyBoundsStatus'] = 'available-from-child-union'
        elif not item['leaf']:
            item['assemblyBoundsStatus'] = 'unavailable-no-child-bounds'
        if item['assemblyBoundsMm'] and item['parentId']:
            children_by_parent.setdefault(item['parentId'], []).append(item['assemblyBoundsMm'])
    potential, pairs, coverage = candidate_pairs(components, config)
    reference_matrix = reference.get('modelToViewTransform')
    bounded = list({row['id']: row for pair in pairs for row in pair[:2]}.values())
    box_tasks = [('box', specs[row['id']], reference_matrix, None) for row in bounded]
    exact_boxes = dict(zip((row['id'] for row in bounded), geometry_results(box_tasks, workers, timeout, pools)))
    relations, jobs, pending = [], [], []
    for a,b,rule_ids,processes in pairs:
        box_a, box_b = a['assemblyBoundsMm'], b['assemblyBoundsMm']
        lower = box_gap(box_a,box_b)
        relation = dict(componentA=a['id'], componentB=b['id'], occurrenceA=a['occurrenceId'], occurrenceB=b['occurrenceId'],
                        nameA=a['name'], nameB=b['name'], candidateRuleIds=rule_ids, requiredProcesses=processes,
                        centerDeltaAssemblyMm=[y-x for x,y in zip(box_a['center'],box_b['center'])],
                        assemblyAxisRelation=axis_relation(box_a,box_b,tolerance), boundingBoxLowerBoundDistanceMm=lower,
                        centerDeltaViewMm=None, viewAxisRelation=None,
                        exactMinimumDistanceMm=None, adjacent=None, touching=None, interfering=None,
                        geometryStatus='broad-phase-only', distanceStatus='BROAD_PHASE_ONLY',
                        distanceMethod='AXIS_ALIGNED_BOUNDING_BOX', interferenceStatus='NOT_REQUESTED',
                        contactStatus='NOT_REQUESTED', seamStatus='NOT_APPLICABLE', seamReasonCode='OUTSIDE_DETAILED_DISTANCE_LIMIT',
                        contactFaces=[], seamCandidates=[], seamSegmentCount=0, totalSeamLengthMm=0, diagnostics=[])
        if a['viewBoundsMm'] and b['viewBoundsMm']:
            va, vb = a['viewBoundsMm'], b['viewBoundsMm']
            relation['centerDeltaViewMm'] = [y-x for x,y in zip(va['center'],vb['center'])]
            relation['viewAxisRelation'] = axis_relation(va,vb,tolerance)
        relations.append(relation)
        if lower > distance_limit:
            continue
        for row in (a,b):
            box = exact_boxes[row['id']]
            if isinstance(box, Exception):
                relation['diagnostics'].append(f"{row['name']}: {box or type(box).__name__}")
            else:
                row['assemblyBoundsMm'], row['viewBoundsMm'], warning = box
                row['assemblyBoundsStatus'] = 'available-exact-brep'
                row['assemblyBoundsEvidenceApi'] = 'STEP B-Rep exact bounds'
                row['geometryFidelity'] = 'EXACT_BREP'
                if warning:
                    row['stepValidationWarning'] = warning
        if relation['diagnostics']:
            failed_geometry(relation)
        else:
            jobs.append(('pair',specs[a['id']],specs[b['id']],(tolerance,volume_epsilon)))
            pending.append(relation)
    for relation, computed in zip(pending, geometry_results(jobs, workers, timeout, pools)):
        if isinstance(computed, Exception):
            relation['diagnostics'].append(str(computed) or type(computed).__name__)
            failed_geometry(relation)
        else:
            relation.update(computed)
            for segment in relation['seamCandidates']:
                segment['viewProjections'] = project_segment(segment,views)
    mates, diagnostics = expand_mates(root_key, assemblies, models)
    diagnostics.extend(dict(code='STEP_APPROXIMATE_BOUNDS_DIFFER', severity='warning', component=row['name'],
                            message=row['stepValidationWarning']) for row in components if 'stepValidationWarning' in row)
    failed = any(r['distanceStatus'] == 'FAILED' or r['interferenceStatus'] == 'FAILED' or
                 r['contactStatus'] == 'FAILED' or r['seamStatus'] == 'FAILED' for r in relations)
    view_fields = ('name','uniqueName','type','typeName','referencedConfiguration','referenceConfigurationMatches',
                   'isModelOutOfDate','isLightweight','scaleDecimal','positionSheetMm','outlineSheetMm')
    return dict(schemaVersion='solidworks-spatial-derived/2.0', artifactType='SOLIDWORKS_SPATIAL_DERIVED',
                evidenceLayer='DERIVED_API_COMPUTATION', sourceSha256=drawing['sourceSha256'],
                sourceDrawing=drawing['fileName'], referenceAssembly=models[root_key]['relativePath'],
                referenceConfiguration=assemblies[root_key]['rootConfiguration'], referenceView=reference['name'],
                coordinateConvention='assemblyMm: root assembly XYZ; viewMm: drawing view XYZ (X right, Y up)',
                status='PARTIAL' if failed or any(d.get('severity') != 'warning' for d in diagnostics)
                or any(c['status'] != 'COVERED' for c in coverage) else 'COMPLETE',
                drawingViews=[dict({key: view.get(key) for key in view_fields},
                                   modelToViewTransform=legacy_matrix(view.get('modelToViewTransform'))) for view in views],
                contactToleranceMm=tolerance, detailedDistanceLimitMm=distance_limit, interferenceVolumeEpsilonMm3=volume_epsilon,
                pairAnalysisStrategy=(config.get('strategy') or 'rules-bounded-candidates') if config is not None else 'legacy-all-leaf-pairs',
                components=components, componentCount=len(components),
                leafComponentCount=sum(row['leaf'] and not row['suppressed'] for row in components), mates=mates,
                pairRelations=relations, potentialLeafPairCount=potential, configuredCandidatePairCount=len(pairs),
                ruleCoverage=coverage, diagnostics=diagnostics,
                summary=dict(analyzedPairs=len(relations), exactDistancePairs=sum(r['distanceStatus']=='OK' for r in relations),
                             adjacentPairs=sum(r['adjacent'] is True for r in relations), touchingPairs=sum(r['touching'] is True for r in relations),
                             interferingPairs=sum(r['interfering'] is True for r in relations),
                             seamCandidatePairs=sum(bool(r['seamCandidates']) for r in relations),
                             interferenceOkPairs=sum(r['interferenceStatus'] == 'OK' for r in relations),
                             interferencePartialPairs=sum(r['interferenceStatus'] == 'PARTIAL' for r in relations),
                             interferenceFailedPairs=sum(r['interferenceStatus'] == 'FAILED' for r in relations),
                             contactFailedPairs=sum(r['contactStatus'] == 'FAILED' for r in relations),
                             seamFailedPairs=sum(r['seamStatus'] == 'FAILED' for r in relations)))


def failed_geometry(relation):
    relation.update(geometryStatus='exact-distance-unavailable', distanceStatus='FAILED', interferenceStatus='FAILED',
                    contactStatus='FAILED', seamStatus='FAILED', seamReasonCode='GEOMETRY_COMPUTATION_FAILED')
