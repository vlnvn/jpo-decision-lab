from fastapi import APIRouter
from server.database import DB, audit, set_mode, workspace_mode
from server.schemas import ExpertRequest, JudgmentBatch, fail
from server.snapshot import payload, group_sizes_for
from server.fuzzy_ahp.weights import LEVELS, level_size
router = APIRouter()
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
