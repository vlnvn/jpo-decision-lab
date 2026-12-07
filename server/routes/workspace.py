import os
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from server.catalog import GROUPS, CRITERIA, REFERENCE_AREAS
from server.database import DB, all_rows, connect, now, audit, set_mode, workspace_mode, storage_mode
from server.map.geometry import geography
from server.simulation import demo_reset, reset_data
from server.schemas import CandidateCreate, CandidateUpdate, CriteriaConfig, DemoRequest, ResetRequest, fail
from server.snapshot import payload, paper_catalog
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
