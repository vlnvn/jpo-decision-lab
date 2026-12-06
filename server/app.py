"""HTTP interface of the JPO research workbench. Local single-workspace prototype."""
from __future__ import annotations
import hashlib
import csv
import io
import json
import math
import os
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI,HTTPException,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse,JSONResponse,Response
from pydantic import BaseModel,Field,field_validator,model_validator
from fastapi.staticfiles import StaticFiles
from . import database as dbs
from .catalog import GROUPS,REFERENCES,PAPER_TITLE,CRITERIA,REFERENCE_AREAS
from .demo import demo_reset,ASSUMPTIONS
from .geography import covers as district_covers
from .mcdm import (calculate_weights,topsis,sensitivity,leave_one_out,spearman,level_status,
                   ModelError,LEVELS,LEVEL_NAMES,level_size)

ROOT=Path(__file__).resolve().parents[1]
# Lifespan memastikan skema dan katalog tersedia sebelum FastAPI menerima request; initialize aman dipanggil ulang.
@asynccontextmanager
async def lifespan(_app:FastAPI):
    dbs.initialize()
    yield

app=FastAPI(title='JPO Decision Lab',version='2.0.0',docs_url='/api/docs',openapi_url='/api/openapi.json',lifespan=lifespan)
STATIC=ROOT/'web'

FIELD_LABELS={'value':'Nilai','source':'Sumber data','period':'Periode','label':'Nama titik','name':'Nama penilai',
    'seed':'Seed','pedestrians_hour':'Penyeberang/jam','peak_15min':'Puncak/15 menit','vehicles_hour':'Kendaraan/jam',
    'speed_kmh':'Kecepatan','latitude':'Lintang','longitude':'Bujur','coordinate_source':'Sumber koordinat',
    'note':'Catatan','intensity':'Intensitas','candidate_id':'Kandidat','code':'Kode kriteria','confirm':'Konfirmasi'}

# Pemetaan error Pydantic ke pesan UI; kode HTTP 422 tetap dipertahankan agar client dapat membedakan input tidak valid.
def _validation_text(err):
    loc=[str(x) for x in err.get('loc',()) if x not in ('body',) and not isinstance(x,int)]
    field=FIELD_LABELS.get(loc[-1],loc[-1]) if loc else None
    kind=err.get('type','');ctx=err.get('ctx') or {}
    if kind=='value_error':text=str(ctx.get('error') or err.get('msg','')).removeprefix('Value error, ')
    elif kind=='greater_than_equal':text=f"minimal {ctx.get('ge')}"
    elif kind=='less_than_equal':text=f"maksimal {ctx.get('le')}"
    elif kind=='string_too_short':text=f"minimal {ctx.get('min_length')} karakter"
    elif kind=='string_too_long':text=f"maksimal {ctx.get('max_length')} karakter"
    elif kind=='missing':text='wajib diisi'
    elif kind in ('float_parsing','int_parsing','float_type','int_type','int_from_float'):text='harus berupa angka yang valid'
    elif kind=='literal_error':text='konfirmasi tidak sesuai'
    else:text=err.get('msg','tidak valid')
    return f'{field}: {text}' if field else text

@app.exception_handler(RequestValidationError)
async def validation_handler(_request:Request,exc:RequestValidationError):
    """Readable Indonesian message instead of raw Pydantic error lists."""
    return JSONResponse(status_code=422,content={'detail':'; '.join(dict.fromkeys(_validation_text(e) for e in exc.errors()))})

def fail(code,message):raise HTTPException(status_code=code,detail=message)

# Nilai non-finite tidak boleh masuk perhitungan atau serialisasi JSON. Validasi domain spesifik dilakukan terpisah.
def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):fail(422,'Nilai harus berupa angka yang valid')
    return float(v)

# Non-compensatory screening (paper IV.D): flag, never exclude, candidates whose
# basic feasibility indicators suggest a JPO may not fit. Thresholds are
# implementation defaults documented in docs/METHOD.md and must be approved by experts.
FEASIBILITY_RULES=[
    ('C4.1',lambda v:v<=0,'Tidak ada ruang/lahan efektif untuk struktur JPO (C4.1 = 0 m²)'),
    ('C4.2',lambda v:v>=5,'Hambatan fisik/geometrik pada skor maksimum (C4.2 = 5)'),
]

