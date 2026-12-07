from fastapi import APIRouter
from server.database import DB, now, audit, workspace_mode
from server.schemas import ObservationInput, fail
from server.snapshot import payload
from server.routes.measurements import MEASUREMENT_UPSERT
router = APIRouter()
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
