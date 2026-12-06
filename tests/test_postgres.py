"""Integration checks using an isolated PostgreSQL database provisioned by CI."""
import os
import pytest
from fastapi.testclient import TestClient
from api.index import app
from api import index as database

pytestmark=pytest.mark.skipif(not os.environ.get('JPO_DATABASE_URL'),reason='CI PostgreSQL service not configured')

def test_postgres_persistent_workspace_and_atomic_rollback():
    # The CI service is fresh; never run this test against a real study database.
    dsn=os.environ['JPO_DATABASE_URL']
    if not dsn.endswith('/jpo_test'):
        pytest.skip('Requires the dedicated jpo_test database')
    with TestClient(app) as client:
        assert client.get('/api/health').json()['storage']=='postgresql'
        create=client.post('/api/candidates',json={'label':'Titik integrasi'})
        assert create.status_code==200,create.text
        assert client.delete('/api/candidates/A2').status_code==200
        demo=client.post('/api/workspace/demo',json={'seed':202611,'confirm':'REPLACE_WORKSPACE_WITH_SYNTHETIC'})
        assert demo.status_code==200,demo.text
        ranking=client.post('/api/rankings')
        assert ranking.status_code==200,ranking.text
        previous=ranking.json()
        assert previous['runs'][0]['id']>0
        assert previous['readiness']['measured']==56
    # New TestClient lifespan and entirely new database connection.
    with TestClient(app) as client:
        state=client.get('/api/workspace').json()
        assert state['dataset_hash']==previous['dataset_hash']
        assert state['runs']==previous['runs']
        assert 'A2' not in [c['id'] for c in state['candidates']]
        assert any(c['id']=='A5' for c in state['candidates'])
        assert client.post('/api/workspace/clear',json={'confirm':'CLEAR_ALL_RESEARCH_DATA'}).status_code==200
        header='candidate_id,criterion_code,value,origin,checked,source,period\n'
        content=header+'A1,C1.1,2,field,0,Survei uji,Periode uji\nA3,C1.1,-1,field,0,Survei uji,Periode uji\n'
        failed=client.post('/api/import/measurements.csv',json={'csv_text':content,'confirm':'IMPORT_FIELD_MEASUREMENTS'})
        assert failed.status_code==422
        assert not client.get('/api/workspace').json()['measurements']
        valid=content.splitlines()[0]+'\n'+content.splitlines()[1]+'\n'
        imported=client.post('/api/import/measurements.csv',json={'csv_text':valid,'confirm':'IMPORT_FIELD_MEASUREMENTS'})
        assert imported.status_code==200,imported.text
    with database.connect() as db:
        assert db.execute('SELECT value FROM measurements WHERE candidate_id=?',('A1',)).fetchone()[0]==2
