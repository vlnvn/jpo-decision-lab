import csv, io, json, os
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from server.catalog import GROUPS, CRITERIA, REFERENCE_AREAS
from server.database import DB, all_rows, connect, now, audit, set_mode, workspace_mode, storage_mode
from server.map.geometry import geography
from server.simulation import INTEGER_CODES, demo_reset, reset_data
from server.schemas import (CandidateCreate, CandidateUpdate, CriteriaConfig, CSVImport, MeasurementUpdate,
    DemoRequest, ResetRequest, ExpertRequest, JudgmentBatch, ObservationInput, FEASIBILITY_RULES, fail, number)
from server.snapshot import payload, group_sizes_for, paper_catalog, dataset_fingerprint, ordered_experts
from server.fuzzy_ahp.weights import LEVELS, level_size, calculate_weights
from server.topsis.ranking import topsis
from server.topsis.robustness import sensitivity, leave_one_out, spearman
ROOT = Path(__file__).resolve().parents[1]
router = APIRouter()
@router.get('/api/health')
def health():
    storage=storage_mode()
    status={'service':'jpo-decision-lab','status':'ok','version':'2.0.0','storage':storage,'persistent':storage!='ephemeral'}
    try:
        with connect() as db:db.execute('SELECT 1').fetchone()
    except Exception:
        status['status']='database_unavailable'
        return JSONResponse(status_code=503,content=status)
    return status
@router.get('/api/geography/jatinangor')
def jatinangor_boundary():
    """Batas studi generalisasi, bukan batas hukum atau hasil survei."""
    feature_collection = geography()
    feature_collection["reference_areas"] = REFERENCE_AREAS
    return JSONResponse(feature_collection,headers={'Cache-Control':'no-store'})
@router.get('/api/workspace')
def workspace(db: DB):
    return payload(db)
@router.post('/api/workspace/demo')
def generate_demo(data:DemoRequest, db: DB):
    if os.environ.get('JPO_ENV','development')=='production':fail(403,'Skenario sintetis dinonaktifkan pada mode produksi')
    if not paper_catalog(db):fail(409,'Generator simulasi hanya mendukung katalog asli paper. Pulihkan katalog sebelum memulai simulasi; masukkan data sendiri untuk kriteria khusus.')
    demo_reset(db,data.seed)
    return payload(db)
@router.post('/api/workspace/clear')
def clear(data:ResetRequest, db: DB):
    reset_data(db)
    set_mode(db,'empty');audit(db,'workspace_cleared',{'origin':'user'})
    return payload(db)
@router.post('/api/candidates')
def create_candidate(data:CandidateCreate, db: DB):
    name=data.label.strip()
    if len(name)<3:fail(422,'Nama titik minimal 3 karakter')
    if workspace_mode(db)=='synthetic':fail(409,'Kosongkan skenario simulasi sebelum mengubah kandidat')
    if db.execute('SELECT 1 FROM candidates WHERE lower(label)=lower(?)',(name,)).fetchone():fail(409,'Nama kandidat sudah digunakan')
    if len(all_rows(db,'candidates'))>=100:fail(422,'Maksimal 100 alternatif dalam satu kajian')
    row=db.execute("SELECT value FROM settings WHERE key='candidate_sequence'").fetchone()
    n=int(row[0])+1
    cid=f'A{n}'
    db.execute("UPDATE settings SET value=? WHERE key='candidate_sequence'",(str(n),))
    db.execute('INSERT INTO candidates(id,label,updated_at) VALUES(?,?,?)',(cid,name,now()))
    audit(db,'candidate_added',{'id':cid,'label':name})
    return payload(db)
@router.delete('/api/candidates/{candidate_id}')
def remove_candidate(candidate_id:str, db: DB):
    if workspace_mode(db)=='synthetic':fail(409,'Kosongkan skenario simulasi sebelum mengubah kandidat')
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    if len(all_rows(db,'candidates'))<=2:fail(422,'TOPSIS memerlukan minimal dua kandidat')
    db.execute('DELETE FROM observations WHERE candidate_id=?',(candidate_id,))
    db.execute('DELETE FROM measurements WHERE candidate_id=?',(candidate_id,))
    db.execute('DELETE FROM candidates WHERE id=?',(candidate_id,))
    audit(db,'candidate_removed',{'id':candidate_id})
    return payload(db)
