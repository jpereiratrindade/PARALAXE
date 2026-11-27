import unittest
from gui.odm_compat import compatible_command


class CompatibilityTests(unittest.TestCase):
    def test_only_texrecon_is_adapted_and_other_arguments_are_preserved(self):
        command = '"/code/bin/texrecon" "path with spaces/input.nvm" "mesh.ply" "output" --num_threads=8'
        self.assertEqual(compatible_command(command), command + ' --skip_local_seam_leveling')
        self.assertEqual(compatible_command(compatible_command(command)), compatible_command(command))
        other = '"/code/bin/ReconstructMesh" -i "mesh.ply"'
        self.assertEqual(compatible_command(other), other)

    def test_submodels_inherit_compatible_launcher(self):
        import shlex
        command = '/code/venv/bin/python /code/run.py --project-path "/datasets/project/submodels" submodel_0000'
        adapted = compatible_command(command, '/helpers/odm_compat.py', '/code')
        self.assertEqual(shlex.split(adapted)[1], '/helpers/odm_compat.py')
        self.assertEqual(shlex.split(adapted)[2:], shlex.split(command)[2:])
        unrelated = '/usr/bin/python /other/run.py'
        self.assertEqual(compatible_command(unrelated, '/helpers/odm_compat.py', '/code'), unrelated)
