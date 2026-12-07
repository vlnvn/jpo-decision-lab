from __future__ import annotations
import json
import pytest


def demo(client,seed=202611):
    response=client.post('/api/workspace/demo',json={'seed':seed,'confirm':'REPLACE_WORKSPACE_WITH_SYNTHETIC'})
    assert response.status_code==200,response.text
    return response.json()

def rank(client):
    r=client.post('/api/rankings',json={})
    assert r.status_code==200,r.text
    return r.json()

def test_empty_blocks_ranking(client):
    data=client.get('/api/workspace').json()
    assert data['readiness']=={'measured':0,'expected':56,'complete':False,'experts':0,'mode':'empty','coordinates_verified':0,'identities_verified':0,
                                'identities_required':False,'judgments_complete':False,'has_baseline':False}
    assert client.post('/api/rankings',json={}).status_code==422

def test_demo_reproducible_and_distinct(client):
    a=demo(client,202611)
    assert len(a['measurements'])==56 and all(r['origin']=='synthetic' for r in a['measurements'])
    values_a=[r['value'] for r in a['measurements']]
    assert a['readiness']['complete']
    b=demo(client,202611)
    assert values_a==[r['value'] for r in b['measurements']]
    c=demo(client,202612)
    assert values_a!=[r['value'] for r in c['measurements']]
    assert all(r['latitude'] is None for r in c['candidates'])
    assert sum(r['checked'] for r in c['measurements'])==56

def test_ranking_and_provenance(client):
    demo(client)
    response=rank(client)
    run=response['runs'][0]
    assert run['mode']=='synthetic' and not run['stale']
    assert run['result']['type']=='SIMULATION'
    scores=run['result']['topsis']['ranked']
    assert len(scores)==4 and {r['candidate_id'] for r in scores}=={'A1','A2','A3','A4'}
    assert all(0<=r['score']<=1 for r in scores)
    assert len(run['result']['weights']['weights'])==14
    assert sum(run['result']['weights']['weights'])==pytest.approx(1,abs=1e-12)
    assert len(run['result']['sensitivity'])==10
    assert max(x['cr'] for x in run['result']['weights']['diagnostics'])<=.1

def test_observation_requires_current_baseline_and_staleness(client):
    demo(client)
    input_={'candidate_id':'A1','pedestrians_hour':231,'peak_15min':62,'vehicles_hour':1168,'speed_kmh':39.5,'calibrated':False,'source':'Skenario tambahan, bukan pengukuran','period':'Sesi demo 60 menit'}
    assert client.post('/api/observations',json=input_).status_code==409
    before=rank(client)['dataset_hash']
    r=client.post('/api/observations',json=input_)
    assert r.status_code==200,r.text
    id=r.json()['observations'][0]['id']
    result=client.post(f'/api/observations/{id}/apply',json={})
    assert result.status_code==200,result.text
    a=result.json();assert a['dataset_hash']!=before and a['runs'][0]['stale']
    values={x['code']:x['value'] for x in a['measurements'] if x['candidate_id']=='A1'}
    assert values['C1.3']==1168 and values['C2.1']==231 and values['C2.2']==62
    assert values['C1.2']!=39.5 # not calibrated
    assert client.post(f'/api/observations/{id}/apply',json={}).status_code==409
    last=rank(client);assert not last['runs'][0]['stale']
    assert len(last['runs'])==2

def test_no_fake_maps(client):
    demo(client)
    assert not any(c['coordinate_verified'] for c in client.get('/api/workspace').json()['candidates'])
    r=client.put('/api/candidates/A1',json={'label':'Area Unpad/BNI','latitude':-6.929,'longitude':107.774,'coordinate_verified':True,'coordinate_source':None,'identity_verified':False})
    assert r.status_code==422
    r=client.put('/api/candidates/A1',json={'label':'Area Unpad/BNI','latitude':-6.929,'longitude':107.774,'coordinate_verified':False,'coordinate_source':'Coordinate draft only','identity_verified':False})
    assert r.status_code==200 and not r.json()['candidates'][0]['coordinate_verified']

