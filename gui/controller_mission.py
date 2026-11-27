"""Prepare a local DJI Fly KMZ using a registered controller mission as a model."""
import base64
import copy
import io
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

K = 'http://www.opengis.net/kml/2.2'
W = 'http://www.uav.com/wpmz/1.0.2'
NS = {'k': K, 'w': W}


def read_path(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Indique a pasta ou o KMZ da missão criada no DJI Fly.')
    value = value.strip()
    if value.startswith('mtp://'):
        uri = urlsplit(value)
        roots = Path(f'/run/user/{__import__("os").getuid()}/gvfs')
        matches = [p for p in roots.glob('mtp:host=*') if unquote(p.name.removeprefix('mtp:host=')) == unquote(uri.netloc)]
        if not matches:
            raise ValueError('Controle não montado. Abra o RC 2 no gerenciador de arquivos ou selecione um KMZ copiado localmente.')
        relative = Path(unquote(uri.path).lstrip('/'))
        if '..' in relative.parts:
            raise ValueError('Caminho MTP inválido.')
        path = matches[0] / relative
    else:
        path = Path(value).expanduser()
    if path.is_dir():
        path = path / (path.name + '.kmz')
    if path.suffix.lower() != '.kmz' or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError('KMZ não encontrado ou maior que 2 MB. Indique o arquivo UUID.kmz da nova missão.')
    return path.name, path.read_bytes(), str(path)


def inspect_model(raw, filename):
    stem = Path(filename).stem.removeprefix('original-')
    if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', stem):
        raise ValueError('O modelo deve ter o nome UUID.kmz criado pelo DJI Fly.')
    try:
        if len(raw) > 2_000_000:
            raise ValueError('Modelo maior que 2 MB.')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) > 32 or sum(i.file_size for i in z.infolist()) > 5_000_000:
                raise ValueError('Conteúdo do KMZ excede o limite.')
            if len(z.namelist()) != len(set(z.namelist())):
                raise ValueError('Entradas duplicadas no KMZ.')
            if any(n.startswith(('/', '\\')) or '..' in Path(n).parts or '\\' in n for n in z.namelist()):
                raise ValueError('Caminhos inválidos dentro do KMZ.')
            for key in ('wpmz/template.kml', 'wpmz/waylines.wpml'):
                root = ET.fromstring(z.read(key))
                if root.find('.//w:droneEnumValue', NS) is None or root.find('.//w:droneEnumValue', NS).text != '68':
                    raise ValueError('Modelo incompatível com o Mini 4 Pro / DJI Fly esperado.')
            route = ET.fromstring(z.read('wpmz/waylines.wpml'))
            folders = route.findall('k:Document/k:Folder', NS)
            if len(folders) != 1:
                raise ValueError('O modelo deve conter exatamente uma rota.')
            if folders[0].findtext('w:executeHeightMode', namespaces=NS) != 'relativeToStartPoint':
                raise ValueError('O modelo precisa usar altura relativa à decolagem.')
            location = None
            for node in folders[0].findall('k:Placemark/k:Point/k:coordinates', NS):
                try:
                    lon, lat = map(float, (node.text or '').strip().split(',')[:2])
                except (ValueError, TypeError):
                    continue
                if math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -85 <= lat <= 85:
                    location = {'lat': lat, 'lon': lon}
                    break
            return {'filename': stem + '.kmz', 'uuid': stem, 'location': location,
                    'waypoints': len(folders[0].findall('k:Placemark', NS)),
                    'finish_action': route.findtext('.//w:finishAction', namespaces=NS),
                    'lost_action': route.findtext('.//w:executeRCLostAction', namespaces=NS)}
    except (zipfile.BadZipFile, KeyError, ET.ParseError, RuntimeError) as error:
        raise ValueError('KMZ DJI inválido ou incompleto.') from error


