"""Bounded binary PLY extent scan and a conservative raster memory estimate."""
import math
from pathlib import Path
import struct


def mesh_extent(path):
    types = {'float':'f','float32':'f','double':'d','float64':'d','char':'b','int8':'b',
             'uchar':'B','uint8':'B','short':'h','int16':'h','ushort':'H','uint16':'H',
             'int':'i','int32':'i','uint':'I','uint32':'I'}
    with Path(path).open('rb') as file:
        fmt, count, properties, vertex = None, None, [], False
        for _ in range(512):
            line = file.readline(1024).decode('ascii').strip()
            fields = line.split()
            if fields[:1] == ['format']: fmt = fields[1]
            if fields[:1] == ['element']:
                vertex = fields[1] == 'vertex'
                if vertex: count = int(fields[2])
            if fields[:1] == ['property'] and vertex:
                if len(fields) != 3 or fields[1] not in types: raise ValueError('Unsupported PLY vertex layout')
                properties.append((fields[2],types[fields[1]]))
            if line == 'end_header': break
        else: raise ValueError('PLY header too long')
        if fmt not in ('binary_little_endian','binary_big_endian') or not count or count > 10_000_000:
            raise ValueError('Unsupported PLY format or size')
        names = [p[0] for p in properties]
        x, y = names.index('x'), names.index('y')
        record = struct.Struct(('<' if fmt == 'binary_little_endian' else '>') + ''.join(p[1] for p in properties))
        low, high = [math.inf, math.inf], [-math.inf, -math.inf]
        remaining = count
        while remaining:
            size = min(remaining, 65536)
            payload = file.read(size * record.size)
            if len(payload) != size * record.size: raise ValueError('Truncated PLY')
            for row in record.iter_unpack(payload):
                for i, value in enumerate((row[x],row[y])):
                    if not math.isfinite(value): raise ValueError('Nonfinite mesh coordinate')
                    low[i] = min(low[i],value); high[i] = max(high[i],value)
            remaining -= size
        return [high[i]-low[i] for i in range(2)]


def raster_budget(mesh, resolution_cm, memory_bytes):
    if not Path(mesh).is_file(): return None
    try:
        width, height = mesh_extent(mesh)
    except (OSError, ValueError, UnicodeError, struct.error, IndexError) as error:
        return {'unavailable':str(error)}
    pixels = [max(1,math.ceil(v/(resolution_cm/100))) for v in (width,height)]
    raw = pixels[0]*pixels[1]*4
    estimate = raw*3
    return {'extent_m':[width,height], 'pixels':pixels, 'minimum_rgba_bytes':raw,
            'working_estimate_bytes':estimate, 'memory_bytes':memory_bytes,
            'unsafe': bool(memory_bytes and estimate > memory_bytes*.6),
            'method':'RGBA 8-bit plus three working buffers; heuristic, not a measured peak.'}