@router.put('/api/criteria')
def replace_criteria(data:CriteriaConfig, db: DB):
    rows=data.criteria
    if len({r.code for r in rows})!=len(rows):fail(422,'Kode kriteria harus unik')
    # Batas 1-9 subkriteria per kelompok sesuai cakupan tabel RI. Lima kelompok paper tetap dipertahankan.
    if any(not 1<=sum(r.group_index==i for r in rows)<=9 for i in range(len(GROUPS))):fail(422,'Setiap kelompok membutuhkan 1–9 subkriteria (batas tabel RI)')
    original={r[0]:r for r in CRITERIA}
    for r in rows:
        if r.code in original and tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition'))!=original[r.code]:
            fail(422,'Definisi kode asli paper tidak boleh diubah. Gunakan kode baru untuk indikator alternatif.')
    # Perbandingan pakar disimpan berdasarkan indeks posisi. Mengubah katalog saat ada judgment dapat menggeser arti pasangan.
    if workspace_mode(db)!='empty' or any(all_rows(db,t) for t in ('measurements','experts','judgments','observations','runs')):
        fail(409,'Ekspor dan kosongkan data penelitian terlebih dahulu sebelum mengubah struktur kriteria')
    db.execute('DELETE FROM criteria')
    for r in rows:
        db.execute('INSERT INTO criteria(code,group_index,label,direction,unit,definition) VALUES(?,?,?,?,?,?)',tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition')))
    audit(db,'criteria_configured',{'codes':[r.code for r in rows]})
    return payload(db)
@router.put('/api/candidates/{candidate_id}')
def update_candidate(candidate_id:str,data:CandidateUpdate, db: DB):
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    db.execute('UPDATE candidates SET label=?,latitude=?,longitude=?,coordinate_source=?,coordinate_verified=?,identity_verified=?,note=?,updated_at=? WHERE id=?',(
        data.label.strip(),data.latitude,data.longitude,(data.coordinate_source or '').strip() or None,int(data.coordinate_verified),int(data.identity_verified),data.note.strip(),now(),candidate_id))
    audit(db,'candidate_changed',{'id':candidate_id,'has_verified_coordinate':data.coordinate_verified})
    return payload(db)
# Validasi semantik Tabel II dipakai oleh input manual dan impor CSV. Kriteria kustom tidak mewarisi aturan kode asli.
def validate_measurement(data:MeasurementUpdate):
    val=number(data.value)
    if data.code in ('C4.2','C4.3') and (int(val)!=val or not 1<=val<=5):
        fail(422,'Kriteria ordinal harus bilangan bulat 1 sampai 5')
    if data.code in INTEGER_CODES - {'C4.2','C4.3'} and int(val)!=val:
        fail(422,'Kriteria hitungan harus bilangan bulat nonnegatif')
    if data.code=='C1.4' and val<1:
        fail(422,'Jumlah lajur minimal satu')
    if data.code=='C1.2' and val>250:
        fail(422,'Kecepatan melebihi batas wajar (250 km/jam); periksa satuannya')
    if len(data.source.strip())<4 or len(data.period.strip())<3:
        fail(422,'Sumber data (minimal 4 karakter) dan periode (minimal 3 karakter) wajib diisi')
    return val
# Cek lintas kolom setelah kedua nilai tersedia. Kesamaan teks periode diperlukan, tetapi bukan verifikasi waktu survei independen.
def pedestrian_pair_error(hourly,peak):
    if hourly is None or peak is None:return None
    if hourly['period'].strip()!=peak['period'].strip():
        return 'C2.1 dan C2.2 harus merujuk jendela satu jam yang sama'
    if not hourly['value']/4<=peak['value']<=hourly['value']:
        return 'C2.2 harus antara seperempat dan total C2.1 pada periode yang sama'
    return None
def pedestrian_pair(db,candidate_id,checked_only=True):
    rows=db.execute("SELECT * FROM measurements WHERE candidate_id=? AND code IN ('C2.1','C2.2')",(candidate_id,))
    values={r['code']:r for r in rows if not checked_only or r['checked']}
    return pedestrian_pair_error(values.get('C2.1'),values.get('C2.2'))
# Upsert satu sel kandidat/kriteria, dipakai input manual, CSV, dan observasi.
MEASUREMENT_UPSERT = 'INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id,code) DO UPDATE SET value=excluded.value,source=excluded.source,period=excluded.period,origin=excluded.origin,checked=excluded.checked,updated_at=excluded.updated_at'
def store_measurement(db,data):
    val=validate_measurement(data)
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    if not db.execute('SELECT 1 FROM criteria WHERE code=?',(data.code,)).fetchone():fail(404,'Kriteria tidak ditemukan')
    db.execute(MEASUREMENT_UPSERT,(
        data.candidate_id,data.code,val,data.source.strip(),data.period.strip(),'field',int(data.checked),now()))
@router.put('/api/measurements')
def update_measurement(data:MeasurementUpdate, db: DB):
    if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum mengisi data lapangan.')
    store_measurement(db,data)
    if data.code in ('C2.1','C2.2') and data.checked:
        error=pedestrian_pair(db,data.candidate_id)
        if error:fail(422,error+'; tinjau pasangan nilai atau tandai draft terlebih dahulu')
    set_mode(db,'field')
    audit(db,'measurement_changed',{'candidate':data.candidate_id,'criterion':data.code,'checked':data.checked})
    return payload(db)
@router.post('/api/import/measurements.csv')
def import_measurements(data:CSVImport, db: DB):
    required={'candidate_id','criterion_code','value','origin','checked','source','period'}
    if workspace_mode(db)=='synthetic':fail(409,'Kosongkan data sintetis sebelum impor data lapangan')
    reader=csv.DictReader(io.StringIO(data.csv_text.lstrip('\ufeff'),newline=''),strict=True)
    seen=set()
    try:
        if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not required.issubset(reader.fieldnames):
            fail(422,'Header CSV wajib: '+', '.join(sorted(required)))
        for index,row in enumerate(reader,2):
            if index>10001:fail(422,'Maksimal 10000 baris per impor')
            if None in row or any(row.get(k) is None for k in required):fail(422,f'Baris {index}: jumlah kolom tidak sesuai')
            key=(row['candidate_id'].strip(),row['criterion_code'].strip())
            if key in seen:fail(422,f'Baris {index}: pasangan kandidat/kriteria duplikat')
            seen.add(key)
            if row['origin']!='field' or row['checked'] not in ('0','1'):fail(422,f'Baris {index}: origin wajib field dan checked wajib 0 atau 1')
            try:
                # Impor tidak mempercayai flag review dari file: semua nilai masuk sebagai draft meskipun checked=1 di CSV.
                entry=MeasurementUpdate(candidate_id=key[0],code=key[1],value=float(row['value']),source=row['source'],period=row['period'],checked=False)
                detail=db.execute('SELECT unit,direction FROM criteria WHERE code=?',(key[1],)).fetchone()
                if detail is not None:
                    for metadata in ('unit','direction'):
                        if row.get(metadata) and row[metadata].strip()!=detail[metadata]:fail(422,f'{metadata} tidak sesuai katalog')
                store_measurement(db,entry)
            except (ValueError,HTTPException) as exc:
                fail(422,f'Baris {index}: {getattr(exc,"detail",str(exc))}')
    except csv.Error as exc:
        fail(422,f'CSV tidak valid: {exc}')
    if not seen:fail(422,'CSV tidak memuat pengukuran')
    for cid in {key[0] for key in seen}:
        if (cid,'C2.1') in seen and (cid,'C2.2') in seen:
            error=pedestrian_pair(db,cid,checked_only=False)
            if error:fail(422,f'{cid}: {error}')
    set_mode(db,'field')
    # Audit dan semua upsert baru commit jika seluruh file lolos; satu baris gagal membatalkan keseluruhan impor.
    audit(db,'measurements_imported',{'count':len(seen),'checked':False})
    return payload(db)
@router.post('/api/experts')
def add_expert(data:ExpertRequest, db: DB):
    if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum menambah penilai asli.')
    name=data.name.strip()
    if len(name)<3:fail(422,'Nama penilai minimal 3 karakter')
    if db.execute('SELECT 1 FROM experts WHERE lower(name)=lower(?)',(name,)).fetchone():fail(409,'Penilai dengan nama tersebut sudah ada')
    cur=db.execute('INSERT INTO experts(name,origin) VALUES(?,?) RETURNING id',(name,'field'))
    set_mode(db,'field');audit(db,'expert_added',{'id':cur.fetchone()['id']})
    return payload(db)
@router.delete('/api/experts/{expert_id}')
def remove_expert(expert_id:int, db: DB):
    if workspace_mode(db)=='synthetic':fail(409,'Panel simulasi hanya dapat dihapus dengan Kosongkan data')
    row=db.execute('SELECT name FROM experts WHERE id=?',(expert_id,)).fetchone()
    if row is None:fail(404,'Penilai tidak ditemukan')
    db.execute('DELETE FROM experts WHERE id=?',(expert_id,))  # FK ON DELETE CASCADE.
    audit(db,'expert_removed',{'id':expert_id,'name':row['name']})
    return payload(db)
@router.put('/api/judgments')
def update_judgments(data:JudgmentBatch, db: DB):
    if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif; penilaian simulasi tidak dapat diubah')
    if not db.execute('SELECT 1 FROM experts WHERE id=?',(data.expert_id,)).fetchone():fail(404,'Penilai tidak ditemukan')
    sizes = group_sizes_for(db)
    for x in data.pairs:
        if x.level not in LEVELS:fail(422,'Matriks perbandingan tidak dikenal')
        if not (0<=x.i<x.j<level_size(x.level,sizes)):fail(422,'Indeks pasangan di luar rentang')
    for x in data.pairs:
        if x.intensity is None:
            db.execute('DELETE FROM judgments WHERE expert_id=? AND level=? AND pair_i=? AND pair_j=?',(data.expert_id,x.level,x.i,x.j))
        else:
            db.execute('INSERT INTO judgments(expert_id,level,pair_i,pair_j,intensity) VALUES(?,?,?,?,?) ON CONFLICT(expert_id,level,pair_i,pair_j) DO UPDATE SET intensity=excluded.intensity',(
                data.expert_id,x.level,x.i,x.j,x.intensity))
    audit(db,'judgments_updated',{'expert_id':data.expert_id,'count':sum(x.intensity is not None for x in data.pairs),
                                      'cleared':sum(x.intensity is None for x in data.pairs)})
    return payload(db)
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
@router.post('/api/observations')
# Pencatatan agregat manual tidak langsung mengubah matriks keputusan. Tidak ada kamera atau pipeline CV yang berjalan di sini.
def observe(data:ObservationInput, db: DB):
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    mode=workspace_mode(db)
    if mode not in ('field','synthetic'):fail(409,'Isi data awal terlebih dahulu')
    if not db.execute('SELECT 1 FROM runs WHERE mode=? LIMIT 1',(mode,)).fetchone():
        fail(409,'Hitung peringkat awal (baseline) di Pemeringkatan sebelum mencatat observasi')
    cur=db.execute('INSERT INTO observations(candidate_id,pedestrians_hour,peak_15min,vehicles_hour,speed_kmh,calibrated,source,period,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id',(
        data.candidate_id,data.pedestrians_hour,data.peak_15min,data.vehicles_hour,data.speed_kmh,int(data.calibrated),data.source.strip(),data.period.strip(),'synthetic' if mode=='synthetic' else 'field',now()))
    audit(db,'observation_recorded',{'id':cur.fetchone()['id'],'origin':mode})
    return payload(db)
@router.post('/api/observations/{observation_id}/apply')
# Penerapan eksplisit memutakhirkan indikator terkait; hasil baseline menjadi stale sampai dihitung ulang oleh pengguna.
def apply_observation(observation_id:int, db: DB):
    obs=db.execute('SELECT * FROM observations WHERE id=?',(observation_id,)).fetchone()
    if obs is None:fail(404,'Observasi tidak ditemukan')
    if obs['applied']:fail(409,'Observasi ini sudah diterapkan')
    if obs['origin']!=('synthetic' if workspace_mode(db)=='synthetic' else 'field'):fail(409,'Observasi berasal dari workspace lain')
    if not obs['pedestrians_hour']/4<=obs['peak_15min']<=obs['pedestrians_hour']:fail(422,'Observasi lama tidak konsisten; catat ulang dengan jendela waktu yang sama')
    origin=obs['origin']
    updates=[('C1.3',obs['vehicles_hour']),('C2.1',obs['pedestrians_hour']),('C2.2',obs['peak_15min'])]
    # Kecepatan hanya digunakan bila nilai tersedia dan pengguna menyatakan instrumen terkalibrasi; aplikasi tidak menguji alat.
    if obs['calibrated'] and obs['speed_kmh'] is not None:updates.append(('C1.2',obs['speed_kmh']))
    updates=[(code,val) for code,val in updates if db.execute('SELECT 1 FROM criteria WHERE code=?',(code,)).fetchone()]
    if not updates:fail(409,'Tidak ada indikator observasi yang aktif dalam konfigurasi kriteria')
    for code,val in updates:
        db.execute(MEASUREMENT_UPSERT,(
           obs['candidate_id'],code,val,f"Observation #{observation_id}: {obs['source']}",obs['period'],origin,1,now()))
    db.execute('UPDATE observations SET applied=1 WHERE id=?',(observation_id,))
    audit(db,'observation_applied',{'id':observation_id,'codes':[x[0] for x in updates]})
    return payload(db)
def csv_measurements(rows, candidates, criteria):
    """CSV export of the current SQLite workspace, with each row's actual provenance."""
    names={c['id']:c['label'] for c in candidates}
    info={c['code']:c for c in criteria}
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\n')
    def safe_spreadsheet_text(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
    writer.writerow(['candidate_id','candidate_label','criterion_code','criterion_label',
                    'value','unit','direction','origin','checked','source','period'])
    for row in rows:
        detail=info[row['code']]
        writer.writerow([row['candidate_id'],safe_spreadsheet_text(names[row['candidate_id']]),row['code'],safe_spreadsheet_text(detail['label']),
                         row['value'],detail['unit'],detail['direction'],row['origin'],
                         int(row['checked']),safe_spreadsheet_text(row['source']),safe_spreadsheet_text(row['period'])])
    return out.getvalue()
@router.get('/api/export/measurements.csv')
def export_measurement_csv(db: DB):
    snapshot=payload(db,compact=True)
    content=csv_measurements(snapshot['measurements'],snapshot['candidates'],snapshot['criteria'])
    prefix='SIMULASI' if snapshot['mode']=='synthetic' else 'PENELITIAN'
    return Response(content=content,media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':f'attachment; filename="jpo_{prefix.lower()}_measurements.csv"',
        'Cache-Control':'no-store'})
@router.get('/api/export')
# JSON merupakan snapshot aplikasi (hasil terbaru dan audit terbatas), bukan backup database lengkap atau mekanisme restore.
def export(db: DB):
    data=payload(db);data['exported_at']=now()
    return JSONResponse(data,headers={'Content-Disposition':'attachment; filename="jpo-research-workspace.json"'})
@router.get('/')
def index():
    return FileResponse(ROOT/'web/index.html',headers={'Cache-Control':'no-store'})
