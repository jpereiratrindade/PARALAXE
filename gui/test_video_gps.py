"""SRT synchronization and actual JPEG GPS round-trip tests."""
import tempfile
from pathlib import Path
import unittest

from gui.video_gps import read_srt, validate_video, save_gps_jpeg
from gui.preflight import georeferencing_report

SAMPLE = '''1
00:00:00,000 --> 00:00:00,033
FrameCnt: 1, DiffTime: 33ms
2026-11-26 15:49:30.460
[latitude: -20.123456] [longitude: -40.654321] [rel_alt: 60.000 abs_alt: 239.444]

2
00:00:00,033 --> 00:00:00,067
FrameCnt: 2, DiffTime: 34ms
2026-11-26 15:49:30.493
[latitude: -20.123457] [longitude: -40.654322] [rel_alt: 60.000 abs_alt: 239.444]
'''

class VideoGPSTests(unittest.TestCase):
    def test_sync_and_reject_wrong_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'clip.SRT'; path.write_text(SAMPLE)
            rows, digest = read_srt(path)
            self.assertEqual(len(digest), 64)
            validate_video(rows, 30, 2)
            with self.assertRaises(ValueError): validate_video(rows, 30, 3)
            with self.assertRaises(ValueError): validate_video(rows, 1, 2)
            for bad in [SAMPLE.replace('FrameCnt: 2', 'FrameCnt: 1'), SAMPLE.replace('-20.123456', '999'), SAMPLE.replace('abs_alt:', 'missing:')]:
                path.write_text(bad)
                with self.assertRaises(ValueError): read_srt(path)

    def test_gps_jpeg_round_trip(self):
        from PIL import Image
        # A small array-like object avoids requiring numpy on the host.
        class Frame:
            def __getitem__(self, key): return Image.new('RGB', (8, 8))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'clip.SRT'; path.write_text(SAMPLE)
            rows, _ = read_srt(path)
            output = Path(folder) / 'frame.jpg'
            from unittest.mock import patch
            with patch('PIL.Image.fromarray', side_effect=lambda image: image):
                save_gps_jpeg(Frame(), output, rows[0])
            self.assertTrue(georeferencing_report([output], [])['ready'])
            with Image.open(output) as image:
                gps = image.getexif().get_ifd(34853)
                lat = sum(float(v) / d for v, d in zip(gps[2], (1, 60, 3600)))
                self.assertAlmostEqual(lat, 20.123456, places=7)
                self.assertEqual(gps[1], 'S'); self.assertEqual(gps[3], 'W')
                self.assertAlmostEqual(float(gps[6]), 239.444, places=6)

    def test_real_extraction_transfers_positions_and_rejects_mismatched_srt(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest('OpenCV is available in the ODM container')
        from gui.extraction import extract
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); inputs = root / 'input'; (inputs / 'images').mkdir(parents=True)
            video = inputs / 'images' / 'clip.mp4'
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), 10, (100, 80))
            for i in range(5): writer.write(np.full((80, 100, 3), 100 + i, np.uint8))
            writer.release()
            srt = video.with_suffix('.SRT')
            srt.write_text('\n\n'.join(f'''{i+1}
00:00:00,{i*100:03d} --> 00:00:00,{(i+1)*100:03d}
FrameCnt: {i+1}, DiffTime: 100ms
2026-11-26 15:49:30.{i*100:03d}
[latitude: -20.123456] [longitude: -40.654321] [rel_alt: 60.000 abs_alt: 239.444]''' for i in range(5)))
            from gui.preflight import analyze
            self.assertTrue(analyze(inputs, {'limit': 3})['videos'][0]['gps']['ready'])
            dest = root / 'output'; (dest / 'images').mkdir(parents=True)
            result = extract(video, dest, {'interval': .1, 'blur': 0, 'min_motion': 0})
            self.assertTrue(result['complete'])
            self.assertEqual(result['accepted'], 5)
            self.assertTrue(georeferencing_report(list((dest / 'images').glob('*.jpg')), [])['ready'])
            self.assertEqual(result['frames'][2]['gps']['frame'], 2)
            self.assertEqual(result['frames'][2]['gps']['start'], .2)
            from gui.dji_batch import inspect_folder, extract_folder
            (video.parent / 'composed.mp4').write_bytes(b'no matching SRT')
            batch_options = {'interval': .1, 'blur': 0, 'min_motion': 0}
            inventory = inspect_folder(video.parent, batch_options)
            self.assertTrue(inventory['ready'])
            self.assertFalse(inventory['files'][1]['ready'])
            batch = root / 'batch'; (batch / 'images').mkdir(parents=True)
            batch_result = extract_folder(video.parent, batch, batch_options, inventory['fingerprint'])
            self.assertTrue(batch_result['complete'])
            self.assertEqual(batch_result['accepted'], 5)
            self.assertTrue((batch / 'photo_positions.geojson').is_file())
            self.assertTrue((batch / 'source_000.srt').is_file())
            srt.write_text(SAMPLE)
            changed = root / 'changed'; (changed / 'images').mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, 'mudaram'):
                extract_folder(video.parent, changed, batch_options, inventory['fingerprint'])
            self.assertFalse(analyze(inputs, {'limit': 3})['videos'][0]['gps']['ready'])
            dest2 = root / 'mismatch'; (dest2 / 'images').mkdir(parents=True)
            with self.assertRaises(ValueError): extract(video, dest2, {})
            self.assertFalse(list((dest2 / 'images').iterdir()))