def test_field_data_isolated_from_synthetic(client):
    demo(client)
    r=client.put('/api/measurements',json={'candidate_id':'A1','code':'C1.1','value':5,'source':'Pengukuran eksperimen','period':'2026-11-22, 12:00 WIB','checked':True})
    assert r.status_code==409
    assert client.post('/api/workspace/clear',json={'confirm':'CLEAR_ALL_RESEARCH_DATA'}).status_code==200
    r=client.put('/api/measurements',json={'candidate_id':'A1','code':'C4.2','value':4.3,'source':'Survei tim','period':'2026-11-22','checked':True})
    assert r.status_code==422
    r=client.put('/api/measurements',json={'candidate_id':'A1','code':'C4.2','value':4,'source':'Survei tim','period':'2026-11-22','checked':False})
    assert r.status_code==200 and r.json()['mode']=='field'
    assert r.json()['readiness']['measured']==0

def test_field_ranking_requires_id_confirmation(client):
    demo_data=demo(client)
    measurements=demo_data['measurements'];judgments=demo_data['judgments']
    client.post('/api/workspace/clear',json={'confirm':'CLEAR_ALL_RESEARCH_DATA'})
    for r in measurements:
        x=client.put('/api/measurements',json={'candidate_id':r['candidate_id'],'code':r['code'],'value':r['value'],'source':'Fixture pengujian validasi input API','period':'Minggu pengujian tanpa klaim lokasi','checked':True})
        assert x.status_code==200
    e=client.post('/api/experts',json={'name':'Panel uji input'});assert e.status_code==200
    expert_id=e.json()['experts'][0]['id']
    x=client.put('/api/judgments',json={'expert_id':expert_id,'pairs':[{'level':j['level'],'i':j['pair_i'],'j':j['pair_j'],'intensity':j['intensity']} for j in judgments]})
    assert x.status_code==200
    assert client.post('/api/rankings',json={}).status_code==422
    for c in demo_data['candidates']:
        x=client.put('/api/candidates/'+c['id'],json={'label':c['label'],'identity_verified':True})
        assert x.status_code==200
    x=rank(client)
    assert x['runs'][0]['result']['type']=='FIELD_UNVALIDATED'

def test_export_contains_sources_and_audit(client):
    demo(client)
    r=client.get('/api/export');assert r.status_code==200
    assert r.json()['mode']=='synthetic'
    assert r.headers['content-disposition'].endswith('jpo-research-workspace.json"')
    assert r.json()['audit'][0]['action']=='scenario_generated'


def test_count_domain_and_period_warning(client):
    demo(client)
    before=rank(client)
    assert before['runs'][0]['result']['data_quality']['comparable_periods']
    inp={'candidate_id':'A1','pedestrians_hour':218,'peak_15min':55,'vehicles_hour':1089,'calibrated':False,'source':'Skenario inspeksi baru bukan survei','period':'Pengamatan hanya lokasi A1'}
    o=client.post('/api/observations',json=inp).json()['observations'][0]
    assert client.post(f"/api/observations/{o['id']}/apply",json={}).status_code==200
    a=rank(client)
    q=a['runs'][0]['result']['data_quality']
    assert not q['comparable_periods']
    assert {x['criterion'] for x in q['period_warnings']}=={'C1.3','C2.1','C2.2'}
    client.post('/api/workspace/clear',json={'confirm':'CLEAR_ALL_RESEARCH_DATA'})
    invalid=client.put('/api/measurements',json={'candidate_id':'A1','code':'C1.3','value':1.5,'source':'Uji bilangan bulat','period':'satu jam','checked':True})
    assert invalid.status_code==422


def test_admin_geography_is_reproducible_and_not_a_candidate_site(client):
    r=client.get('/api/geography/jatinangor')
    assert r.status_code==200
    assert r.headers.get('cache-control') == 'no-store'
    body=r.json()
    feature=body['features'][0]
    assert feature['properties']['code']=='32.11.15'
    assert feature['geometry']['type']=='Polygon'
    ring=feature['geometry']['coordinates'][0]
    assert len(ring) >= 300 and ring[0] == ring[-1]
    assert len(body['reference_areas']) == 4
    assert body['metadata']['boundary_kind']=='generalized visual administrative boundary'
    assert 'not legal' in body['metadata']['fitness']
    assert not any(c['coordinate_verified'] for c in client.get('/api/workspace').json()['candidates'])

def test_validation_errors_are_readable_indonesian(client):
    r=client.put('/api/measurements',json={'candidate_id':'A1','code':'C1.1','value':-1,'source':'abcd','period':'abc'})
    assert r.status_code==422 and isinstance(r.json()['detail'],str)
    assert r.json()['detail'].startswith('Nilai: minimal 0')
    demo(client);rank(client)
    r=client.post('/api/observations',json={'candidate_id':'A1','pedestrians_hour':10,'peak_15min':50,'vehicles_hour':1,'source':'abcd','period':'abc'})
    assert r.status_code==422 and 'Puncak 15 menit' in r.json()['detail']
    r=client.post('/api/observations',json={'candidate_id':'A1','pedestrians_hour':10.5,'peak_15min':5,'vehicles_hour':1,'source':'abcd','period':'abc'})
    assert r.status_code==422 and 'bilangan bulat' in r.json()['detail']

