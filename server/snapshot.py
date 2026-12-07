import hashlib, json
from server.catalog import GROUPS, CRITERIA, PAPER_TITLE, REFERENCES
from server.database import all_rows, workspace_mode, storage_mode
from server.fuzzy_ahp.weights import LEVELS, level_status
from server.simulation import ASSUMPTIONS
def group_sizes_for(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [sum(r['group_index']==i for r in rows) for i in range(len(GROUPS))]
def paper_catalog(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [tuple(r[k] for k in ('code','group_index','label','direction','unit','definition')) for r in rows]==CRITERIA
# SHA-256 atas input terurut menandai hasil lama sebagai stale setelah perubahan. Ini bukan tanda tangan atau audit anti-tamper.
INPUT_TABLES = ('candidates','criteria','measurements','experts','judgments')
def research_inputs(db):
    return {table:all_rows(db,table) for table in INPUT_TABLES}
def dataset_fingerprint(db, inputs=None):
    snapshot = {table:[{k:v for k,v in row.items() if k!='updated_at' or table not in ('candidates','measurements')}
                       for row in rows] for table,rows in (inputs if inputs is not None else research_inputs(db)).items()}
    return hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def ordered_experts(db, inputs=None):
    data = research_inputs(db) if inputs is None else inputs
    experts = [dict(e) for e in data['experts']]
    by_id = {e['id']: e for e in experts}
    for expert in experts:
        expert['judgments'] = {level: {} for level in LEVELS}
    for row in data['judgments']:
        by_id[row['expert_id']]['judgments'][row['level']][row['pair_i'],row['pair_j']] = row['intensity']
    return experts
def payload(db,compact=False):
    # Satu snapshot transaksi untuk tampilan, readiness dan fingerprint; hindari query berulang.
    inputs = research_inputs(db)
    candidates, criteria, measures, experts, judgments = (inputs[t] for t in INPUT_TABLES)
    observations=all_rows(db,'observations','id DESC')
    rows=db.execute('SELECT id,created_at,mode,dataset_hash,result_json FROM runs ORDER BY id DESC LIMIT 10').fetchall()
    fingerprint=dataset_fingerprint(db, inputs)
    runs=[{'id':r['id'],'created_at':r['created_at'],'mode':r['mode'],'dataset_hash':r['dataset_hash'], 'stale':r['dataset_hash']!=fingerprint,'result':json.loads(r['result_json'])} for r in rows]
    # Draft tidak ikut matriks keputusan. Nilai nol yang sudah diperiksa tetap dihitung sebagai data tersedia.
    complete={(r['candidate_id'],r['code']) for r in measures if r['checked']}
    mode=workspace_mode(db)
    judgment_status=[]
    sizes=[sum(r['group_index']==i for r in criteria) for i in range(len(GROUPS))]
    for e in ordered_experts(db, inputs):
        levels=[level_status(e['judgments'][lev],lev,sizes) for lev in LEVELS]
        judgment_status.append({'expert_id':e['id'],'levels':levels,
            'complete':all(s['complete'] for s in levels),'consistent':all(s['consistent'] for s in levels)})
    readiness={'measured':len(complete),'expected':len(candidates)*len(criteria), 'complete':len(complete)==len(candidates)*len(criteria), 'experts':len(experts), 'mode':mode,'coordinates_verified':sum(c['coordinate_verified'] for c in candidates),'identities_verified':sum(c['identity_verified'] for c in candidates),
               'identities_required':mode=='field','judgments_complete':bool(judgment_status) and all(s['complete'] and s['consistent'] for s in judgment_status),
               'has_baseline':bool(rows)}
    result={'paper':PAPER_TITLE,'storage':storage_mode(),'mode':mode,**inputs,'paper_criteria':[dict(zip(('code','group_index','label','direction','unit','definition'),row)) for row in CRITERIA],'groups':GROUPS,'judgment_status':judgment_status,'observations':observations,'runs':runs,'readiness':readiness,'references':REFERENCES,'assumptions':ASSUMPTIONS,'dataset_hash':fingerprint,'app_version':'2.0.0'}
    if not compact:result['audit']=all_rows(db,'audit','id DESC')[:60]
    return result

# Semua mutasi tercatat dan dikembalikan sebagai snapshot dalam transaksi yang sama.
def changed(db, action, detail):
    from server.database import audit
    audit(db, action, detail)
    return payload(db)