def prepare(generated, model, filename):
    """Preserve model metadata/config/extra entries; replace its old route points."""
    info = inspect_model(model, filename)
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(model)) as source, zipfile.ZipFile(io.BytesIO(generated)) as new, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            raw = source.read(item.filename)
            if item.filename in ('wpmz/template.kml', 'wpmz/waylines.wpml'):
                root = ET.fromstring(raw)
                replacement = ET.fromstring(new.read(item.filename))
                # Keep flight completion and signal-loss actions from the actual mission.
                speed = replacement.find('.//w:globalTransitionalSpeed', NS)
                for node in root.findall('.//w:globalTransitionalSpeed', NS):
                    node.text = speed.text
                if item.filename.endswith('template.kml'):
                    stamp = replacement.find('.//w:updateTime', NS)
                    node = root.find('.//w:updateTime', NS)
                    if node is not None:
                        node.text = stamp.text
                else:
                    folder = root.find('k:Document/k:Folder', NS)
                    fresh = replacement.find('k:Document/k:Folder', NS)
                    for old in list(folder):
                        if old.tag == f'{{{K}}}Placemark':
                            folder.remove(old)
                    for key in ('distance', 'duration', 'autoFlightSpeed'):
                        old = folder.find('w:' + key, NS)
                        value = fresh.find('w:' + key, NS)
                        if old is None:
                            folder.append(copy.deepcopy(value))
                        else:
                            old.text = value.text
                    for node in fresh.findall('k:Placemark', NS):
                        folder.append(copy.deepcopy(node))
                ET.indent(root, space='  ')
                raw = ET.tostring(root, encoding='utf-8', xml_declaration=True)
            target.writestr(item.filename, raw)
    return output.getvalue(), info


def from_payload(data):
    try:
        raw = base64.b64decode(data['content'], validate=True)
        name = data['filename']
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('Modelo KMZ inválido.') from error
    return raw, name


def install(prepared, target_value, expected_filename, backup_root=None):
    """Write only KMZs of an existing Fly mission, with backup and read-back."""
    import hashlib
    from datetime import datetime, timezone
    filename, current, target_path = read_path(target_value)
    info = inspect_model(current, filename)
    target = Path(target_path)
    if target.is_symlink():
        raise ValueError('Destino não pode ser um link simbólico.')
    if target.name != expected_filename or target.parent.name != info['uuid'] or target.parent.parent.name != 'waypoint':
        raise ValueError('O destino deve ser a missão existente waypoint/UUID/UUID.kmz correspondente ao modelo.')
    inspect_model(prepared, expected_filename)
    targets = [target]
    original = target.parent / ('original-' + expected_filename)
    if original.is_symlink():
        raise ValueError('Arquivo original não pode ser um link simbólico.')
    if original.is_file():
        targets.append(original)
    originals = {file: file.read_bytes() for file in targets}
    backup_base = Path(backup_root) if backup_root else Path.home() / '.local/share/paralaxe/controller-backups'
    backup = backup_base / info['uuid'] / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup.mkdir(parents=True, exist_ok=False)
    for file, raw in originals.items():
        (backup / file.name).write_bytes(raw)
    expected_hash = hashlib.sha256(prepared).digest()
    touched = []
    try:
        for file in targets:
            touched.append(file)
            file.write_bytes(prepared)
            if hashlib.sha256(file.read_bytes()).digest() != expected_hash:
                raise OSError('A leitura após gravação não corresponde ao KMZ preparado.')
    except OSError as error:
        failed = []
        for file in touched:
            try:
                file.write_bytes(originals[file])
                if file.read_bytes() != originals[file]:
                    failed.append(file.name)
            except OSError:
                failed.append(file.name)
        detail = ' Restauração incompleta: ' + ', '.join(failed) if failed else ' Arquivos anteriores restaurados.'
        raise ValueError(f'Falha ao enviar ao controle.{detail} Backup: {backup}') from error
    return {'target': str(target), 'backup': str(backup), 'files': [f.name for f in targets],
            'sha256': expected_hash.hex()}
