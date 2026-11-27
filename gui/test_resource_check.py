import struct
import tempfile
from pathlib import Path
import unittest
from gui.resource_check import raster_budget


class RasterBudgetTests(unittest.TestCase):
    def test_large_extent_is_blocked_and_small_extent_fits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'mesh.ply'
            header = b'ply\nformat binary_little_endian 1.0\nelement vertex 2\nproperty float32 x\nproperty float32 y\nproperty float32 z\nend_header\n'
            for extent, unsafe in [(6000,True),(200,False)]:
                path.write_bytes(header + struct.pack('<ffffff',0,0,0,extent,extent,0))
                result = raster_budget(path,5,64*2**30)
                self.assertEqual(result['unsafe'],unsafe)
                self.assertEqual(result['pixels'],[extent*20,extent*20])
                self.assertEqual(result['minimum_rgba_bytes'],(extent*20)**2*4)
            path.write_bytes(header + struct.pack('<ffffff',0,0,0,float('nan'),1,0))
            self.assertIn('unavailable',raster_budget(path,5,64*2**30))
