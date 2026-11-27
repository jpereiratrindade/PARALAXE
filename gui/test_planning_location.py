import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from gui.planning_location import location_hint
from gui.server import Workspace


class PlanningLocationTests(unittest.TestCase):
    def test_geojson_bounds_and_coordinate_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'area.geojson'
            file.write_text(json.dumps({'type': 'MultiPoint', 'coordinates': [[-54, -31], [-53, -30], [999, 999]]}))
            hint = location_hint(file)
            self.assertEqual(hint['center'], {'lon': -53.5, 'lat': -30.5})
            self.assertEqual(hint['bounds'], [[-31, -54], [-30, -53]])
            file.write_text(json.dumps({'type': 'Point', 'coordinates': [-54, -31], 'crs': {'properties': {'name': 'EPSG:3857'}}}))
            self.assertIsNone(location_hint(file))
            file.write_text('{broken')
            self.assertIsNone(location_hint(file))

    def test_kml_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'area.kml'
            file.write_text('<kml xmlns="http://www.opengis.net/kml/2.2"><Point><coordinates>-54,-31,239</coordinates></Point></kml>')
            self.assertEqual(location_hint(file)['center'], {'lon': -54, 'lat': -31})
            link = Path(tmp) / 'link.kml'
            link.symlink_to(file)
            self.assertIsNone(location_hint(link))

    def test_project_priority_and_photo_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'campo'
            (project / 'images').mkdir(parents=True)
            file = project / 'photo_positions.geojson'
            file.write_text(json.dumps({'type': 'Point', 'coordinates': [-54, -31]}))
            workspace = Workspace(engine='podman')
            workspace.configure(tmp)
            with patch.object(workspace, 'planning') as metadata:
                self.assertEqual(workspace.flight_plan_location({'project': 'campo'})['location']['center']['lon'], -54)
                metadata.assert_not_called()
            file.unlink()
            with patch.object(workspace, 'media_list', return_value=[{'name': 'foto.jpg', 'kind': 'photo'}]), patch.object(workspace, 'planning', return_value={'gps': {'latitude': -30, 'longitude': -53}}):
                self.assertEqual(workspace.flight_plan_location({'project': 'campo'})['location']['center'], {'lat': -30, 'lon': -53})
            with patch.object(workspace, 'media_list', return_value=[]):
                self.assertIsNone(workspace.flight_plan_location({'project': 'campo'})['location'])
