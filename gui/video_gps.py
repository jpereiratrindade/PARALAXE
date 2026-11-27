"""Read DJI SRT positions and write traceable GPS EXIF on derived JPEGs."""
import hashlib
import math
from pathlib import Path
import re


def read_srt(path):
    path = Path(path)
    if path.is_symlink() or path.stat().st_size > 50_000_000:
        raise ValueError('SRT inválido ou maior que 50 MB.')
    raw = path.read_bytes()
    rows = []
    def seconds(text):
        h, m, s, ms = map(int, re.split(r'[:,]', text))
        return h * 3600 + m * 60 + s + ms / 1000
    for block in re.split(r'\n\s*\n', raw.decode('utf-8-sig').replace('\r\n', '\n').strip()):
        timing = re.search(r'(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})', block)
        frame = re.search(r'FrameCnt:\s*(\d+)', block)
        captured = re.search(r'\b(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.(\d{3})', block)
        if not timing or not frame or not captured:
            raise ValueError('SRT DJI incompleto: faltam tempo, quadro ou data.')
        values = {}
        for field in ('latitude', 'longitude', 'rel_alt', 'abs_alt'):
            match = re.search(r'\b' + field + r':\s*([+-]?[\d.]+)', block)
            if not match:
                raise ValueError('SRT sem ' + field)
            values[field] = float(match[1])
        if (not all(math.isfinite(v) for v in values.values())
                or not -90 <= values['latitude'] <= 90 or not -180 <= values['longitude'] <= 180
                or values['latitude'] == values['longitude'] == 0):
            raise ValueError('Coordenada inválida no SRT.')
        row = dict(values, frame=int(frame[1]) - 1, start=seconds(timing[1]), end=seconds(timing[2]),
                   captured=captured[1].replace('-', ':'), subseconds=captured[2])
        if row['frame'] != len(rows) or row['end'] <= row['start'] or (rows and row['start'] < rows[-1]['end'] - .002):
            raise ValueError('SRT com quadros ausentes, duplicados ou tempos inconsistentes.')
        rows.append(row)
    if not rows:
        raise ValueError('SRT vazio.')
    return rows, hashlib.sha256(raw).hexdigest()


def companion_srt(source):
    source = Path(source)
    matches = [p for p in source.parent.iterdir() if p.stem == source.stem and p.suffix.lower() == '.srt']
    if len(matches) > 1:
        raise ValueError('Mais de um SRT para o vídeo.')
    return matches[0] if matches else None


def validate_video(rows, fps, count):
    if len(rows) != count or not math.isfinite(fps) or fps <= 0:
        raise ValueError('SRT e vídeo têm quantidades de quadros diferentes.')
    if any(abs(row['start'] - row['frame'] / fps) > .05 for row in rows):
        raise ValueError('Tempos do SRT não correspondem à taxa de quadros do vídeo.')
    if abs(rows[-1]['end'] - count / fps) > .05:
        raise ValueError('Duração do SRT não corresponde à duração do vídeo.')


def save_gps_jpeg(frame, path, position):
    from PIL import Image
    from PIL.TiffImagePlugin import IFDRational
    def rational(value):
        return IFDRational(round(value * 1_000_000), 1_000_000)
    def dms(value):
        value = abs(value)
        degrees = int(value)
        minutes = int((value - degrees) * 60)
        return (IFDRational(degrees), IFDRational(minutes), rational(((value - degrees) * 60 - minutes) * 60))
    lat, lon, alt = position['latitude'], position['longitude'], position['abs_alt']
    exif = Image.Exif()
    exif[34853] = {0: b'\x02\x03\x00\x00', 1: 'N' if lat >= 0 else 'S', 2: dms(lat),
                   3: 'E' if lon >= 0 else 'W', 4: dms(lon), 5: 0 if alt >= 0 else 1,
                   6: rational(abs(alt)), 18: 'WGS-84'}
    # SRT does not declare timezone or vertical datum: do not invent GPS UTC or a datum conversion.
    exif[36867] = position['captured']
    exif[37521] = position['subseconds']
    exif[270] = 'GPS from matching DJI SRT; altitude datum unverified; see extraction.json'
    Image.fromarray(frame[:, :, ::-1]).save(path, 'JPEG', quality=95, exif=exif)
