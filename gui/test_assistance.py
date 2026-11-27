import json
from pathlib import Path
import tempfile
import unittest
from gui.assistance import recommend, begin_record, finish_record


class AssistanceTests(unittest.TestCase):
    def report(self, **extra):
        return dict(photos=379, georeferencing={'ready':True}, **extra)

    def test_unsafe_extent_requires_review_not_split(self):
        result = recommend(self.report(raster_budget={'unsafe':True}), {}, {}, 64*2**30)
        suggestions = {s['code']:s for s in result['suggestions']}
        self.assertEqual(set(suggestions), {'limit_extent','reduce_concurrency'})
        self.assertTrue(suggestions['limit_extent']['review_required'])
        self.assertTrue(suggestions['limit_extent']['changes']['auto-boundary'])

    def test_compatible_mode_from_failure_and_previous_run(self):
        for history, previous in (({'error':'SIGSEGV na texturização'},False), ({},True)):
            result = recommend(self.report(), {}, history, 64*2**30, previous)
            self.assertEqual(result['suggestions'][0]['changes'], {'compatible-texturing':True})
        self.assertFalse(recommend(self.report(), {'compatible-texturing':True}, {}, 64*2**30, True)['suggestions'])

    def test_split_is_memory_dependent_heuristic(self):
        report = self.report(); report['photos']=1100
        result = recommend(report, {}, {}, 64*2**30)
        self.assertEqual(result['suggestions'][0]['changes'], {'split':1000,'split-overlap':50})
        self.assertFalse(recommend(report, {'split':200}, {}, 64*2**30)['suggestions'])
        self.assertFalse(recommend(report, {}, {}, 0)['suggestions'])

    def test_missing_gps_remains_blocker(self):
        report = self.report(); report['georeferencing']['ready']=False
        self.assertTrue(recommend(report, {}, {}, 64*2**30)['blockers'])

    def test_audit_records_requested_configuration_and_missing_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = begin_record(root, {'skip-3dmodel':True,'dsm':True}, ['odm'], self.report(), 'test')
            ortho = root/'odm_orthophoto/odm_orthophoto.tif'
            ortho.parent.mkdir(); ortho.write_bytes(b'output')
            validation = finish_record(record, 'failed', 137, 'out of memory')
            data = json.loads(record.read_text())
            self.assertEqual(data['state'],'failed')
            self.assertEqual(data['exit_code'],137)
            self.assertEqual(data['command'],['odm'])
            self.assertFalse(validation['all_present'])
            self.assertEqual(len(validation['products']),4)
            self.assertTrue(validation['products'][0]['available'])
            self.assertEqual(ortho.read_bytes(),b'output')
            self.assertFalse(record.with_suffix('.tmp').exists())

    def test_empty_and_symlink_outputs_do_not_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = begin_record(root, {'skip-3dmodel':True}, [], self.report(), 'test')
            for relative in ('odm_orthophoto/odm_orthophoto.tif','odm_georeferencing/odm_georeferenced_model.laz','odm_report/report.pdf'):
                item=root/relative; item.parent.mkdir(); item.touch()
            self.assertFalse(finish_record(record,'completed',0,None)['all_present'])
            for item in root.glob('*/*'):
                if item.suffix in ('.tif','.laz','.pdf'): item.write_bytes(b'x')
            self.assertTrue(finish_record(record,'completed',0,None)['all_present'])
            item=root/'odm_report/report.pdf'; item.unlink(); item.symlink_to(record)
            self.assertFalse(finish_record(record,'completed',0,None)['all_present'])