class CandidateUpdate(BaseModel):
    label:str=Field(min_length=3,max_length=110)
    latitude:float|None=None
    longitude:float|None=None
    coordinate_source:str|None=Field(default=None,max_length=500)
    identity_verified:bool=False
    coordinate_verified:bool=False
    note:str=Field(default='',max_length=700)
    @model_validator(mode='after')
    # Identitas kandidat dan verifikasi titik adalah dua status berbeda. Koordinat draft boleh disimpan tanpa dianggap terverifikasi.
    def validate_map(self):
        if (self.latitude is None)!=(self.longitude is None):raise ValueError('Lintang dan bujur harus diisi bersamaan')
        if self.latitude is not None and not (-90<=self.latitude<=90 and -180<=self.longitude<=180):raise ValueError('Koordinat di luar rentang')
        if self.coordinate_verified and (self.latitude is None or not (self.coordinate_source or '').strip()):raise ValueError('Verifikasi koordinat memerlukan lintang, bujur, dan sumber koordinat')
        if self.coordinate_verified and not district_covers(self.latitude,self.longitude):raise ValueError('Titik terverifikasi harus berada di dalam batas visual Jatinangor')
        if not self.label.strip() or len(self.label.strip())<3:raise ValueError('Nama titik minimal 3 karakter')
        return self

class CandidateCreate(BaseModel):
    label:str=Field(min_length=3,max_length=110)

# Kode mengikat subkriteria pada salah satu dari lima kelompok paper; definisi, satuan dan arah disimpan bersama.
class CriterionDefinition(BaseModel):
    code:str=Field(pattern=r'^C[1-5]\.[1-9][0-9]?$')
    group_index:int=Field(ge=0,le=4)
    label:str=Field(min_length=3,max_length=160)
    direction:Literal['Benefit','Cost']
    unit:str=Field(min_length=1,max_length=60)
    definition:str=Field(min_length=8,max_length=1000)
    @model_validator(mode='after')
    def validate_definition(self):
        if int(self.code[1])-1!=self.group_index:raise ValueError('Kode harus sesuai kelompok kriteria')
        for name,minimum in [('label',3),('unit',1),('definition',8)]:
            value=getattr(self,name).strip()
            if len(value)<minimum:raise ValueError(f'{name} belum lengkap')
            setattr(self,name,value)
        return self

# Konfirmasi literal mencegah pergantian katalog tidak sengaja; bukan autentikasi atau otorisasi.
class CriteriaConfig(BaseModel):
    criteria:list[CriterionDefinition]=Field(min_length=5,max_length=45)
    confirm:Literal['REPLACE_CRITERIA']

class CSVImport(BaseModel):
    csv_text:str=Field(min_length=1,max_length=2_000_000)
    confirm:Literal['IMPORT_FIELD_MEASUREMENTS']

# Satu pengukuran per pasangan kandidat/kriteria. checked adalah pernyataan review pengguna, bukan bukti pengukuran benar.
class MeasurementUpdate(BaseModel):
    candidate_id:str
    code:str
    value:float=Field(ge=0)
    source:str=Field(min_length=4,max_length=1000)
    period:str=Field(min_length=3,max_length=200)
    checked:bool=False

class DemoRequest(BaseModel):
    seed:int=Field(ge=1,le=999999)
    confirm:Literal['REPLACE_WORKSPACE_WITH_SYNTHETIC']

class ExpertRequest(BaseModel):
    name:str=Field(min_length=3,max_length=90)

class PairInput(BaseModel):
    level:str
    i:int=Field(ge=0)
    j:int=Field(ge=1)
    intensity:int|None  # None clears a previously saved comparison
    @field_validator('intensity')
    @classmethod
    def valid_intensity(cls,v):
        if v is not None and (v==0 or abs(v)>9):raise ValueError('Intensitas harus ±1 sampai ±9')
        return v

class JudgmentBatch(BaseModel):
    expert_id:int
    pairs:list[PairInput]=Field(max_length=200)

class ObservationInput(BaseModel):
    candidate_id:str
    pedestrians_hour:float=Field(ge=0,le=1e8)
    peak_15min:float=Field(ge=0,le=1e8)
    vehicles_hour:float=Field(ge=0,le=1e8)
    speed_kmh:float|None=Field(default=None,ge=0,le=250)
    calibrated:bool=False
    source:str=Field(min_length=4,max_length=1000)
    period:str=Field(min_length=3,max_length=200)
    @model_validator(mode='after')
    def valid_period(self):
        for field in ('pedestrians_hour','peak_15min','vehicles_hour'):
            if getattr(self,field)!=int(getattr(self,field)):raise ValueError(f'{FIELD_LABELS[field]} harus bilangan bulat')
        # Puncak adalah maksimum empat interval 15 menit dalam satu jam yang sama: ceil(total/4) <= puncak <= total.
        if self.peak_15min>self.pedestrians_hour:raise ValueError('Puncak 15 menit tidak boleh melebihi total penyeberang per jam')
        if self.peak_15min*4<self.pedestrians_hour:raise ValueError('Puncak 15 menit minimal seperempat total penyeberang per jam (jendela yang sama)')
        if self.calibrated and self.speed_kmh is None:raise ValueError('Tanda kalibrasi memerlukan nilai kecepatan')
        if not self.source.strip() or not self.period.strip():raise ValueError('Sumber dan periode pengamatan wajib diisi')
        return self

