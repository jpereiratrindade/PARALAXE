"""Add Paralaxe to a copy of the deployed SisTer/SYNTH release."""
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])

def replace(path, before, after):
    target = root / path
    text = target.read_text()
    if text.count(before) != 1:
        raise ValueError(f'Unexpected release contents: {path}')
    target.write_text(text.replace(before, after))

replace('app/server.py', "'elo': 'elo'}", "'elo': 'elo', 'paralaxe': 'paralaxe'}")
replace('scripts/generate-remote-manifests.py', '"sister-studio", "elo"}', '"sister-studio", "elo", "paralaxe"}')
replace('ops/configure-systems.py', "'sister-studio', 'elo'}", "'sister-studio', 'elo', 'paralaxe'}")
card = '''
    {
      identity: 'paralaxe', route: '/_sister/open/paralaxe', name: 'Paralaxe', category: 'Fotogrametria',
      description: 'Preparação de imagens, planejamento de voo e produtos fotogramétricos com OpenDroneMap. Acesso com usuário e senha.', accent: 'mirante',
      icon: '<g fill="none" stroke="currentColor" stroke-width="3"><path d="m8 16 30-8v34L8 50zM26 22l30-8v34l-30 8z"/><path d="m8 16 48 32M38 8 26 56"/></g>'
    },'''
for path in ('web/sister-ecosystem-adapter.js', 'scripts/sister-ecosystem-adapter.js'):
    replace(path, 'const prospectiveSystems = [', 'const prospectiveSystems = [' + card)
path = root / 'integrations/systems.additional.example.json'
items = json.loads(path.read_text())
items.update(json.loads(Path(__file__).with_name('paralaxe.json').read_text()))
path.write_text(json.dumps(items, ensure_ascii=False, indent=2) + '\n')
