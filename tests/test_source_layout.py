from pathlib import Path
import json, re
ROOT = Path(__file__).resolve().parents[1]

def test_application_sources_under_2000_lines():
    sources = [p for directory in ('api','server','web') for p in (ROOT/directory).rglob('*')
               if p.is_file() and p.suffix in ('.py','.js','.html','.css')]
    assert sum(len(p.read_text(encoding='utf-8').splitlines()) for p in sources) < 2000
    assert (ROOT/'server/fuzzy_ahp/weights.py').exists()
    assert (ROOT/'server/topsis/ranking.py').exists()
    assert (ROOT/'server/map/geometry.py').exists()

def test_served_frontend(client):
    response = client.get('/')
    assert response.status_code == 200
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', response.text)
    assert len(assets) == 15
    for url in assets:
        assert client.get(url).status_code == 200, url
    assert client.get('/api/health').status_code == 200

def test_geojson_endpoint_matches_asset(client):
    expected = json.loads((ROOT/'web/data/jatinangor.geojson').read_text(encoding='utf-8'))
    actual = client.get('/api/geography/jatinangor').json()
    actual.pop('reference_areas')
    assert actual == expected