def test_incomplete_data_message_is_actionable(client):
    r=client.post('/api/rankings',json={})
    assert r.status_code==422 and 'Belum ada data' in r.json()['detail']
    client.put('/api/measurements',json={'candidate_id':'A1','code':'C1.1','value':1,'source':'Survei tim','period':'2026-11','checked':True})
    detail=client.post('/api/rankings',json={}).json()['detail']
    assert '55 dari 56' in detail and 'A1/C1.2' in detail

def _field_workspace(client,overrides=None):
    data=demo(client);client.post('/api/workspace/clear',json={'confirm':'CLEAR_ALL_RESEARCH_DATA'})
    for r in data['measurements']:
        value=(overrides or {}).get((r['candidate_id'],r['code']),r['value'])
        client.put('/api/measurements',json={'candidate_id':r['candidate_id'],'code':r['code'],'value':value,'source':'Fixture uji','period':'Periode uji','checked':True})
    for c in data['candidates']:
        client.put('/api/candidates/'+c['id'],json={'label':c['label'],'identity_verified':True})
    return [{'level':j['level'],'i':j['pair_i'],'j':j['pair_j'],'intensity':j['intensity']} for j in data['judgments']]

def test_expert_can_be_removed_and_judgments_cleared(client):
    pairs_=_field_workspace(client)
    good=client.post('/api/experts',json={'name':'Ahli lalu lintas'}).json()['experts'][0]['id']
    typo=client.post('/api/experts',json={'name':'Ahli salah ketik'}).json()['experts'][1]['id']
    assert client.post('/api/experts',json={'name':'ahli lalu lintas'}).status_code==409
    st=client.put('/api/judgments',json={'expert_id':good,'pairs':pairs_}).json()
    status={s['expert_id']:s for s in st['judgment_status']}
    assert status[good]['complete'] and status[good]['consistent'] and not status[typo]['complete']
    blocked=client.post('/api/rankings',json={})
    assert blocked.status_code==422 and 'Ahli salah ketik' in blocked.json()['detail']
    removed=client.delete(f'/api/experts/{typo}')
    assert removed.status_code==200 and [e['id'] for e in removed.json()['experts']]==[good]
    assert removed.json()['readiness']['judgments_complete']
    rank(client)
    cleared=client.put('/api/judgments',json={'expert_id':good,'pairs':[{'level':'main','i':0,'j':1,'intensity':None}]}).json()
    main=next(l for l in cleared['judgment_status'][0]['levels'] if l['level']=='main')
    assert main['filled']==9 and not main['complete']
    assert client.delete('/api/experts/9999').status_code==404

def test_synthetic_panel_cannot_be_deleted_individually(client):
    data=demo(client)
    assert client.delete(f"/api/experts/{data['experts'][0]['id']}").status_code==409

def test_multiple_observations_before_rerun_and_rank_comparison(client):
    demo(client);first=rank(client)['runs'][0]['result']
    assert first['comparison_with_previous'] is None
    ids=[]
    for cid,ped in (('A1',540),('A4',530)):
        r=client.post('/api/observations',json={'candidate_id':cid,'pedestrians_hour':ped,'peak_15min':140,'vehicles_hour':1850,'source':'Skenario uji','period':'Sesi validasi 1'})
        assert r.status_code==200,r.text;ids.append(r.json()['observations'][0]['id'])
    for i in ids:assert client.post(f'/api/observations/{i}/apply',json={}).status_code==200
    third=client.post('/api/observations',json={'candidate_id':'A2','pedestrians_hour':10,'peak_15min':5,'vehicles_hour':100,'source':'Skenario uji','period':'Sesi validasi 1'})
    assert third.status_code==200
    cmp_=rank(client)['runs'][0]['result']['comparison_with_previous']
    assert cmp_ is not None and len(cmp_['rows'])==4 and -1<=cmp_['spearman']<=1
    for row in cmp_['rows']:
        assert row['rank_change']==row['previous_rank']-row['rank']
    assert isinstance(cmp_['stable'],bool)

