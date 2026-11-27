import base64
import io
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from gui import controller_mission as cm, flight_plan as fp
from gui.server import Workspace

UUID = '00000000-1111-4222-8333-444444444444'


class ControllerMissionTests(unittest.TestCase):
    def setUp(self):
        self.plan = fp.plan_grid(fp.get_camera_profile('dji-mini-4-pro-12mp'),
                                 fp.rectangle_polygon(-54, -31, 100, 120), altitude_m=60)
        self.generated = fp.mission_to_dji_kmz(self.plan)
        self.model = self.generated

    def test_prepare_preserves_identity_settings_and_extra_entries(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.model)) as src, zipfile.ZipFile(buffer, 'w') as out:
            for name in src.namelist():
                root = ET.fromstring(src.read(name))
                root.find('.//w:finishAction', cm.NS).text = 'noAction'
                root.find('.//w:executeRCLostAction', cm.NS).text = 'hover'
                out.writestr(name, ET.tostring(root))
            out.writestr('wpmz/extra.txt', 'preserve')
        output, info = cm.prepare(self.generated, buffer.getvalue(), UUID + '.kmz')
        self.assertEqual(info['filename'], UUID + '.kmz')
        with zipfile.ZipFile(io.BytesIO(output)) as archive:
            self.assertEqual(archive.read('wpmz/extra.txt'), b'preserve')
            for name in ('wpmz/template.kml', 'wpmz/waylines.wpml'):
                root = ET.fromstring(archive.read(name))
                self.assertEqual(root.findtext('.//w:finishAction', namespaces=cm.NS), 'noAction')
                self.assertEqual(root.findtext('.//w:executeRCLostAction', namespaces=cm.NS), 'hover')
            route = ET.fromstring(archive.read('wpmz/waylines.wpml'))
            self.assertEqual(len(route.findall('.//w:actionActuatorFunc', cm.NS)), self.plan['estimated_photos'] * 3)

    def test_install_backups_and_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'waypoint' / UUID
            folder.mkdir(parents=True)
            target = folder / (UUID + '.kmz')
            original = folder / ('original-' + UUID + '.kmz')
            target.write_bytes(self.model)
            original.write_bytes(self.model)
            prepared, _ = cm.prepare(self.generated, self.model, target.name)
            result = cm.install(prepared, str(target), target.name, Path(tmp) / 'backups')
            self.assertEqual(target.read_bytes(), prepared)
            self.assertEqual(original.read_bytes(), prepared)
            self.assertEqual((Path(result['backup']) / target.name).read_bytes(), self.model)

    def test_install_restores_after_failed_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'waypoint' / UUID
            folder.mkdir(parents=True)
            target = folder / (UUID + '.kmz')
            target.write_bytes(self.model)
            original_write = Path.write_bytes
            failed = False
            def fail_once(path, data):
                nonlocal failed
                if path == target and not failed:
                    failed = True
                    original_write(path, b'partial')
                    raise OSError('device disconnected')
                return original_write(path, data)
            with patch.object(Path, 'write_bytes', fail_once), self.assertRaisesRegex(ValueError, 'restaurados'):
                cm.install(self.generated, str(target), target.name, Path(tmp) / 'backups')
            self.assertEqual(target.read_bytes(), self.model)

    def test_rejects_bad_model_and_unassociated_destination(self):
        with self.assertRaises(ValueError):
            cm.inspect_model(b'bad', UUID + '.kmz')
        with self.assertRaises(ValueError):
            cm.inspect_model(self.model, 'mission.kmz')
        with self.assertRaises(ValueError):
            Workspace(engine='podman').flight_plan_install({})

    def test_model_api_preserves_filename_and_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / UUID
            folder.mkdir()
            target = folder / (UUID + '.kmz')
            target.write_bytes(self.model)
            result = Workspace(engine='podman').flight_plan_controller_model({'path': str(folder)})
            self.assertEqual(result['target_path'], str(target))
            self.assertEqual(base64.b64decode(result['content']), self.model)


class ControllerLocationTests(unittest.TestCase):
    def test_reference_point_locates_map_without_entering_exported_route(self):
        plan = fp.plan_grid(fp.get_camera_profile('dji-mini-4-pro-12mp'),
                            fp.rectangle_polygon(-54, -31, 100, 120), altitude_m=60)
        generated = fp.mission_to_dji_kmz(plan)
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(generated)) as src, zipfile.ZipFile(buffer, 'w') as dst:
            for name in src.namelist():
                root = ET.fromstring(src.read(name))
                if name.endswith('waylines.wpml'):
                    folder = root.find('k:Document/k:Folder', cm.NS)
                    points = folder.findall('k:Placemark', cm.NS)
                    for point in points[1:]:
                        folder.remove(point)
                    points[0].find('k:Point/k:coordinates', cm.NS).text = '-45,-20'
                dst.writestr(name, ET.tostring(root))
        model = buffer.getvalue()
        info = cm.inspect_model(model, UUID + '.kmz')
        self.assertEqual(info['location'], {'lon': -45, 'lat': -20})
        output, _ = cm.prepare(generated, model, UUID + '.kmz')
        with zipfile.ZipFile(io.BytesIO(output)) as archive:
            root = ET.fromstring(archive.read('wpmz/waylines.wpml'))
            coords = [n.text for n in root.findall('.//k:Point/k:coordinates', cm.NS)]
            self.assertNotIn('-45,-20', coords)
            self.assertTrue(all(abs(float(c.split(',')[0]) + 54) < .01 for c in coords))
