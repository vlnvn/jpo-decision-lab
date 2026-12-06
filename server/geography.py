"""Containment against the versioned generalized study boundary, not legal cadastral verification."""
from functools import lru_cache
import json
from pathlib import Path
import math

# GeoJSON adalah aset versi deployment; cache proses menghindari pembacaan disk berulang.
@lru_cache(maxsize=1)
def boundary():
    path = Path(__file__).resolve().parents[1] / 'web' / 'data' / 'jatinangor.geojson'
    return json.loads(path.read_text(encoding='utf-8'))['features'][0]['geometry']

def ring_position(x, y, ring):
    """Return 0 outside, 1 inside, 2 on boundary."""
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        # Cross product dan bounding box mendeteksi titik pada segmen dengan toleransi numerik.
        cross = (x-ax)*(by-ay) - (y-ay)*(bx-ax)
        if abs(cross) <= 1e-12 and min(ax,bx)-1e-12 <= x <= max(ax,bx)+1e-12 and min(ay,by)-1e-12 <= y <= max(ay,by)+1e-12:
            return 2
        # Ray casting: paritas jumlah perpotongan garis horizontal menentukan apakah titik berada di dalam ring.
        if (ay > y) != (by > y) and x < ax + (y-ay)*(bx-ax)/(by-ay):
            inside = not inside
    return int(inside)

def covers(latitude, longitude):
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return False
    # GeoJSON memakai [longitude, latitude], sedangkan parameter API latitude, longitude. Balik urutan saat uji ring.
    geometry = boundary()
    polygons = [geometry['coordinates']] if geometry['type']=='Polygon' else geometry['coordinates']
    # Covers menerima interior dan tepi poligon, tetapi menolak interior hole; hasil bukan bukti lokasi penyeberangan nyata.
    for outer, *holes in polygons:
        if ring_position(longitude, latitude, outer) and not any(ring_position(longitude, latitude, hole)==1 for hole in holes):
            return True
    return False