def test_result_contains_robustness_sections(client):
    demo(client)
    result=rank(client)['runs'][0]['result']
    assert {x['removed_id'] for x in result['leave_one_out']}=={'A1','A2','A3','A4'}
    assert all(len(s['order_ids'])==4 for s in result['sensitivity'])
    assert len(result['decision_matrix']['values'])==4 and len(result['decision_matrix']['values'][0])==14
    assert len(result['weights']['group_weights'])==5 and result['feasibility_flags']==[]

def test_feasibility_flag_marks_but_does_not_exclude(client):
    pairs_=_field_workspace(client,{('A3','C4.1'):0})
    e=client.post('/api/experts',json={'name':'Ahli uji kelayakan'}).json()['experts'][0]['id']
    client.put('/api/judgments',json={'expert_id':e,'pairs':pairs_})
    result=rank(client)['runs'][0]['result']
    assert [f['candidate_id'] for f in result['feasibility_flags']]==['A3']
    assert 'A3' in {r['candidate_id'] for r in result['topsis']['ranked']}

def test_landmark_reference_is_not_misrepresented_as_crossing_or_itb_gate(client):
    response = client.get('/api/geography/jatinangor')
    assert response.status_code == 200
    refs = response.json()['reference_areas']
    assert len(refs) == 4
    assert all(item['verified_crossing'] is False for item in refs)
    itb = next(item for item in refs if item['candidate_id'] == 'A3')
    assert 'Gerbang' not in itb['label']
    assert 'Koordinat umum' in itb['method']
    assert 'bukan titik gerbang' in itb['precision']

def test_peak_consistency_and_boundary(client):
    data=demo(client)
    for candidate in data['candidates']:
        vals={r['code']:r['value'] for r in data['measurements'] if r['candidate_id']==candidate['id']}
        assert vals['C2.1']/4<=vals['C2.2']<=vals['C2.1']
    rank(client)
    bad={'candidate_id':'A2','pedestrians_hour':272,'peak_15min':26,'vehicles_hour':100,'source':'Fixture uji','period':'Satu jam'}
    assert client.post('/api/observations',json=bad).status_code==422
    point={'label':'Titik uji','latitude':0,'longitude':0,'coordinate_source':'Fixture GPS','coordinate_verified':True}
    assert client.put('/api/candidates/A1',json=point).status_code==422
    ref=client.get('/api/geography/jatinangor').json()['reference_areas'][0]
    point.update(latitude=ref['latitude'],longitude=ref['longitude'])
    assert client.put('/api/candidates/A1',json=point).status_code==200

def test_dynamic_candidates_survive_initialize_and_demo(client):
    from server import database
    response=client.post('/api/candidates',json={'label':'Lokasi tambahan uji'})
    assert response.status_code==200,response.text
    state=response.json()
    assert state['readiness']['expected']==70 and state['candidates'][-1]['id']=='A5'
    assert client.delete('/api/candidates/A2').status_code==200
    database.initialize()
    assert 'A2' not in [x['id'] for x in client.get('/api/workspace').json()['candidates']]
    assert len(demo(client)['measurements'])==56
    assert len(rank(client)['runs'][0]['result']['topsis']['ranked'])==4

def test_criteria_configuration_and_csv_import(client):
    state=client.get('/api/workspace').json()
    rows=state['criteria']+[{'code':'C1.5','group_index':0,'label':'Indikator uji','direction':'Benefit','unit':'unit','definition':'Definisi untuk tes konfigurasi'}]
    response=client.put('/api/criteria',json={'criteria':rows,'confirm':'REPLACE_CRITERIA'})
    assert response.status_code==200,response.text
    assert response.json()['readiness']['expected']==60
    assert client.post('/api/workspace/demo',json={'seed':123,'confirm':'REPLACE_WORKSPACE_WITH_SYNTHETIC'}).status_code==409
    header='candidate_id,criterion_code,value,origin,checked,source,period\n'
    valid='A1,C1.5,1,field,1,Survei uji,Periode uji\n'
    def load(content):return client.post('/api/import/measurements.csv',json={'csv_text':content,'confirm':'IMPORT_FIELD_MEASUREMENTS'})
    assert load(header+valid+'A2,C1.5,-1,field,1,Survei uji,Periode uji\n').status_code==422
    assert not client.get('/api/workspace').json()['measurements']
    assert load(header+valid+valid).status_code==422
    assert load(header+valid.replace('field','synthetic')).status_code==422
    result=load(header+valid)
    assert result.status_code==200,result.text
    assert result.json()['measurements'][0]['checked']==0
    assert client.put('/api/criteria',json={'criteria':state['criteria'],'confirm':'REPLACE_CRITERIA'}).status_code==409

