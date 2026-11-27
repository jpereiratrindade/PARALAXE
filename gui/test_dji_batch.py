import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

from gui.server import Workspace
from gui.dji_batch import settings


class DJIWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'originals'; self.source.mkdir()
        self.output = self.root / 'projects'; self.output.mkdir()
        self.workspace = Workspace(self.output, engine='podman')

    def test_inspection_is_independent_readonly_and_issues_review(self):
        self.workspace.state = 'running'; self.workspace.project = 'other'
        inventory = {'ready': True, 'fingerprint': 'test', 'files': []}
        with patch('gui.server.subprocess.run', return_value=CompletedProcess([], 0, json.dumps(inventory), '')) as run:
            result = self.workspace.inspect_dji({'path': str(self.source)})
        command = run.call_args.args[0]
        self.assertIn(str(self.source) + ':/source:ro', command)
        self.assertEqual(self.workspace.state, 'running')
        self.assertEqual(self.workspace.project, 'other')
        self.assertIn(result['review'], self.workspace.dji_reviews)
        self.assertFalse(list(self.output.iterdir()))

    def test_confirmation_expiry_active_job_and_existing_target(self):
        w = self.workspace
        review = {'ready': True, 'time': time.monotonic(), 'path': self.source, 'options': settings({}), 'fingerprint': 'test'}
        w.dji_reviews['review'] = review
        with patch.object(w, 'discover_external'), patch('gui.server.subprocess.Popen') as process:
            for data in [{}, {'review': 'review', 'confirmed': False}, {'review': 'bad', 'confirmed': True}]:
                with self.assertRaises(ValueError): w.extract_dji(data)
            review['time'] -= 601
            with self.assertRaisesRegex(ValueError, 'expirada'): w.extract_dji({'review':'review', 'confirmed':True})
            review['time'] = time.monotonic()
            w.state = 'running'
            with self.assertRaisesRegex(ValueError, 'ativa'): w.extract_dji({'review':'review', 'confirmed':True})
            w.state = 'idle'; (self.output / 'existing').mkdir()
            with self.assertRaisesRegex(ValueError, 'já existe'): w.extract_dji({'review':'review', 'confirmed':True, 'destination':'existing'})
            process.assert_not_called()

    def test_start_creates_separate_incomplete_project(self):
        w = self.workspace
        w.dji_reviews['review'] = {'ready':True, 'time':time.monotonic(), 'path':self.source, 'options':settings({}), 'fingerprint':'test'}
        with patch.object(w, 'discover_external'), patch('gui.server.subprocess.Popen') as process, patch('gui.server.threading.Thread'):
            w.extract_dji({'review':'review', 'confirmed':True, 'destination':'new'})
        command = process.call_args.args[0]
        self.assertIn(str(self.source) + ':/source:ro', command)
        self.assertIn(str(self.output / 'new') + ':/output', command)
        self.assertFalse(json.loads((self.output / 'new' / 'extraction.json').read_text())['complete'])
        self.assertEqual(w.project, 'new'); self.assertEqual(w.state, 'running')
        self.assertNotIn('review', w.dji_reviews)

    def test_removed_external_batch_container_uses_success_marker(self):
        w = self.workspace
        w.state = 'running'
        w.logs.append({'id':1, 'text':'Extração DJI concluída: 5 fotos com GPS. Revise antes de reconstruir.'})
        with patch.object(w, 'read_logs'), patch('gui.server.subprocess.run', return_value=CompletedProcess([], 125, '', 'removed')):
            w.collect_external(None, 'removed')
        self.assertEqual(w.state, 'completed')
        self.assertIsNone(w.exit_code)

    def test_invalid_altitude(self):
        self.assertEqual(settings({'interval': 10})['max_gap'], 10)
        for raw in [{'min_altitude':True}, {'min_altitude':100, 'max_altitude':60}, {'max_altitude':float('nan')}]:
            with self.assertRaises(ValueError): settings(raw)
