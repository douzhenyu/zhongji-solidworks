import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from bundle_to_cimc_api import adapt_drawing, legacy_matrix, model_properties
from cimc_cad_api import process_job
from offline_spatial_analyzer import analyze_geometry, candidate_pairs, check_step_size, geometry_results, project_segment
from sw_parser_client import supported_version

IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


class DrawingAdapterTest(unittest.TestCase):
    def test_job_publishes_progress_and_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with ZipFile(folder / 'input.zip', 'w') as archive:
                archive.writestr('000A22G1F_test.SLDDRW', b'CAD fixture')
            outputs = tuple(folder / f'000A22G1F_test_{suffix}' for suffix in ('api.json', 'spatial.json', 'api.pdf'))
            for output in outputs:
                output.write_text('{"status": "COMPLETE"}', encoding='utf-8')
            job = {'status': 'queued', 'processed': 0}
            with patch('cimc_cad_api.parse_bundle', return_value=(folder, {})), patch(
                'cimc_cad_api.convert_bundle_drawing', return_value=(outputs, 10)
            ):
                process_job(folder, job)
            self.assertEqual((job['status'], job['processed']), ('completed', 1))
            with ZipFile(folder / 'bundle.zip') as archive:
                self.assertEqual(len(archive.namelist()), 4)
                self.assertIsNone(archive.testzip())

    def test_parser_minimum_version(self):
        for version in ('1.1.3', '1.1.10', '2.0.0'):
            self.assertTrue(supported_version(version))
        for version in ('1.1.2', '1.1.3-rc.1', 'invalid', None):
            self.assertFalse(supported_version(version))

    def test_native_dimension_and_diagnostics(self):
        dim = dict(annotationName='D2', visible=3, displayUnitValues=[42], systemValueMmOrDeg=[99],
                   positionSheetMm=[10, 20, 0], leadersSheetMm=[[1, 2, 3, 4, 5, 6]])
        view = dict(name='aux', dimensions=[dim], readStatus={'dimensions': 'failed'},
                    tables=[{'totalRowCount': 2001}])
        drawing = {'sheets': [{'widthMm': 420, 'heightMm': 297, 'views': [view]}]}
        manifest = dict(dependencyGraph={'missingReferences': ['missing']},
                        diagnostics=[{'code': 'DRAWING_OBJECT_COUNT_MISMATCH'}])
        result = adapt_drawing(drawing, {}, {}, manifest)
        self.assertEqual(result['missingReferences'], ['missing'])
        self.assertEqual(result['parserDiagnostics'], manifest['diagnostics'])
        self.assertEqual(result['diagnostics'][0]['code'], 'BOM_ROWS_TRUNCATED')
        sheet = result['sheets'][0]
        self.assertEqual(sheet['widthMeters'], 0.42)
        mapped = sheet['views'][0]
        self.assertEqual(mapped['readStatus'], view['readStatus'])
        self.assertEqual(mapped['dimensions'][0]['value'], [42])
        self.assertEqual(mapped['dimensions'][0]['position'], [.01, .02, 0])
        self.assertEqual(mapped['dimensions'][0]['leaders'][0]['points'], [.001,.002,.003,.004,.005,.006])

    def test_row_major_units_and_property_precedence(self):
        matrix = [0, -2, 0, 20, 2, 0, 0, 30, 0, 0, 2, 40, 0, 0, 0, 1]
        self.assertEqual(legacy_matrix(matrix), [0,1,0,-1,0,0,0,0,1,.02,.03,.04,2,0,0,0])
        doc = dict(name='spec', scope='document', resolvedValue='document')
        config = dict(name='spec', scope='configuration', resolvedValue='configuration')
        self.assertEqual(model_properties(dict(customProperties=[config, doc])), [config])


class StepGeometryTest(unittest.TestCase):
    def test_step_bounds_allow_approximation_but_reject_unit_mismatch(self):
        self.assertIn('approximate', check_step_size([1045, 25, 2356], [1045, 26.356, 2356]))
        self.assertIsNone(check_step_size([1045, 25, 2356], [1045, 25.01, 2356]))
        for actual, expected in (([0,0,0], [1,1,1]), ([1,.001,1], [1,1,1]), ([100,40,100], [100,70,100])):
            with self.assertRaises(ValueError):
                check_step_size(actual, expected)

    def test_candidate_filters_follow_legacy_order(self):
        rows = [dict(id=name, name=name, path=name, leaf=True, suppressed=suppressed, hidden=hidden,
                     assemblyBoundsMm={'center': [0,0,0]})
                for name,suppressed,hidden in [('B',False,True),('A',False,False),('C-bolt',False,False),('D',True,False)]]
        config = dict(requiresMetalPair=True, maxCandidatePairs=1, mechanicalFastenerExclusionPathContains=['BOLT'],
                      candidateGroups=[dict(id='RF', process='WELD', componentAPathContains=['b'],
                                            componentBPathContains=['c','a'], maxPairs=1)])
        potential, pairs, coverage = candidate_pairs(rows, config)
        self.assertEqual(potential, 3)
        self.assertEqual([(a['id'],b['id'],ids,processes) for a,b,ids,processes in pairs], [('A','B',['RF'],['WELD'])])
        self.assertEqual(coverage[0]['status'], 'COVERED')

    def test_step_workers_and_projection(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCP.gp import gp_Pnt

        shape = BRepPrimAPI_MakeBox(10, 10, 10).Shape()
        for x, expected in ((10, (0, True, True, False)), (9, (0, True, False, True)),
                            (10.6, (.6, True, False, False)), (12, (2, False, False, False))):
            other = BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 10, 10, 10).Shape()
            result = analyze_geometry(shape, other, .05, 1e-6)
            self.assertAlmostEqual(result['exactMinimumDistanceMm'], expected[0])
            self.assertEqual(tuple(result[k] for k in ('adjacent','touching','interfering')), expected[1:])
            self.assertFalse(result['diagnostics'])
            if x == 10:
                self.assertEqual(len(result['contactFaces']), 1)
                self.assertEqual(result['seamSegmentCount'], 4)
            if x == 9:
                self.assertTrue(math.isclose(result['interferenceVolumeMm3'], 100))
        with tempfile.TemporaryDirectory() as directory:
            file = str(Path(directory) / 'box.step')
            writer = STEPControl_Writer()
            writer.Transfer(shape, STEPControl_AsIs)
            self.assertEqual(writer.Write(file), IFSelect_RetDone)
            matrix = IDENTITY.copy()
            matrix[3] = 12
            a = ('a', 'box', file, IDENTITY, [10]*3)
            b = ('b', 'box', file, matrix, [10]*3)
            results = list(geometry_results([('pair',a,b,(.05,1e-6)), ('box',b,IDENTITY,None)], 2, 30))
            self.assertAlmostEqual(results[0]['exactMinimumDistanceMm'], 2)
            self.assertEqual(results[1][0]['minX'], 12)
        segment = dict(startAssemblyMm=[0,0,0], endAssemblyMm=[3,4,12])
        view = dict(name='top', modelToViewTransform=IDENTITY, outlineSheetMm=[0,0,3,4])
        result = project_segment(segment, [view])[0]
        self.assertEqual(result['projectedLengthMm'], 13)
        self.assertTrue(result['endWithinOutline'])


if __name__ == '__main__':
    unittest.main()