def test_checked_pedestrian_pair_is_transactional(client):
    base={'candidate_id':'A1','source':'Fixture uji','period':'Satu jam','checked':True}
    assert client.put('/api/measurements',json={**base,'code':'C2.1','value':272}).status_code==200
    assert client.put('/api/measurements',json={**base,'code':'C2.2','value':26}).status_code==422
    assert client.put('/api/measurements',json={**base,'code':'C2.2','value':68,'period':'Jam berbeda'}).status_code==422
    assert len(client.get('/api/workspace').json()['measurements'])==1
    assert client.put('/api/measurements',json={**base,'code':'C2.2','value':68}).status_code==200

def test_dynamic_study_can_rank_with_smaller_matrices(client):
    from server.fuzzy_ahp.weights import pairs
    assert client.delete('/api/candidates/A3').status_code==200
    assert client.delete('/api/candidates/A4').status_code==200
    assert client.delete('/api/candidates/A1').status_code==422
    state=client.get('/api/workspace').json()
    rows=[c for c in state['criteria'] if c['code'] in {'C1.1','C2.1','C3.1','C4.1','C5.1'}]
    rows.append({'code':'C1.5','group_index':0,'label':'Indikator uji','direction':'Benefit','unit':'unit','definition':'Kriteria tambahan khusus pengujian'})
    updated=client.put('/api/criteria',json={'criteria':rows,'confirm':'REPLACE_CRITERIA'})
    assert updated.status_code==200,updated.text
    for i,c in enumerate(updated.json()['candidates']):
        assert client.put('/api/candidates/'+c['id'],json={'label':c['label'],'identity_verified':True}).status_code==200
        for criterion in rows:
            r=client.put('/api/measurements',json={'candidate_id':c['id'],'code':criterion['code'],'value':i+1,'source':'Fixture khusus pengujian','period':'Periode uji','checked':True})
            assert r.status_code==200,r.text
    expert=client.post('/api/experts',json={'name':'Panel uji konfigurasi'}).json()['experts'][0]['id']
    comparisons=[{'level':level,'i':i,'j':j,'intensity':1} for level,n in [('main',5),('local0',2)] for i,j in pairs(n)]
    result=client.put('/api/judgments',json={'expert_id':expert,'pairs':comparisons})
    assert result.status_code==200,result.text
    assert result.json()['readiness']['judgments_complete']
    ranked=rank(client)
    assert len(ranked['runs'][0]['result']['weights']['weights'])==6
    assert len(ranked['runs'][0]['result']['topsis']['ranked'])==2
    added=client.post('/api/candidates',json={'label':'Titik tambahan uji'})
    assert added.status_code==200 and added.json()['runs'][0]['stale']
    assert client.post('/api/rankings').status_code==422

def test_synthetic_peaks_hold_across_seeds(client):
    for seed in (1,2,17,42,202611,202612,999999):
        state=demo(client,seed)
        for c in state['candidates']:
            vals={m['code']:m['value'] for m in state['measurements'] if m['candidate_id']==c['id']}
            assert vals['C2.1']/4<=vals['C2.2']<=vals['C2.1']

def test_csv_rejects_unit_and_impossible_pair(client):
    header='candidate_id,criterion_code,value,unit,origin,checked,source,period\n'
    def load(rows):return client.post('/api/import/measurements.csv',json={'csv_text':header+rows,'confirm':'IMPORT_FIELD_MEASUREMENTS'})
    assert load('A1,C2.1,272,orang/hari,field,0,Survei uji,Satu jam\n').status_code==422
    assert load('A1,C2.1,272,orang/jam,field,0,Survei uji,Satu jam\nA1,C2.2,26,orang/15 menit,field,0,Survei uji,Satu jam\n').status_code==422
    assert not client.get('/api/workspace').json()['measurements']

def test_legacy_outside_verified_coordinate_is_rechecked(client):
    from server import database
    with database.connect() as db:
        db.execute("UPDATE candidates SET latitude=0,longitude=0,coordinate_source='Fixture lama',coordinate_verified=1 WHERE id='A1'")
    database.initialize()
    state=client.get('/api/workspace').json()
    c=next(x for x in state['candidates'] if x['id']=='A1')
    assert not c['coordinate_verified'] and c['coordinate_source']=='Fixture lama'
    assert state['audit'][0]['action']=='coordinate_verification_revoked'
