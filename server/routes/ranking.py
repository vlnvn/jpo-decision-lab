import json
from fastapi import APIRouter
from server.database import DB, all_rows, now, audit, workspace_mode
from server.schemas import FEASIBILITY_RULES, fail
from server.snapshot import payload, group_sizes_for, dataset_fingerprint, ordered_experts
from server.fuzzy_ahp.weights import calculate_weights
from server.topsis.ranking import topsis
from server.topsis.robustness import sensitivity, leave_one_out, spearman
from server.routes.measurements import pedestrian_pair_error
router = APIRouter()
@router.post('/api/rankings')
# Orkestrator ranking: validasi input -> Fuzzy AHP dan CR -> TOPSIS -> robustness -> simpan snapshot dan audit atomik.
def compute_rankings(db: DB):
    c=all_rows(db,'candidates','id');criteria=all_rows(db,'criteria','group_index,code')
    measurements=all_rows(db,'measurements','candidate_id,code')
    values={(r['candidate_id'],r['code']):r for r in measurements if r['checked']}
    if workspace_mode(db) not in ('synthetic','field'):fail(422,'Belum ada data. Mulai simulasi atau isi data penelitian terlebih dahulu.')
    missing=[f"{x['id']}/{cr['code']}" for x in c for cr in criteria if (x['id'],cr['code']) not in values]
    if missing:
        more=f' dan {len(missing)-8} lainnya' if len(missing)>8 else ''
        fail(422,f"Data belum lengkap: {len(missing)} dari {len(c)*len(criteria)} nilai belum diisi atau belum ditandai diperiksa ({', '.join(missing[:8])}{more}).")
    if workspace_mode(db)=='field':
        pending=[x['id'] for x in c if not x['identity_verified']]
        if pending:fail(422,f"Konfirmasi identitas kandidat {', '.join(pending)} terlebih dahulu (Ikhtisar lokasi → ✎ → Nama dan definisi titik sudah dikonfirmasi tim).")
    for x in c:
        error=pedestrian_pair_error(values.get((x['id'],'C2.1')),values.get((x['id'],'C2.2')))
        if error:fail(422,f"{x['id']}: {error}. Perbarui data atau buat ulang simulasi.")
    experts=ordered_experts(db)
    ids=[x['id'] for x in c]
    try:
        weights=calculate_weights(experts,group_sizes_for(db))
        # Baris = kandidat, kolom = kriteria dalam urutan group_index,code; urutan yang sama dipakai untuk bobot dan arah.
        matrix=[[values[x['id'],cr['code']]['value'] for cr in criteria] for x in c]
        directions=[cr['direction'] for cr in criteria]
        rank=topsis(matrix,weights['weights'],directions)
        comparison=topsis(matrix,weights['crisp_weights'],directions)
        sens=sensitivity(matrix,weights['weights'],directions,group_sizes=group_sizes_for(db))
        loo=leave_one_out(matrix,weights['weights'],directions)
    except (ValueError,OverflowError,ZeroDivisionError) as exc:fail(422,str(exc))
    for rs in (rank,comparison):
        for record in rs['ranked']:record['candidate_id']=ids[record['candidate_index']]
    for s in sens:
        s['leader_id']=ids[s['leader_index']];s['leader_ids']=[ids[i] for i in s['leader_indices']];s['order_ids']=[ids[i] for i in s['order']]
    for item in loo:
        item['removed_id']=ids[item['removed_index']];item['order_ids']=[ids[i] for i in item['order']]
        item['reversal_ids']=[[ids[a],ids[b]] for a,b in item['reversals']]
    # Flag kelayakan adalah peringatan non-kompensatoris, bukan penghapusan kandidat dari ranking.
    feasibility=[]
    for x in c:
        reasons=[text for code,rule,text in FEASIBILITY_RULES if (x['id'],code) in values and rule(values[x['id'],code]['value'])]
        if reasons:feasibility.append({'candidate_id':x['id'],'reasons':reasons})
    previous=db.execute('SELECT id,result_json FROM runs WHERE mode=? ORDER BY id DESC LIMIT 1',(workspace_mode(db),)).fetchone()
    change=None
    if previous:
        old={r['candidate_id']:r for r in json.loads(previous['result_json'])['topsis']['ranked']}
        # Perbandingan historis hanya dilakukan jika himpunan alternatif dan urutan kode kriteria sama.
        if set(old)==set(ids) and json.loads(previous['result_json'])['decision_matrix']['criteria']==[cr['code'] for cr in criteria]:
            new_pos={r['candidate_id']:r['rank'] for r in rank['ranked']}
            old_pos={r['candidate_id']:r['rank'] for r in old.values()}
            rows=[{'candidate_id':r['candidate_id'],'previous_rank':old[r['candidate_id']]['rank'],'rank':r['rank'],
                   'rank_change':old[r['candidate_id']]['rank']-r['rank'],'previous_score':old[r['candidate_id']]['score'],
                   'score_change':r['score']-old[r['candidate_id']]['score']} for r in rank['ranked']]
            leader_changed={k for k,v in new_pos.items() if v==1}!={k for k,v in old_pos.items() if v==1}
            max_shift=max(abs(r['rank_change']) for r in rows)
            change={'previous_run_id':previous['id'],'rows':rows,'spearman':spearman(old_pos,new_pos),
                    'leader_changed':leader_changed,'max_rank_shift':max_shift,
                    'stable':not leader_changed and max_shift<=1}
    period_warnings=[]
    for cr in criteria:
        periods={values[x['id'],cr['code']]['period'].strip() for x in c}
        if len(periods)>1:
            period_warnings.append({'criterion':cr['code'],'distinct_periods':sorted(periods)})
    result={'weights':weights,'topsis':rank,'ahp_comparison':comparison,'sensitivity':sens,
            'leave_one_out':loo,'feasibility_flags':feasibility,'comparison_with_previous':change,
            'criteria_snapshot':criteria,'candidate_snapshot':c,
            'decision_matrix':{'candidates':ids,'criteria':[cr['code'] for cr in criteria],'values':matrix},
            'data_quality':{'period_warnings':period_warnings,'comparable_periods':not bool(period_warnings)},
            'type':'SIMULATION' if workspace_mode(db)=='synthetic' else 'FIELD_UNVALIDATED',
            'disclaimer':'Prioritas kajian lanjutan, bukan rekomendasi konstruksi',
            'methods':'Buckley fuzzy geometric mean / centroid / normalized vector TOPSIS'}
    hash_=dataset_fingerprint(db)
    cur=db.execute('INSERT INTO runs(created_at,mode,dataset_hash,result_json) VALUES(?,?,?,?) RETURNING id',(
      now(),workspace_mode(db),hash_,json.dumps(result,ensure_ascii=False)))
    audit(db,'ranking_computed',{'run_id':cur.fetchone()['id'],'mode':workspace_mode(db),'top':rank['ranked'][0]['candidate_id']})
    return payload(db)
