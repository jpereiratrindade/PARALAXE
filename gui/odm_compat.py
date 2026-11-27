"""Optional GUI launcher: bypass texrecon local seam blending without editing ODM."""
import os
from pathlib import Path
import runpy
import shlex
import sys


def compatible_command(command, launcher=None, odm_root=None):
    parts = shlex.split(command)
    if parts and Path(parts[0]).name == 'texrecon' and '--skip_local_seam_leveling' not in parts:
        return command + ' --skip_local_seam_leveling'
    if launcher and odm_root and len(parts) > 1 and Path(parts[1]) == Path(odm_root) / 'run.py':
        parts[1] = str(launcher)
        return shlex.join(parts)
    return command


def main():
    root = Path(os.environ.get('PARALAXE_ODM_ROOT', '/code')).resolve()
    sys.path.insert(0, str(root))
    from opendm import system
    original = system.run
    def run(command, *args, **kwargs):
        adapted = compatible_command(command, Path(__file__).resolve(), root)
        if adapted != command:
            print('[INFO] Paralaxe: texturização compatível; ajuste local de emendas desativado.', flush=True)
        return original(adapted, *args, **kwargs)
    system.run = run
    sys.argv[0] = str(root / 'run.py')
    runpy.run_path(str(root / 'run.py'), run_name='__main__')


if __name__ == '__main__':
    main()
