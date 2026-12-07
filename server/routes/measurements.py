import csv, io
from fastapi import APIRouter, HTTPException
from server.database import DB, now, audit, set_mode, workspace_mode
from server.simulation import INTEGER_CODES
from server.schemas import CSVImport, MeasurementUpdate, fail, number
from server.snapshot import payload
router = APIRouter()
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
