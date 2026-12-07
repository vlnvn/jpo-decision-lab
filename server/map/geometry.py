import json, math
from pathlib import Path
from functools import lru_cache
from shapely.geometry import Point, shape
GEOJSON_PATH = Path(__file__).resolve().parents[2] / 'web/data/jatinangor.geojson'
def geography():
    return json.loads(GEOJSON_PATH.read_text(encoding='utf-8'))
@lru_cache(maxsize=1)
def boundary():
    return shape(geography()['features'][0]['geometry'])
def district_covers(latitude, longitude):
    # Shapely covers menerima titik di dalam dan pada tepi, bukan batas hukum.
    return math.isfinite(latitude) and math.isfinite(longitude) and boundary().covers(Point(longitude, latitude))
