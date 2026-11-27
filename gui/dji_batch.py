"""Inspect original DJI clips and extract a separate, GPS-tagged photo dataset."""
import hashlib
import json
import math
from pathlib import Path
import shutil

try:
    from .extraction import extract, parameters
    from .video_gps import companion_srt, read_srt, validate_video
    from .preflight import georeferencing_report
except ImportError:
    from extraction import extract, parameters
    from video_gps import companion_srt, read_srt, validate_video
    from preflight import georeferencing_report


def settings(raw):
    options = parameters(dict(raw, max_gap=raw.get('max_gap', 60.0)))
    if 'max_gap' not in raw:
        options['max_gap'] = max(5.0, options['interval'])
    for key, default in [('min_altitude', 58), ('max_altitude', 62)]:
        value = raw.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not -500 <= value <= 10000:
            raise ValueError('Altitude relativa inválida.')
        options[key] = value
    if options['min_altitude'] >= options['max_altitude']:
        raise ValueError('A altitude máxima deve ser maior que a mínima.')
    return options


def inspect_folder(folder, raw):
    import cv2
    folder = Path(folder)
    options = settings(raw)
    videos = sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.mp4', '.mov'))
    if not videos or len(videos) > 32:
        raise ValueError('Escolha uma pasta com 1 a 32 vídeos originais MP4/MOV.')
    items, fingerprint = [], []
    for video in videos:
        item = {'file': video.name, 'segments': [], 'ready': False}
        fingerprint.append((video.name, video.stat().st_size, video.stat().st_mtime_ns))
        capture = None
        try:
            srt = companion_srt(video)
            if srt is None:
                raise ValueError('Sem SRT de mesmo nome; vídeo ignorado.')
            fingerprint.append((srt.name, srt.stat().st_size, srt.stat().st_mtime_ns))
            rows, digest = read_srt(srt)
            capture = cv2.VideoCapture(str(video))
            fps, count = capture.get(cv2.CAP_PROP_FPS), int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            if not capture.isOpened():
                raise ValueError('Não foi possível abrir o vídeo.')
            validate_video(rows, fps, count)
            item.update(srt=srt.name, sha256=digest, frames=count, fps=fps,
                        width=int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), height=int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            start = None
            for i, row in enumerate(rows):
                inside = options['min_altitude'] <= row['rel_alt'] <= options['max_altitude']
                if inside and start is None:
                    start = i
                if start is not None and (not inside or i == len(rows) - 1):
                    end = i if inside else i - 1
                    # Stay inside the selected altitude window despite rounding to video frames.
                    if (end - start) / fps >= max(2 * options['interval'], .2):
                        item['segments'].append({'start': start / fps, 'end': end / fps, 'first_frame': start, 'last_frame': end})
                    start = None
            if len(item['segments']) > 128:
                raise ValueError('Muitos trechos fragmentados; revise a faixa de altitude.')
            item['ready'] = bool(item['segments'])
            if not item['ready']:
                item['reason'] = 'Sem trecho suficientemente longo na faixa de altitude escolhida.'
        except (OSError, ValueError) as error:
            item['reason'] = str(error)
        finally:
            if capture is not None:
                capture.release()
        items.append(item)
    signature = hashlib.sha256(json.dumps([fingerprint, options], sort_keys=True).encode()).hexdigest()
    return {'files': items, 'ready': any(item['ready'] for item in items), 'fingerprint': signature, 'options': options,
            'notice': 'Altitudes relativas selecionam os trechos; o GPS gravado usa altitude absoluta do SRT sem conversão de datum. Revise exclusões, precisão e origem antes de extrair.'}


def extract_folder(folder, destination, raw, expected):
    destination = Path(destination)
    if not (destination / 'images').is_dir() or any((destination / 'images').iterdir()):
        raise ValueError('O destino deve ser um projeto novo com images/ vazia.')
    inventory = inspect_folder(folder, raw)
    if not inventory['ready'] or inventory['fingerprint'] != expected:
        raise ValueError('Os arquivos ou parâmetros mudaram. Revise a pasta novamente.')
    (destination / 'source_inventory.json').write_text(json.dumps(inventory, indent=2, ensure_ascii=False))
    report = {'application': 'Paralaxe', 'complete': False, 'parameters': inventory['options'], 'sources': [], 'frames': [],
              'notice': inventory['notice']}
    manifest = destination / 'extraction.json'
    manifest.write_text(json.dumps(report, indent=2))
    try:
        for clip_index, item in enumerate(inventory['files']):
            if not item['ready']:
                continue
            shutil.copyfile(Path(folder) / item['srt'], destination / f'source_{clip_index:03d}.srt')
            for part_index, part in enumerate(item['segments']):
                prefix = f'{clip_index:03d}_{part_index:03d}'
                segment = destination / 'sources' / prefix
                (segment / 'images').mkdir(parents=True)
                options = dict(inventory['options'], start=part['start'], end=part['end'])
                result = extract(Path(folder) / item['file'], segment, options)
                for row in result['frames']:
                    if row['accepted']:
                        name = prefix + '_' + row['file']
                        shutil.move(str(segment / 'images' / row['file']), str(destination / 'images' / name))
                        report['frames'].append(dict(row, file=name, source=item['file']))
                report['sources'].append({'file': item['file'], 'manifest': str((segment / 'extraction.json').relative_to(destination)),
                                          'accepted': result['accepted'], 'georeferencing': result['georeferencing']})
                manifest.write_text(json.dumps(report, indent=2, ensure_ascii=False))
        report['accepted'] = len(report['frames'])
        report['georeferencing'] = georeferencing_report(sorted((destination / 'images').glob('*.jpg')), [])
        report['complete'] = report['accepted'] >= 3 and report['georeferencing']['ready']
        if not report['complete']:
            raise ValueError('Não foi possível produzir pelo menos três fotos com GPS válido.')
        features = [{'type': 'Feature', 'properties': {'file': row['file'], 'source': row['source'], 'frame': row['frame'],
                     'altitude_srt': row['gps']['abs_alt'], 'vertical_datum': 'unverified'},
                     'geometry': {'type': 'Point', 'coordinates': [row['gps']['longitude'], row['gps']['latitude']]}} for row in report['frames']]
        (destination / 'photo_positions.geojson').write_text(json.dumps({'type': 'FeatureCollection', 'features': features}))
    finally:
        manifest.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Extração DJI concluída: {report['accepted']} fotos com GPS. Revise antes de reconstruir.", flush=True)
    return report


if __name__ == '__main__':
    import sys
    if sys.argv[1] == 'inspect':
        print(json.dumps(inspect_folder(sys.argv[2], json.loads(sys.argv[3])), allow_nan=False))
    elif sys.argv[1] == 'extract':
        extract_folder(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]), sys.argv[5])
    else:
        raise SystemExit('Modo inválido.')
