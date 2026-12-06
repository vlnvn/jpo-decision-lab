from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_two_application_sources_under_1000_lines():
    for path in ('api/index.py', 'web/index.html'):
        assert len((ROOT/path).read_text(encoding='utf-8').splitlines()) < 1000
    assert not (ROOT/'server').exists()
    assert not any((ROOT/'web'/p).exists() for p in ('app.js','styles.css','studio.css'))

def test_served_frontend(client):
    response = client.get('/')
    assert response.status_code == 200
    assert '<style>' in response.text and '<script>' in response.text
    assert 'api.index:app' in response.text
    assert client.get('/api/health').status_code == 200