class ResetRequest(BaseModel):
    confirm:Literal['CLEAR_ALL_RESEARCH_DATA']

def all_rows(db,table,order='rowid'):
    return [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY {order}')]

# Ukuran hierarki diambil dari katalog aktif, bukan jumlah subkriteria bawaan paper.
def group_sizes_for(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [sum(r['group_index']==i for r in rows) for i in range(len(GROUPS))]

# Generator hanya mengenal definisi dan distribusi asumsi asli; katalog kustom harus memakai input pengguna.
def paper_catalog(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [tuple(r[k] for k in ('code','group_index','label','direction','unit','definition')) for r in rows]==CRITERIA

# SHA-256 atas input terurut menandai hasil lama sebagai stale setelah perubahan. Ini bukan tanda tangan atau audit anti-tamper.
def dataset_fingerprint(db):
    snapshot={table:all_rows(db,table,order) for table,order in [
      ('candidates','id'),('criteria','group_index,code'),('measurements','candidate_id,code'),('experts','id'),('judgments','expert_id,level,pair_i,pair_j')]}
    # Timestamp not part of the hash: identical observations should not change a run.
    for c in snapshot['candidates']:c.pop('updated_at',None)
    for c in snapshot['measurements']:c.pop('updated_at',None)
    return hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

# Snapshot workspace merupakan sumber data UI. Perhitungan status kesiapan berasal dari record aktif, bukan angka hardcoded.
def payload(db,compact=False):
    candidates=all_rows(db,'candidates','id')
    criteria=all_rows(db,'criteria','group_index,code')
    measures=all_rows(db,'measurements','candidate_id,code')
    judgments=all_rows(db,'judgments','expert_id,level,pair_i,pair_j')
    experts=all_rows(db,'experts','id')
    observations=all_rows(db,'observations','id DESC')
    rows=db.execute('SELECT id,created_at,mode,dataset_hash,result_json FROM runs ORDER BY id DESC LIMIT 10').fetchall()
    fingerprint=dataset_fingerprint(db)
    runs=[{'id':r['id'],'created_at':r['created_at'],'mode':r['mode'],'dataset_hash':r['dataset_hash'], 'stale':r['dataset_hash']!=fingerprint,'result':json.loads(r['result_json'])} for r in rows]
    # Draft tidak ikut matriks keputusan. Nilai nol yang sudah diperiksa tetap dihitung sebagai data tersedia.
    complete={(r['candidate_id'],r['code']) for r in measures if r['checked']}
    mode=dbs.mode(db)
    judgment_status=[]
    sizes=group_sizes_for(db)
    for e in ordered_experts(db):
        levels=[level_status(e['judgments'][lev],lev,sizes) for lev in LEVELS]
        judgment_status.append({'expert_id':e['id'],'levels':levels,
            'complete':all(s['complete'] for s in levels),'consistent':all(s['consistent'] for s in levels)})
    # Jumlah sel yang wajib tersedia = jumlah alternatif x jumlah subkriteria. Status baseline tidak otomatis berarti hasilnya mutakhir.
    readiness={'measured':len(complete),'expected':len(candidates)*len(criteria), 'complete':len(complete)==len(candidates)*len(criteria), 'experts':len(experts), 'mode':mode,'coordinates_verified':sum(c['coordinate_verified'] for c in candidates),'identities_verified':sum(c['identity_verified'] for c in candidates),
               'identities_required':mode=='field','judgments_complete':bool(judgment_status) and all(s['complete'] and s['consistent'] for s in judgment_status),
               'has_baseline':bool(rows)}
    result={'paper':PAPER_TITLE,'storage':dbs.storage_mode(),'mode':mode,'candidates':candidates,'criteria':criteria,'paper_criteria':[dict(zip(('code','group_index','label','direction','unit','definition'),row)) for row in CRITERIA],'groups':GROUPS,'measurements':measures,'experts':experts,'judgments':judgments,'judgment_status':judgment_status,'observations':observations,'runs':runs,'readiness':readiness,'references':REFERENCES,'assumptions':ASSUMPTIONS,'dataset_hash':fingerprint,'app_version':'2.0.0'}
    if not compact:result['audit']=all_rows(db,'audit','id DESC')[:60]
    return result

@app.get('/api/health')
def health():
    # Health check menguji koneksi database, bukan sekadar proses HTTP; mode ephemeral tetap dapat sehat tanpa persisten.
    storage=dbs.storage_mode()
    status={'service':'jpo-decision-lab','status':'ok','version':'2.0.0','storage':storage,'persistent':storage!='ephemeral'}
    try:
        with dbs.connect() as db:db.execute('SELECT 1').fetchone()
    except Exception:
        status['status']='database_unavailable'
        return JSONResponse(status_code=503,content=status)
    return status

@app.get('/api/geography/jatinangor')
def jatinangor_boundary():
    """A *generalized* research map outline, not a legal cadastral boundary.

    This file is a versioned reference layer; candidate measurements,
    coordinates and expert judgments still come from the database.
    """
    source = STATIC / 'data' / 'jatinangor.geojson'
    feature_collection = json.loads(source.read_text(encoding='utf-8'))
    feature_collection["reference_areas"] = REFERENCE_AREAS
    return JSONResponse(feature_collection,headers={'Cache-Control':'no-store'})

@app.get('/api/workspace')
def workspace():
    with dbs.connect() as db:return payload(db)

@app.post('/api/workspace/demo')
# Demo bersifat destruktif terhadap data penelitian saat ini; seluruh penggantian dilakukan dalam satu transaksi.
def generate_demo(data:DemoRequest):
    if os.environ.get('JPO_ENV','development')=='production':fail(403,'Skenario sintetis dinonaktifkan pada mode produksi')
    with dbs.connect() as db:
        if not paper_catalog(db):fail(409,'Generator simulasi hanya mendukung katalog asli paper. Pulihkan katalog sebelum memulai simulasi; masukkan data sendiri untuk kriteria khusus.')
        demo_reset(db,data.seed)
        return payload(db)

@app.post('/api/workspace/clear')
# Reset menghapus data penelitian dan hasil, tetapi mempertahankan konfigurasi kandidat/kriteria dan riwayat audit.
def clear(data:ResetRequest):
    with dbs.connect() as db:
        for table in ('observations','runs','judgments','experts','measurements'):
            db.execute(f'DELETE FROM {table}')
        db.execute("UPDATE candidates SET latitude=NULL,longitude=NULL,coordinate_source=NULL,coordinate_verified=0,identity_verified=0,note='',updated_at=?",(dbs.now(),))
        dbs.set_mode(db,'empty');dbs.audit(db,'workspace_cleared',{'origin':'user'})
        return payload(db)

@app.post('/api/candidates')
def create_candidate(data:CandidateCreate):
    name=data.label.strip()
    if len(name)<3:fail(422,'Nama titik minimal 3 karakter')
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Kosongkan skenario simulasi sebelum mengubah kandidat')
        if db.execute('SELECT 1 FROM candidates WHERE lower(label)=lower(?)',(name,)).fetchone():fail(409,'Nama kandidat sudah digunakan')
        if len(all_rows(db,'candidates'))>=100:fail(422,'Maksimal 100 alternatif dalam satu kajian')
        # ID kandidat monotonik agar ID yang telah dihapus tidak dipakai ulang dan mengacaukan referensi hasil historis.
        row=db.execute("SELECT value FROM settings WHERE key='candidate_sequence'").fetchone()
        n=int(row[0])+1
        cid=f'A{n}'
        db.execute("UPDATE settings SET value=? WHERE key='candidate_sequence'",(str(n),))
        db.execute('INSERT INTO candidates(id,label,updated_at) VALUES(?,?,?)',(cid,name,dbs.now()))
        dbs.audit(db,'candidate_added',{'id':cid,'label':name})
        return payload(db)

@app.delete('/api/candidates/{candidate_id}')
def remove_candidate(candidate_id:str):
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Kosongkan skenario simulasi sebelum mengubah kandidat')
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        if len(all_rows(db,'candidates'))<=2:fail(422,'TOPSIS memerlukan minimal dua kandidat')
        # Hapus data dependen sebelum kandidat untuk memenuhi foreign key; snapshot ranking lama tetap tersimpan.
        db.execute('DELETE FROM observations WHERE candidate_id=?',(candidate_id,))
        db.execute('DELETE FROM measurements WHERE candidate_id=?',(candidate_id,))
        db.execute('DELETE FROM candidates WHERE id=?',(candidate_id,))
        dbs.audit(db,'candidate_removed',{'id':candidate_id})
        return payload(db)

@app.put('/api/criteria')
def replace_criteria(data:CriteriaConfig):
    rows=data.criteria
    if len({r.code for r in rows})!=len(rows):fail(422,'Kode kriteria harus unik')
    # Batas 1-9 subkriteria per kelompok sesuai cakupan tabel RI. Lima kelompok paper tetap dipertahankan.
    if any(not 1<=sum(r.group_index==i for r in rows)<=9 for i in range(len(GROUPS))):fail(422,'Setiap kelompok membutuhkan 1–9 subkriteria (batas tabel RI)')
    # Kode bawaan tidak boleh dipakai ulang untuk definisi lain karena validator dan observasi mengenali semantik kode tersebut.
    original={r[0]:r for r in CRITERIA}
    for r in rows:
        if r.code in original and tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition'))!=original[r.code]:
            fail(422,'Definisi kode asli paper tidak boleh diubah. Gunakan kode baru untuk indikator alternatif.')
    with dbs.connect() as db:
        # Perbandingan pakar disimpan berdasarkan indeks posisi. Mengubah katalog saat ada judgment dapat menggeser arti pasangan.
        if dbs.mode(db)!='empty' or any(all_rows(db,t) for t in ('measurements','experts','judgments','observations','runs')):
            fail(409,'Ekspor dan kosongkan data penelitian terlebih dahulu sebelum mengubah struktur kriteria')
        db.execute('DELETE FROM criteria')
        for r in rows:
            db.execute('INSERT INTO criteria(code,group_index,label,direction,unit,definition) VALUES(?,?,?,?,?,?)',tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition')))
        dbs.audit(db,'criteria_configured',{'codes':[r.code for r in rows]})
        return payload(db)

@app.put('/api/candidates/{candidate_id}')
def update_candidate(candidate_id:str,data:CandidateUpdate):
    with dbs.connect() as db:
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        db.execute('UPDATE candidates SET label=?,latitude=?,longitude=?,coordinate_source=?,coordinate_verified=?,identity_verified=?,note=?,updated_at=? WHERE id=?',(
            data.label.strip(),data.latitude,data.longitude,(data.coordinate_source or '').strip() or None,int(data.coordinate_verified),int(data.identity_verified),data.note.strip(),dbs.now(),candidate_id))
        dbs.audit(db,'candidate_changed',{'id':candidate_id,'has_verified_coordinate':data.coordinate_verified})
        return payload(db)

# Validasi semantik Tabel II dipakai oleh input manual dan impor CSV. Kriteria kustom tidak mewarisi aturan kode asli.
def validate_measurement(data:MeasurementUpdate):
    val=number(data.value)
    if data.code in ('C4.2','C4.3') and (int(val)!=val or not 1<=val<=5):
        fail(422,'Kriteria ordinal harus bilangan bulat 1 sampai 5')
    if data.code in ('C1.1','C1.3','C1.4','C2.1','C2.2') and int(val)!=val:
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

# Upsert pada primary key komposit membuat pengeditan memperbarui satu sel, bukan membuat duplikat.
def store_measurement(db,data):
    val=validate_measurement(data)
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    if not db.execute('SELECT 1 FROM criteria WHERE code=?',(data.code,)).fetchone():fail(404,'Kriteria tidak ditemukan')
    db.execute('INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id,code) DO UPDATE SET value=excluded.value,source=excluded.source,period=excluded.period,origin=excluded.origin,checked=excluded.checked,updated_at=excluded.updated_at',(
        data.candidate_id,data.code,val,data.source.strip(),data.period.strip(),'field',int(data.checked),dbs.now()))

@app.put('/api/measurements')
def update_measurement(data:MeasurementUpdate):
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum mengisi data lapangan.')
        store_measurement(db,data)
        # Cek setelah upsert dalam transaksi yang sama; HTTPException menyebabkan rollback bila pasangan tidak konsisten.
        if data.code in ('C2.1','C2.2') and data.checked:
            error=pedestrian_pair(db,data.candidate_id)
            if error:fail(422,error+'; tinjau pasangan nilai atau tandai draft terlebih dahulu')
        dbs.set_mode(db,'field')
        dbs.audit(db,'measurement_changed',{'candidate':data.candidate_id,'criterion':data.code,'checked':data.checked})
        return payload(db)

@app.post('/api/import/measurements.csv')
def import_measurements(data:CSVImport):
    # Kontrak CSV menerima kolom tambahan, tetapi provenance dan kunci sel wajib ada; ukuran dan baris dibatasi.
    required={'candidate_id','criterion_code','value','origin','checked','source','period'}
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Kosongkan data sintetis sebelum impor data lapangan')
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
        # Validasi pasangan lengkap setelah semua baris ditulis supaya urutan baris CSV tidak memengaruhi hasil validasi.
        for cid in {key[0] for key in seen}:
            if (cid,'C2.1') in seen and (cid,'C2.2') in seen:
                error=pedestrian_pair(db,cid,checked_only=False)
                if error:fail(422,f'{cid}: {error}')
        dbs.set_mode(db,'field')
        # Audit dan semua upsert baru commit jika seluruh file lolos; satu baris gagal membatalkan keseluruhan impor.
        dbs.audit(db,'measurements_imported',{'count':len(seen),'checked':False})
        return payload(db)

@app.post('/api/experts')
def add_expert(data:ExpertRequest):
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum menambah penilai asli.')
        name=data.name.strip()
        if len(name)<3:fail(422,'Nama penilai minimal 3 karakter')
        if db.execute('SELECT 1 FROM experts WHERE lower(name)=lower(?)',(name,)).fetchone():fail(409,'Penilai dengan nama tersebut sudah ada')
        cur=db.execute('INSERT INTO experts(name,origin) VALUES(?,?)',(name,'field'))
        dbs.set_mode(db,'field');dbs.audit(db,'expert_added',{'id':cur.lastrowid})
        return payload(db)

@app.delete('/api/experts/{expert_id}')
def remove_expert(expert_id:int):
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Panel simulasi hanya dapat dihapus dengan Kosongkan data')
        row=db.execute('SELECT name FROM experts WHERE id=?',(expert_id,)).fetchone()
        if row is None:fail(404,'Penilai tidak ditemukan')
        db.execute('DELETE FROM judgments WHERE expert_id=?',(expert_id,))
        db.execute('DELETE FROM experts WHERE id=?',(expert_id,))
        dbs.audit(db,'expert_removed',{'id':expert_id,'name':row['name']})
        return payload(db)

@app.put('/api/judgments')
def update_judgments(data:JudgmentBatch):
    with dbs.connect() as db:
        if dbs.mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif; penilaian simulasi tidak dapat diubah')
        if not db.execute('SELECT 1 FROM experts WHERE id=?',(data.expert_id,)).fetchone():fail(404,'Penilai tidak ditemukan')
        # Validasi seluruh batch sebelum penulisan. Hanya pasangan i<j yang sah karena matriks resiprokal dibentuk oleh engine.
        for x in data.pairs:
            if x.level not in LEVELS:fail(422,'Matriks perbandingan tidak dikenal')
            if not (0<=x.i<x.j<level_size(x.level,group_sizes_for(db))):fail(422,'Indeks pasangan di luar rentang')
        for x in data.pairs:
            if x.intensity is None:
                db.execute('DELETE FROM judgments WHERE expert_id=? AND level=? AND pair_i=? AND pair_j=?',(data.expert_id,x.level,x.i,x.j))
            else:
                db.execute('INSERT INTO judgments(expert_id,level,pair_i,pair_j,intensity) VALUES(?,?,?,?,?) ON CONFLICT(expert_id,level,pair_i,pair_j) DO UPDATE SET intensity=excluded.intensity',(
                    data.expert_id,x.level,x.i,x.j,x.intensity))
        dbs.audit(db,'judgments_updated',{'expert_id':data.expert_id,'count':sum(x.intensity is not None for x in data.pairs),
                                          'cleared':sum(x.intensity is None for x in data.pairs)})
        return payload(db)

# Bentuk judgment dari tabel relasional menjadi mapping per pakar, level, dan pasangan (i,j) yang dipakai mcdm.py.
def ordered_experts(db):
    ex=all_rows(db,'experts','id');rows=all_rows(db,'judgments','expert_id,level,pair_i,pair_j')
    for e in ex:
        e['judgments']={lev:{} for lev in LEVELS}
        for r in rows:
            if r['expert_id']==e['id']:
                e['judgments'][r['level']][(r['pair_i'],r['pair_j'])]=r['intensity']
    return ex

@app.post('/api/rankings')
# Orkestrator ranking: validasi input -> Fuzzy AHP dan CR -> TOPSIS -> robustness -> simpan snapshot dan audit atomik.
def compute_rankings():
    with dbs.connect() as db:
        c=all_rows(db,'candidates','id');criteria=all_rows(db,'criteria','group_index,code')
        measurements=all_rows(db,'measurements','candidate_id,code')
        # Gunakan sel yang sudah ditinjau saja; matriks harus lengkap, tanpa imputasi nilai yang hilang.
        values={(r['candidate_id'],r['code']):r for r in measurements if r['checked']}
        if dbs.mode(db) not in ('synthetic','field'):fail(422,'Belum ada data. Mulai simulasi atau isi data penelitian terlebih dahulu.')
        missing=[f"{x['id']}/{cr['code']}" for x in c for cr in criteria if (x['id'],cr['code']) not in values]
        if missing:
            more=f' dan {len(missing)-8} lainnya' if len(missing)>8 else ''
            fail(422,f"Data belum lengkap: {len(missing)} dari {len(c)*len(criteria)} nilai belum diisi atau belum ditandai diperiksa ({', '.join(missing[:8])}{more}).")
        # Konfirmasi definisi kandidat diwajibkan pada data lapangan; koordinat bukan input numerik langsung TOPSIS.
        if dbs.mode(db)=='field':
            pending=[x['id'] for x in c if not x['identity_verified']]
            if pending:fail(422,f"Konfirmasi identitas kandidat {', '.join(pending)} terlebih dahulu (Ikhtisar lokasi → ✎ → Nama dan definisi titik sudah dikonfirmasi tim).")
        # Validasi ulang invariant sebelum ranking untuk mendeteksi data lama yang mendahului pemeriksaan lintas kolom.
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
            # AHP konvensional menjadi pembanding metode, bukan pengukuran akurasi terhadap ground truth.
            comparison=topsis(matrix,weights['crisp_weights'],directions)
            sens=sensitivity(matrix,weights['weights'],directions,group_sizes=group_sizes_for(db))
            loo=leave_one_out(matrix,weights['weights'],directions)
        except (ValueError,OverflowError,ZeroDivisionError) as exc:fail(422,str(exc))
        # Engine memakai indeks numerik; API mengembalikan ID kandidat stabil agar frontend tidak bergantung urutan tampilan.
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
        # Validation step (paper IV.E): compare with the previous ranking of the same workspace.
        previous=db.execute('SELECT id,result_json FROM runs WHERE mode=? ORDER BY id DESC LIMIT 1',(dbs.mode(db),)).fetchone()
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
                # Stabil relatif adalah aturan implementasi (pemimpin sama, pergeseran maksimum satu), bukan bukti ketepatan empiris.
                max_shift=max(abs(r['rank_change']) for r in rows)
                change={'previous_run_id':previous['id'],'rows':rows,'spearman':spearman(old_pos,new_pos),
                        'leader_changed':leader_changed,'max_rank_shift':max_shift,
                        'stable':not leader_changed and max_shift<=1}
        # Observation periods across alternatives must be examined, particularly
        # after asynchronous IoT updates. The research protocol requires
        # matched sampling windows before an engineering interpretation.
        # Perbedaan periode antaralternatif dicatat sebagai peringatan komparabilitas; string yang sama bukan bukti jadwal identik.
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
                'type':'SIMULATION' if dbs.mode(db)=='synthetic' else 'FIELD_UNVALIDATED',
                'disclaimer':'Prioritas kajian lanjutan, bukan rekomendasi konstruksi',
                'methods':'Buckley fuzzy geometric mean / centroid / normalized vector TOPSIS'}
        # Snapshot menyimpan matriks, bobot, hasil diagnostik, definisi dan hash input dalam transaksi yang sama.
        hash_=dataset_fingerprint(db)
        cur=db.execute('INSERT INTO runs(created_at,mode,dataset_hash,result_json) VALUES(?,?,?,?)',(
          dbs.now(),dbs.mode(db),hash_,json.dumps(result,ensure_ascii=False)))
        dbs.audit(db,'ranking_computed',{'run_id':cur.lastrowid,'mode':dbs.mode(db),'top':rank['ranked'][0]['candidate_id']})
        return payload(db)

@app.post('/api/observations')
# Pencatatan agregat manual tidak langsung mengubah matriks keputusan. Tidak ada kamera atau pipeline CV yang berjalan di sini.
def observe(data:ObservationInput):
    with dbs.connect() as db:
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        mode=dbs.mode(db)
        if mode not in ('field','synthetic'):fail(409,'Isi data awal terlebih dahulu')
        # A baseline ranking of this workspace must exist (paper IV.E: IoT validates an
        # existing ranking). Several observations may be recorded before re-ranking.
        if not db.execute('SELECT 1 FROM runs WHERE mode=? LIMIT 1',(mode,)).fetchone():
            fail(409,'Hitung peringkat awal (baseline) di Pemeringkatan sebelum mencatat observasi')
        cur=db.execute('INSERT INTO observations(candidate_id,pedestrians_hour,peak_15min,vehicles_hour,speed_kmh,calibrated,source,period,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(
            data.candidate_id,data.pedestrians_hour,data.peak_15min,data.vehicles_hour,data.speed_kmh,int(data.calibrated),data.source.strip(),data.period.strip(),'synthetic' if mode=='synthetic' else 'field',dbs.now()))
        dbs.audit(db,'observation_recorded',{'id':cur.lastrowid,'origin':mode})
        return payload(db)

@app.post('/api/observations/{observation_id}/apply')
# Penerapan eksplisit memutakhirkan indikator terkait; hasil baseline menjadi stale sampai dihitung ulang oleh pengguna.
def apply_observation(observation_id:int):
    with dbs.connect() as db:
        obs=db.execute('SELECT * FROM observations WHERE id=?',(observation_id,)).fetchone()
        if obs is None:fail(404,'Observasi tidak ditemukan')
        # Tolak penerapan berulang agar satu observasi tidak diterapkan dua kali. Pemeriksaan dan update berada dalam satu transaksi.
        if obs['applied']:fail(409,'Observasi ini sudah diterapkan')
        if obs['origin']!=('synthetic' if dbs.mode(db)=='synthetic' else 'field'):fail(409,'Observasi berasal dari workspace lain')
        if not obs['pedestrians_hour']/4<=obs['peak_15min']<=obs['pedestrians_hour']:fail(422,'Observasi lama tidak konsisten; catat ulang dengan jendela waktu yang sama')
        origin=obs['origin']
        updates=[('C1.3',obs['vehicles_hour']),('C2.1',obs['pedestrians_hour']),('C2.2',obs['peak_15min'])]
        # Kecepatan hanya digunakan bila nilai tersedia dan pengguna menyatakan instrumen terkalibrasi; aplikasi tidak menguji alat.
        if obs['calibrated'] and obs['speed_kmh'] is not None:updates.append(('C1.2',obs['speed_kmh']))
        # Katalog dapat dikustomisasi; jangan menulis indikator observasi yang tidak aktif.
        updates=[(code,val) for code,val in updates if db.execute('SELECT 1 FROM criteria WHERE code=?',(code,)).fetchone()]
        if not updates:fail(409,'Tidak ada indikator observasi yang aktif dalam konfigurasi kriteria')
        for code,val in updates:
            db.execute('INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id,code) DO UPDATE SET value=excluded.value,source=excluded.source,period=excluded.period,origin=excluded.origin,checked=excluded.checked,updated_at=excluded.updated_at',(
               obs['candidate_id'],code,val,f"Observation #{observation_id}: {obs['source']}",obs['period'],origin,1,dbs.now()))
        db.execute('UPDATE observations SET applied=1 WHERE id=?',(observation_id,))
        dbs.audit(db,'observation_applied',{'id':observation_id,'codes':[x[0] for x in updates]})
        return payload(db)

def csv_measurements(rows, candidates, criteria):
    """CSV export of the current SQLite workspace, with each row's actual provenance."""
    # Gabungkan metadata katalog dengan record aktual; ekspor tidak menciptakan nilai untuk sel yang kosong.
    names={c['id']:c['label'] for c in candidates}
    info={c['code']:c for c in criteria}
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\n')
    # When users open exported CSV in Excel/Sheets, do not evaluate source text
    # as an injected formula. The numerical value column remains numerical.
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

@app.get('/api/export/measurements.csv')
def export_measurement_csv():
    with dbs.connect() as db:
        snapshot=payload(db,compact=True)
        content=csv_measurements(snapshot['measurements'],snapshot['candidates'],snapshot['criteria'])
        prefix='SIMULASI' if snapshot['mode']=='synthetic' else 'PENELITIAN'
        return Response(content=content,media_type='text/csv; charset=utf-8',headers={
            'Content-Disposition':f'attachment; filename="jpo_{prefix.lower()}_measurements.csv"',
            'Cache-Control':'no-store'})

@app.get('/api/export')
# JSON merupakan snapshot aplikasi (hasil terbaru dan audit terbatas), bukan backup database lengkap atau mekanisme restore.
def export():
    with dbs.connect() as db:
        data=payload(db);data['exported_at']=dbs.now()
        return JSONResponse(data,headers={'Content-Disposition':'attachment; filename="jpo-research-workspace.json"'})

# Explicit surface: compiled assets are served from the same origin as the API.
if STATIC.is_dir():
    app.mount('/assets',StaticFiles(directory=STATIC),name='assets')

@app.get('/')
def index():
    return FileResponse(STATIC/'index.html',headers={'Cache-Control':'no-store'})