"""Read a bounded WGS84 location hint from local GeoJSON or KML files."""
import json
import math
import xml.etree.ElementTree as ET


def location_hint(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 5_000_000:
        return None
    points = []

    def pair(value):
        if not isinstance(value, (tuple, list)) or len(value) < 2:
            return
        lon, lat = value[:2]
        if (type(lon) in (int, float) and type(lat) in (int, float)
                and math.isfinite(lon) and math.isfinite(lat)
                and -180 <= lon <= 180 and -85 <= lat <= 85):
            points.append((lon, lat))

    def coordinates(value):
        if not isinstance(value, list):
            return
        if value and isinstance(value[0], (int, float)):
            pair(value)
        else:
            for item in value:
                coordinates(item)

    def geometry(value):
        if not isinstance(value, dict):
            return
        crs = value.get('crs')
        if crs and crs.get('properties', {}).get('name') not in (
                'urn:ogc:def:crs:OGC:1.3:CRS84', 'EPSG:4326', 'urn:ogc:def:crs:EPSG::4326'):
            return
        kind = value.get('type')
        if kind == 'FeatureCollection':
            for feature in value.get('features', []):
                geometry(feature)
        elif kind == 'Feature':
            geometry(value.get('geometry'))
        elif kind == 'GeometryCollection':
            for item in value.get('geometries', []):
                geometry(item)
        elif kind in ('Point', 'MultiPoint', 'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'):
            coordinates(value.get('coordinates'))

    try:
        if path.suffix.lower() in ('.geojson', '.json'):
            geometry(json.loads(path.read_text(encoding='utf-8')))
        elif path.suffix.lower() == '.kml':
            for node in ET.parse(path).getroot().iter():
                if node.tag.split('}')[-1] == 'coordinates':
                    for token in (node.text or '').split():
                        pair([float(x) for x in token.split(',')[:2]])
    except (OSError, ValueError, TypeError, AttributeError, RecursionError, ET.ParseError):
        return None
    if not points:
        return None
    west, east = min(x for x, y in points), max(x for x, y in points)
    south, north = min(y for x, y in points), max(y for x, y in points)
    # Do not guess the center of data spanning the antimeridian.
    if east - west > 180:
        return None
    return {'center': {'lat': (south + north) / 2, 'lon': (west + east) / 2},
            'bounds': [[south, west], [north, east]], 'points': len(points), 'source': path.name}
