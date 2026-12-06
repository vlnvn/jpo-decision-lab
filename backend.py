"""JPO Decision Lab — backend: katalog, algoritma, database, simulasi, API."""
from __future__ import annotations
import csv, hashlib, io, json, math, os, random, re, sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from statistics import correlation, StatisticsError
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, field_validator, model_validator
# Vercel: SQLite sementara, atau PostgreSQL jika DSN tersedia.
if os.environ.get('VERCEL') and not os.environ.get('JPO_DATABASE_URL','').strip():
    os.environ['JPO_EPHEMERAL_STORAGE'] = '1'
    os.environ.setdefault('JPO_DATABASE', '/tmp/jpo.sqlite3')
# region 01 KATALOG | kandidat, indikator, benefit/cost, sumber
GROUPS = ["Keselamatan", "Kebutuhan Pejalan Kaki", "Aksesibilitas", "Kelayakan Teknis", "Ekonomi"]
CANDIDATES = [
    ("A1", "Area Unpad/BNI"),
    ("A2", "Simpang Ciseke/Sayang"),
    ("A3", "Depan ITB Jatinangor"),
    ("A4", "GKPN/IPDN — identitas titik belum dikonfirmasi"),
]
# Tuple: kode, indeks kelompok, nama, arah prioritas, satuan, definisi pengukuran. Urutan menentukan kolom bobot global.
CRITERIA = [
 ("C1.1",0,"Riwayat kecelakaan pedestrian","Benefit","kejadian/tahun","Kejadian dalam ruang dan periode yang konsisten; sumber resmi"),
 ("C1.2",0,"Kecepatan kendaraan","Benefit","km/jam","Rata-rata atau persentil dari survei/perangkat terkalibrasi"),
 ("C1.3",0,"Volume lalu lintas","Benefit","kendaraan/jam","Penghitungan kendaraan dengan periode yang sebanding"),
 ("C1.4",0,"Kompleksitas penyeberangan","Benefit","lajur","Jumlah lajur aktif yang dilintasi"),
 ("C2.1",1,"Volume penyeberang","Benefit","orang/jam","Pedestrian yang benar-benar menyeberang"),
 ("C2.2",1,"Intensitas jam sibuk","Benefit","orang/15 menit","Puncak dalam jendela observasi 15 menit"),
 ("C3.1",2,"Jarak ke pusat aktivitas","Cost","m","Jarak berjalan/jaringan ke aktivitas atau fasilitas publik"),
 ("C3.2",2,"Jarak ke transportasi umum","Cost","m","Jarak berjalan ke titik layanan transportasi terdekat"),
 ("C4.1",3,"Ketersediaan ruang/lahan","Benefit","m²","Luas efektif untuk struktur dan akses setelah kajian"),
 ("C4.2",3,"Hambatan fisik/geometrik","Cost","ordinal 1–5","Skor audit lapangan; rubrik belum disetujui"),
 ("C4.3",3,"Kelayakan akses difabel","Benefit","ordinal 1–5","Skor rancangan akses inklusif; rubrik belum disetujui"),
 ("C5.1",4,"Estimasi biaya pembangunan","Cost","Rp","Biaya awal konstruksi dengan rincian cakupan"),
 ("C5.2",4,"Kebutuhan lahan tambahan","Cost","m²","Luas tanah tambahan yang mungkin perlu penanganan"),
 ("C5.3",4,"Estimasi biaya pemeliharaan","Cost","Rp/tahun","Perkiraan pemeliharaan tahunan"),
]
# Public landmark reference pins—not validated JPO crossing locations.
REFERENCE_AREAS = [
    {"candidate_id":"A1", "label":"Gerbang Unpad", "latitude":-6.9314972, "longitude":107.7762528, "source":"https://commons.wikimedia.org/wiki/File:Gerbang_Universitas_Padjadjaran_Jatinangor_(2024).jpg", "method":"Geotag foto gerbang Unpad 2024", "precision":"Landmark, bukan titik crossing", "verified_crossing":False},
    {"candidate_id":"A2", "label":"Jalan Ciseke", "latitude":-6.9327467, "longitude":107.7749886, "source":"https://peraturan.bpk.go.id/Download/323294/2.%20Perbup%20336%20Thn%202022%20ttg%20Batas%20Ds%20Hegarmanah%2C%20Kec.%20Jatinangor.pdf", "method":"Koordinat referensi Jalan Ciseke dari dokumen batas desa, tidak membuktikan posisi Simpang Ciseke/Sayang", "precision":"Koridor jalan, bukan titik crossing", "verified_crossing":False},
    {"candidate_id":"A3", "label":"Kampus ITB Jatinangor (referensi kawasan)", "latitude":-6.9280900, "longitude":107.7704500, "source":"https://p2k.stekom.ac.id/ensiklopedia/Kampus_ITB_Jatinangor", "method":"Koordinat umum Kampus ITB Jatinangor dari direktori sekunder; sumber tidak mengidentifikasi gerbang utama atau titik crossing", "precision":"Koordinat referensi kampus, bukan titik gerbang atau crossing", "verified_crossing":False},
    {"candidate_id":"A4", "label":"Gerbang PKD IPDN", "latitude":-6.9330625, "longitude":107.7635625, "source":"https://www.arsitag.com/project/videotron-gerbang-pkd-kampus-ipdn-jatinangor/photo/203405", "method":"Titik pusat plus code 3Q87+QC5 (referensi gerbang PKD), bukan koordinat GKPN ataupun titik crossing", "precision":"Landmark berbasis plus code, bukan titik crossing", "verified_crossing":False},
]
PAPER_TITLE = "Model Pendukung Keputusan untuk Memprioritaskan Lokasi Jembatan Penyeberangan Orang di Jatinangor"
REFERENCES = [
 {"id":"paper","label":"Paper kelompok — Tabel II","url":None,"role":"Definisi kriteria dan kandidat"},
 {"id":"speed","label":"Permenhub PM 111/2015 — aturan batas kecepatan","url":"https://jdih.kemenhub.go.id/peraturan/detail?data=05G3OMsYHZy1KUd8c5eOE38VyYryVUJ0c8m6xDzSKTZ38cNcwqcgz4ed4MRKP4tx4OVxjOjVbT44pH7luwUlV38W3hxIco9HU91PMr0iw8bU5cTvSFZ5jxo1rD6yylVzFwK1PTJOWYOYB","role":"Konteks regulasi, bukan distribusi kecepatan teramati"},
 {"id":"budget-kp","label":"Rencana anggaran JPO Kulon Progo 2024","url":"https://jdih.kulonprogokab.go.id/peraturan/2523/Salinan%2BSK-121-C-2024.pdf","role":"Contoh alokasi Rp3.082.633.000; bukan perkiraan biaya Jatinangor"},
 {"id":"budget-jkt","label":"RUP Dinas Bina Marga DKI Jakarta 2024","url":"https://www.jakarta.go.id/storage/files/shares/CSV/RUP/RUP%202024.pdf","role":"Contoh nilai paket multi-JPO; cakupan dan biaya per lokasi tidak diketahui"},
 {"id":"bps","label":"BPS — Kecamatan Jatinangor Dalam Angka 2026","url":"https://sumedangkab.bps.go.id/id/publication/2026/09/28/c1c3e8b08d871bd4bd577b35/kecamatan-jatinangor-dalam-angka-2026.html","role":"Konteks administrasi; bukan pengukuran 14 subkriteria"},
 {"id":"pedestrian","label":"Pedoman fasilitas pejalan kaki Permen PUPR 03/2014","url":"https://peraturan.bpk.go.id/Details/128205/permen-pupr-no-03prtm2014-tahun-2014","role":"Konteks perencanaan; bukan keputusan konstruksi otomatis"},
]
# endregion
# region 02 GEOGRAFI | batas studi dan ray casting
@lru_cache(maxsize=1)
def boundary():
    return json.loads(GEOGRAPHY_JSON)['features'][0]['geometry']
def ring_position(x, y, ring):
    """Return 0 outside, 1 inside, 2 on boundary."""
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        cross = (x-ax)*(by-ay) - (y-ay)*(bx-ax)
        if abs(cross) <= 1e-12 and min(ax,bx)-1e-12 <= x <= max(ax,bx)+1e-12 and min(ay,by)-1e-12 <= y <= max(ay,by)+1e-12:
            return 2
        # Ray casting: paritas jumlah perpotongan garis horizontal menentukan apakah titik berada di dalam ring.
        if (ay > y) != (by > y) and x < ax + (y-ay)*(bx-ax)/(by-ay):
            inside = not inside
    return int(inside)
def district_covers(latitude, longitude):
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return False
    # GeoJSON memakai [longitude, latitude], sedangkan parameter API latitude, longitude. Balik urutan saat uji ring.
    geometry = boundary()
    polygons = [geometry['coordinates']] if geometry['type']=='Polygon' else geometry['coordinates']
    for outer, *holes in polygons:
        if ring_position(longitude, latitude, outer) and not any(ring_position(longitude, latitude, hole)==1 for hole in holes):
            return True
    return False
# endregion
# region 03 FUZZY AHP | TFN, matriks, CR, Buckley, bobot global
# RI (Random Index) dipakai untuk menghitung CR; tabel ini membatasi ukuran matriks sampai 9.
RI={1:0,2:0,3:.58,4:.9,5:1.12,6:1.24,7:1.32,8:1.41,9:1.45}
GROUP_SIZES=[4,2,2,3,3]
LEVELS=['main','local0','local1','local2','local3','local4']
LEVEL_NAMES={'main':'Lima kelompok kriteria','local0':'Keselamatan','local1':'Kebutuhan pejalan kaki',
             'local2':'Aksesibilitas','local3':'Kelayakan teknis','local4':'Ekonomi'}
CR_LIMIT=0.10
class ModelError(ValueError): pass
def pairs(n):
    return [(i,j) for i in range(n) for j in range(i+1,n)]
def level_size(level,group_sizes=GROUP_SIZES):
    return len(group_sizes) if level=='main' else group_sizes[int(level[-1])]
def tfn(intensity):
    """Saaty intensity -> triangular fuzzy number (l,m,u), bounded to [1/9, 9]."""
    s=int(intensity)
    if not s or abs(s)>9:raise ModelError('Intensitas harus ±1 sampai ±9.')
    # Tanda negatif menyatakan B lebih penting, bukan bobot negatif. Invers TFN membalik urutan batas (1/u, 1/m, 1/l).
    if s<0:
        l,m,u=tfn(-s)
        return (1/u,1/m,1/l)
    if s==1:return (1.,1.,1.)
    return (float(s-1),float(s),float(min(9,s+1)))
def judgment_matrix(n, values, fuzzy=False):
    # Matriks resiprokal: a_ii = 1, a_ji = 1/a_ij. Pasangan yang kosong tidak dianggap sama penting.
    matrix=[[((1.,1.,1.) if fuzzy else 1.) if i==j else None for j in range(n)] for i in range(n)]
    for i,j in pairs(n):
        if (i,j) not in values:raise ModelError(f'Perbandingan {i+1}–{j+1} belum diisi')
        l,m,u=tfn(values[(i,j)]); matrix[i][j]=(l,m,u) if fuzzy else m
        matrix[j][i]=(1/u,1/m,1/l) if fuzzy else 1/m
    return matrix
def geo(values):
    if not values or any(v<=0 or not math.isfinite(v) for v in values):raise ModelError('Bobot matriks tidak valid')
    # Geometric mean lewat log menghindari perkalian langsung berulang dan menjaga nilai positif.
    return math.exp(sum(math.log(v) for v in values)/len(values))
def normalized(weights):
    total=sum(weights)
    if total<=0 or not math.isfinite(total):raise ModelError('Jumlah bobot tidak valid')
    return [v/total for v in weights]
def crisp_weights(matrix):
    return normalized([geo(row) for row in matrix])
def consistency(matrix):
    # CR menggunakan aproksimasi lambda_max dari bobot geometric mean, bukan solver eigenvalue penuh.
    n = len(matrix); weights = crisp_weights(matrix)
    if n<3:return {'cr':0.,'ci':0.,'lambda_max':float(n)}
    lambda_max = sum(sum(a*wj for a,wj in zip(row,weights))/wi for row,wi in zip(matrix,weights))/n
    # CI = (lambda_max - n)/(n - 1); CR = CI/RI. Clamp nol meredam galat floating-point.
    ci = max(0., (lambda_max-n)/(n-1))
    return {'cr':ci/RI[n],'ci':ci,'lambda_max':lambda_max}
def level_status(values, level, group_sizes=GROUP_SIZES):
    n=level_size(level,group_sizes);total=len(pairs(n))
    filled=sum(1 for p in pairs(n) if p in values)
    status={'level':level,'filled':filled,'total':total,'complete':filled==total,'cr':None,'consistent':None}
    # CR baru bermakna setelah seluruh perbandingan tersedia; None berarti belum bisa dinilai.
    if filled==total:
        cr=consistency(judgment_matrix(n,values,False))['cr']
        status.update(cr=cr,consistent=cr<=CR_LIMIT+1e-12)
    return status
def fuzzy_level_weights(matrices):
    n=len(matrices[0])
    # Agregasi judgment beberapa pakar per komponen TFN dengan geometric mean (AIJ), bukan rata-rata skor akhir.
    aggregated=[[[geo([m[i][j][k] for m in matrices]) for k in range(3)] for j in range(n)] for i in range(n)]
    # Buckley: r_i adalah geometric mean setiap baris fuzzy; jumlah r_i dihitung per komponen.
    row_means=[[geo([t[k] for t in row]) for k in range(3)] for row in aggregated]
    total_fuzzy=[sum(t[k] for t in row_means) for k in range(3)]
    # Perkalian dengan invers fuzzy dari jumlah seluruh r_i: (l/sum_u, m/sum_m, u/sum_l).
    fuzzy_weights=[(t[0]/total_fuzzy[2],t[1]/total_fuzzy[1],t[2]/total_fuzzy[0]) for t in row_means]
    # Centroid (l+m+u)/3 mengubah TFN menjadi angka crisp; normalisasi akhir diperlukan.
    return normalized([sum(t)/3 for t in fuzzy_weights]), fuzzy_weights
def calculate_weights(experts,group_sizes=GROUP_SIZES):
    if not experts:raise ModelError('Belum ada penilai. Tambahkan minimal satu penilai di Penilaian pakar.')
    gaps=[]
    for expert in experts:
        for level in LEVELS:
            st=level_status(expert['judgments'].get(level,{}),level,group_sizes)
            if not st['complete']:gaps.append(f"{expert['name']} · {LEVEL_NAMES[level]} ({st['filled']}/{st['total']})")
    if gaps:raise ModelError('Matriks perbandingan belum lengkap: '+'; '.join(gaps))
    group_weights=[];diagnostics=[];crisp_group_weights=[];fuzzy_triangles=[]
    for level,n in zip(LEVELS,[len(group_sizes),*group_sizes]):
        matrices=[];crisp_matrices=[]
        for expert in experts:
            values=expert['judgments'].get(level,{})
            cm=judgment_matrix(n,values,False)
            diag=consistency(cm)
            diagnostics.append({'expert':expert['name'],'level':level,'cr':diag['cr']})
            if diag['cr']>CR_LIMIT+1e-12:
                raise ModelError(f"Penilaian tidak konsisten: {expert['name']} · {LEVEL_NAMES[level]}, CR={diag['cr']:.3f} (batas 0,10). Tinjau ulang perbandingan pada matriks ini.")
            matrices.append(judgment_matrix(n,values,True))
            crisp_matrices.append(cm)
        weights,triangles=fuzzy_level_weights(matrices)
        group_weights.append(weights);fuzzy_triangles.append(triangles)
        crisp_avg=[[geo([m[i][j] for m in crisp_matrices]) for j in range(n)] for i in range(n)]
        crisp_group_weights.append(crisp_weights(crisp_avg))
    # Bobot global subkriteria = bobot kelompok induk x bobot lokal; urutannya harus sama dengan kolom matriks TOPSIS.
    global_weights=normalized([group_weights[0][g]*w for g in range(len(group_sizes)) for w in group_weights[g+1]])
    crisp_global=normalized([crisp_group_weights[0][g]*w for g in range(len(group_sizes)) for w in crisp_group_weights[g+1]])
    return {'weights':global_weights,'group_weights':group_weights[0],'local_weights':group_weights[1:],
            'fuzzy_group_weights':[list(t) for t in fuzzy_triangles[0]],
            'crisp_weights':crisp_global,'crisp_group_weights':crisp_group_weights[0],'diagnostics':diagnostics}
# endregion
# region 04 TOPSIS | normalisasi, ideal, jarak, skor dan ranking
def topsis(matrix, weights, directions):
    m = len(matrix); n = len(weights)
    if m<2 or any(len(row)!=n for row in matrix) or len(directions)!=n:raise ModelError('Bentuk matriks keputusan TOPSIS tidak valid')
    if any(not isinstance(x,(int,float)) or not math.isfinite(x) or x<0 for row in matrix for x in row):raise ModelError('Nilai matriks keputusan tidak valid')
    if any(not math.isfinite(x) or x<0 for x in weights) or abs(sum(weights)-1)>1e-8:raise ModelError('Bobot TOPSIS tidak valid')
    # Normalisasi vektor per kolom menghilangkan pengaruh satuan. hypot lebih stabil daripada sqrt(sum(x**2)).
    norms=[math.hypot(*(row[j] for row in matrix)) for j in range(n)]
    if any(not math.isfinite(x) for x in norms):raise ModelError('Norma kolom melebihi kapasitas numerik; periksa skala satuan')
    # Kolom seluruhnya nol tidak membedakan alternatif dan diberi kontribusi nol, bukan dibagi nol.
    weighted=[[0. if norms[j]==0 else (row[j]/norms[j])*weights[j] for j in range(n)] for row in matrix]
    # Solusi ideal positif/negatif dibentuk dari arah prioritas: Benefit maksimum, Cost minimum (dan sebaliknya).
    ideal_positive = []; ideal_negative = []
    for j in range(n):
        vals=[row[j] for row in weighted]
        if directions[j] not in ('Benefit','Cost'):raise ModelError('Arah kriteria tidak valid')
        ideal_positive.append(max(vals) if directions[j]=='Benefit' else min(vals))
        ideal_negative.append(min(vals) if directions[j]=='Benefit' else max(vals))
    out=[]
    for i,row in enumerate(weighted):
        # D+ dan D- adalah jarak Euclidean ke solusi ideal. C* = D-/(D+ + D-), bukan probabilitas kecelakaan.
        d_plus = math.dist(row, ideal_positive); d_minus = math.dist(row, ideal_negative)
        # Jika kedua ideal berimpit, tidak ada dasar membedakan alternatif; jangan memaksakan skor/ranking.
        if d_plus+d_minus==0:raise ModelError('Semua alternatif identik (equal); peringkat tidak terdefinisi (undefined)')
        out.append({'candidate_index':i,'score':d_minus/(d_plus+d_minus),'d_plus':d_plus,'d_minus':d_minus})
    out.sort(key=lambda a:(-a['score'],a['candidate_index']))
    # Competition ranking (1,1,3) untuk skor dalam toleransi 1e-10 dari awal kelompok; indeks hanya tie-break tampilan.
    group_start=0
    for idx,r in enumerate(out):
        if abs(out[group_start]['score']-r['score'])>1e-10:group_start=idx
        r['rank']=group_start+1
    return {'ranked':out,'ideal_positive':ideal_positive,'ideal_negative':ideal_negative,'norms':norms,'zero_norm_columns':[j for j,x in enumerate(norms) if not x]}
# endregion
# region 05 ROBUSTNESS | sensitivity, rank reversal, Spearman
def sensitivity(matrix, weights, directions, fraction=.10, group_sizes=GROUP_SIZES):
    base={r['candidate_index'] for r in topsis(matrix,weights,directions)['ranked'] if r['rank']==1}
    scenarios=[];groups=[g for g,n in enumerate(group_sizes) for _ in range(n)]
    for g in range(len(group_sizes)):
        for factor in (1-fraction,1+fraction):
            # Ubah bobot seluruh subkriteria dalam satu kelompok sebesar faktor relatif, lalu normalisasi ulang. Data tetap.
            altered=normalized([v*(factor if groups[j]==g else 1) for j,v in enumerate(weights)])
            rank=topsis(matrix,altered,directions)['ranked']
            scenarios.append({'group':g,'factor':factor,'leader_changed':{r['candidate_index'] for r in rank if r['rank']==1}!=base,
                              'leader_index':rank[0]['candidate_index'],'leader_indices':[r['candidate_index'] for r in rank if r['rank']==1],'order':[r['candidate_index'] for r in rank]})
    return scenarios
def leave_one_out(matrix, weights, directions):
    """Rank-reversal check (paper IV.D): drop each alternative, re-run TOPSIS on the rest
    and report pairs of remaining alternatives whose relative order flips."""
    if len(matrix)<3:return []
    full=topsis(matrix,weights,directions)['ranked']
    position={r['candidate_index']:r['rank'] for r in full}
    out=[]
    for removed in range(len(matrix)):
        keep=[i for i in range(len(matrix)) if i!=removed]
        try:
            sub=topsis([matrix[i] for i in keep],weights,directions)['ranked']
        # Skenario penghapusan yang tidak terdefinisi dicatat terpisah; tidak membatalkan ranking baseline yang valid.
        except ModelError as exc:
            out.append({'removed_index':removed,'order':[],'reversals':[], 'status':'undefined','reason':str(exc)})
            continue
        order=[keep[r['candidate_index']] for r in sub]
        ranks={keep[r['candidate_index']]:r['rank'] for r in sub}
        reversals=[[a,b] for x,a in enumerate(order) for b in order[x+1:] if ranks[a]<ranks[b] and position[a]>position[b]]
        out.append({'removed_index':removed,'order':order,'reversals':reversals,'status':'ok'})
    return out
def average_ranks(ranks):
    """Convert ties (including competition ranks) to midranks."""
    ordered=sorted(ranks, key=ranks.get)
    out={}
    start=0
    while start<len(ordered):
        end=start+1
        while end<len(ordered) and ranks[ordered[end]]==ranks[ordered[start]]:
            end+=1
        for key in ordered[start:end]:
            out[key]=(start+1+end)/2
        start=end
    return out
def spearman(rank_a, rank_b):
    if set(rank_a)!=set(rank_b) or len(rank_a)<2:return None
    # Spearman = Pearson atas midrank; correlation menangani rumus Pearson.
    a,b=average_ranks(rank_a),average_ranks(rank_b)
    try:
        return max(-1., min(1., correlation(list(a.values()), [b[k] for k in a])))
    except StatisticsError:
        return None  # Ranking konstan: korelasi tidak terdefinisi.
# endregion
# region 06 PENYIMPANAN | adapter PostgreSQL, SQLite, transaksi
_PRIMARY_ORDER = {
    'candidates':'id', 'criteria':'group_index,code',
    'measurements':'candidate_id,code', 'judgments':'expert_id,level,pair_i,pair_j',
    'experts':'id', 'observations':'id', 'runs':'id', 'audit':'id', 'settings':'key',
}
_GENERATED_IDS = {'experts','observations','runs','audit'}
class Record(dict):
    """Match SQLite's named and positional row access."""
    def __getitem__(self, key):
        if isinstance(key,int):
            return tuple(self.values())[key]
        return super().__getitem__(key)
class Cursor:
    def __init__(self, cursor, lastrowid=None):
        self.cursor=cursor
        self.lastrowid=lastrowid
    def fetchone(self):
        row=self.cursor.fetchone()
        return Record(row) if row is not None else None
    def fetchall(self):
        return [Record(row) for row in self.cursor.fetchall()]
    def __iter__(self):
        return (Record(row) for row in self.cursor)
class PostgresConnection:
    def __init__(self, connection):
        self.connection=connection
    def execute(self, statement, parameters=()):
        # Statements and identifiers are internal constants. Values are always bound.
        sql=statement.strip()
        if sql.startswith('INSERT OR IGNORE INTO '):
            sql=sql.replace('INSERT OR IGNORE INTO ','INSERT INTO ',1)+' ON CONFLICT DO NOTHING'
        match=re.fullmatch(r'SELECT \* FROM (\w+) ORDER BY rowid',sql)
        if match:
            table=match.group(1)
            sql=f'SELECT * FROM {table} ORDER BY {_PRIMARY_ORDER[table]}'
        insert=re.match(r'INSERT INTO (\w+)\(',sql)
        generated=bool(insert and insert.group(1) in _GENERATED_IDS)
        # PostgreSQL RETURNING id menggantikan lastrowid SQLite untuk tabel ber-ID otomatis.
        if generated:
            sql+=' RETURNING id'
        cursor=self.connection.execute(sql.replace('?', '%s'),parameters)
        lastrowid=cursor.fetchone()['id'] if generated else None
        return Cursor(cursor,lastrowid)
def schema_for_postgres(schema):
    return (schema.replace('INTEGER PRIMARY KEY AUTOINCREMENT','BIGSERIAL PRIMARY KEY')
                  .replace('expert_id INTEGER','expert_id BIGINT')
                  .replace(' REAL',' DOUBLE PRECISION'))
# Skema database dan transaksi
DB_PATH=Path(os.environ.get('JPO_DATABASE', str(Path.home()/'.jpo-decision-lab'/'defense.sqlite3')))
def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
# Prioritas DSN PostgreSQL, lalu fallback sementara Vercel, terakhir SQLite lokal. Persistensi bukan isolasi pengguna.
def storage_mode():
    if os.environ.get('JPO_DATABASE_URL','').strip():
        return 'postgresql'
    if os.environ.get('VERCEL') or os.environ.get('JPO_EPHEMERAL_STORAGE')=='1':
        return 'ephemeral'
    return 'sqlite'
@contextmanager
def connect():
    dsn=os.environ.get('JPO_DATABASE_URL','').strip()
    if dsn:
        import psycopg
        from psycopg.rows import dict_row
        # Advisory lock per transaksi menyelaraskan operasi workspace lintas instance; lock lepas saat commit/rollback.
        with psycopg.connect(dsn,row_factory=dict_row,connect_timeout=10) as connection:
            connection.execute("SET LOCAL lock_timeout = '10s'")
            connection.execute('SELECT pg_advisory_xact_lock(724601031521)')
            yield PostgresConnection(connection)
        return
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB_PATH,timeout=10)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        # Ambil write reservation sejak awal agar validasi, mutation dan snapshot memakai keadaan konsisten; rollback jika gagal.
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
SCHEMA="""
CREATE TABLE IF NOT EXISTS candidates ( id TEXT PRIMARY KEY, label TEXT NOT NULL, latitude REAL, longitude REAL, coordinate_source TEXT, coordinate_verified INTEGER NOT NULL DEFAULT 0, identity_verified INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS criteria ( code TEXT PRIMARY KEY, group_index INTEGER NOT NULL, label TEXT NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('Benefit','Cost')), unit TEXT NOT NULL, definition TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS measurements ( candidate_id TEXT NOT NULL REFERENCES candidates(id), code TEXT NOT NULL REFERENCES criteria(code), value REAL NOT NULL CHECK(value >= 0), source TEXT NOT NULL, period TEXT NOT NULL, origin TEXT NOT NULL CHECK(origin IN ('synthetic','field')), checked INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL, PRIMARY KEY(candidate_id,code) );
CREATE TABLE IF NOT EXISTS experts ( id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, origin TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS judgments ( expert_id INTEGER NOT NULL REFERENCES experts(id) ON DELETE CASCADE, level TEXT NOT NULL, pair_i INTEGER NOT NULL, pair_j INTEGER NOT NULL, intensity INTEGER NOT NULL CHECK(intensity BETWEEN -9 AND 9 AND intensity != 0), PRIMARY KEY(expert_id,level,pair_i,pair_j) );
CREATE TABLE IF NOT EXISTS observations ( id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id TEXT NOT NULL REFERENCES candidates(id), pedestrians_hour REAL NOT NULL, peak_15min REAL NOT NULL, vehicles_hour REAL NOT NULL, speed_kmh REAL, calibrated INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL, period TEXT NOT NULL, origin TEXT NOT NULL, applied INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS runs ( id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, mode TEXT NOT NULL, dataset_hash TEXT NOT NULL, result_json TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS audit ( id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL );
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
def initialize():
    with connect() as db:
        schema=schema_for_postgres(SCHEMA) if storage_mode()=='postgresql' else SCHEMA
        for statement in schema.split(';'):
            if statement.strip():db.execute(statement)
        # Seed katalog hanya pada inisialisasi pertama; restart tidak menghidupkan kembali kandidat/kriteria yang sudah dihapus.
        if not db.execute("SELECT 1 FROM settings WHERE key='catalog_initialized'").fetchone():
            for id,label in CANDIDATES:
                db.execute("INSERT OR IGNORE INTO candidates(id,label,updated_at) VALUES(?,?,?)",(id,label,now()))
            for row in CRITERIA:
                db.execute("INSERT OR IGNORE INTO criteria(code,group_index,label,direction,unit,definition) VALUES(?,?,?,?,?,?)",row)
            db.execute("INSERT INTO settings(key,value) VALUES('catalog_initialized','1')")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('candidate_sequence','4')")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('mode','empty')")
        for row in db.execute('SELECT * FROM candidates WHERE coordinate_verified=1').fetchall():
            if row['latitude'] is None or row['longitude'] is None or not (row['coordinate_source'] or '').strip() or not district_covers(row['latitude'],row['longitude']):
                db.execute('UPDATE candidates SET coordinate_verified=0,updated_at=? WHERE id=?',(now(),row['id']))
                audit(db,'coordinate_verification_revoked',{'candidate':row['id'],'reason':'Missing source or outside generalized study boundary'})
# Audit ditulis bersama operasi pemicunya. Log aplikasi biasa, bukan immutable ledger.
def audit(db,action,payload):
    db.execute("INSERT INTO audit(created_at,action,payload) VALUES(?,?,?)",(now(),action,json.dumps(payload,ensure_ascii=False)))
def workspace_mode(db):
    r=db.execute("SELECT value FROM settings WHERE key='mode'").fetchone()
    return r[0] if r else 'empty'
def set_mode(db,val):
    db.execute("INSERT INTO settings(key,value) VALUES('mode',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(val,))
# endregion
# region 07 SIMULASI | seed, pengukuran, pakar sintetis
ASSUMPTIONS={
 "C1.1": (0,4,"illustrative count, no official crossing-level dataset"),
 "C1.2": (22,46,"illustrative speeds under national urban reference of 50 km/h; actual road limit unverified"),
 "C1.3": (450,1900,"assumed one-hour traffic sample; no confirmed Jatinangor count"),
 "C1.4": (2,6,"illustrative lane count; verify road geometry"),
 "C2.1": (80,550,"assumed crossings/hour; no verified pedestrian survey"),
 "C2.2": (25,145,"assumed peak crossings/15 min; constrained by hourly pedestrians"),
 "C3.1": (80,650,"illustrative walking distance; no mapped origin/destination measurements"),
 "C3.2": (35,510,"illustrative walking distance to transit; no GIS verification"),
 "C4.1": (65,460,"illustrative usable land area; site survey required"),
 "C4.2": (1,5,"ordinal rubric not agreed; illustration only"),
 "C4.3": (1,5,"ordinal rubric not agreed; illustration only"),
 "C5.1": (3.2e9,9.5e9,"illustrative budgets within multi-region public procurement scale; NOT an estimate for Jatinangor"),
 "C5.2": (0,350,"illustrative additional land; cadastral verification required"),
 "C5.3": (6e7,3.8e8,"assumed annual operations/maintenance; not from public cost dataset"),
}
INTEGER_CODES={"C1.1","C1.3","C1.4","C2.1","C2.2","C4.2","C4.3"}
# Vektor preferensi ilustratif per level, bukan jawaban pakar. Rasio antar elemen membentuk skala Saaty.
GROUP_BASE=[[4,2,2,1,1],[2,2,1,1],[2,1],[1,1],[2,1,1],[2,1,1]]
def demo_reset(db,seed:int):
    # RNG lokal dengan seed membuat skenario terulang untuk katalog dan urutan kandidat yang sama.
    rng=random.Random(seed)
    for table in ("observations","runs","judgments","experts","measurements"):
        db.execute(f"DELETE FROM {table}")
    db.execute("UPDATE candidates SET latitude=NULL,longitude=NULL,coordinate_source=NULL,coordinate_verified=0,identity_verified=0,note='',updated_at=?",(now(),))
    db.execute("UPDATE candidates SET label=? WHERE id='A4'",(CANDIDATES[3][1],))
    for id,name in CANDIDATES[:3]:
        db.execute("UPDATE candidates SET label=? WHERE id=?",(name,id))
    for candidate in db.execute('SELECT id FROM candidates ORDER BY id').fetchall():
        cid=candidate['id']
        pedestrian_hour=None
        for code,_,label,_,_,_ in CRITERIA:
            low,high,reason=ASSUMPTIONS[code]
            val=rng.uniform(low,high)
            if code=="C2.1":pedestrian_hour=round(val)
            # Puncak minimum ceil(total/4) bersifat matematis. Batas 65% hanya asumsi distribusi generator, bukan syarat survei.
            if code=="C2.2": val=max((pedestrian_hour+3)//4, min(val, int(pedestrian_hour*.65)))
            if code in INTEGER_CODES:val=round(val)
            if code in ("C5.1","C5.3"):val=round(val/1e7)*1e7
            else:val=round(val,2)
            source=f"SYNTHETIC seed={seed}; {reason}"
            db.execute("INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?)",(cid,code,val,source,'SIMULASI: interval konstruksi data, bukan survei','synthetic',1,now()))
    cur=db.execute("INSERT INTO experts(name,origin) VALUES(?,?)",('Panel simulasi — bobot ilustratif','synthetic'))
    expert=cur.lastrowid
    for level,values in zip(['main']+[f'local{g}' for g in range(5)], GROUP_BASE):
        for i,j in pairs(len(values)):
            r=values[i]/values[j]
            intensity=round(r) if r>=1 else -round(1/r)
            db.execute("INSERT INTO judgments(expert_id,level,pair_i,pair_j,intensity) VALUES(?,?,?,?,?)",(expert,level,i,j,intensity))
    set_mode(db,'synthetic')
    audit(db,'scenario_generated',{'seed':seed,'origin':'synthetic','warning':'No Jatinangor measurement or expert judgment was used'})
    return {'seed':seed,'origin':'synthetic','assumptions':ASSUMPTIONS}
# endregion
# region 08 API SETUP | FastAPI dan model input
ROOT=Path(__file__).resolve().parent
@asynccontextmanager
async def lifespan(_app:FastAPI):
    initialize()
    yield
app=FastAPI(title='JPO Decision Lab',version='2.0.0',docs_url='/api/docs',openapi_url='/api/openapi.json',lifespan=lifespan)
FIELD_LABELS={'value':'Nilai','source':'Sumber data','period':'Periode','label':'Nama titik','name':'Nama penilai',
    'seed':'Seed','pedestrians_hour':'Penyeberang/jam','peak_15min':'Puncak/15 menit','vehicles_hour':'Kendaraan/jam',
    'speed_kmh':'Kecepatan','latitude':'Lintang','longitude':'Bujur','coordinate_source':'Sumber koordinat',
    'note':'Catatan','intensity':'Intensitas','candidate_id':'Kandidat','code':'Kode kriteria','confirm':'Konfirmasi'}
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
    return JSONResponse(status_code=422,content={'detail':'; '.join(dict.fromkeys(_validation_text(e) for e in exc.errors()))})
def fail(code,message):raise HTTPException(status_code=code,detail=message)
def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):fail(422,'Nilai harus berupa angka yang valid')
    return float(v)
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
    def validate_map(self):
        if (self.latitude is None)!=(self.longitude is None):raise ValueError('Lintang dan bujur harus diisi bersamaan')
        if self.latitude is not None and not (-90<=self.latitude<=90 and -180<=self.longitude<=180):raise ValueError('Koordinat di luar rentang')
        if self.coordinate_verified and (self.latitude is None or not (self.coordinate_source or '').strip()):raise ValueError('Verifikasi koordinat memerlukan lintang, bujur, dan sumber koordinat')
        if self.coordinate_verified and not district_covers(self.latitude,self.longitude):raise ValueError('Titik terverifikasi harus berada di dalam batas visual Jatinangor')
        if not self.label.strip() or len(self.label.strip())<3:raise ValueError('Nama titik minimal 3 karakter')
        return self
class CandidateCreate(BaseModel):
    label:str=Field(min_length=3,max_length=110)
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
class CriteriaConfig(BaseModel):
    criteria:list[CriterionDefinition]=Field(min_length=5,max_length=45)
    confirm:Literal['REPLACE_CRITERIA']
class CSVImport(BaseModel):
    csv_text:str=Field(min_length=1,max_length=2_000_000)
    confirm:Literal['IMPORT_FIELD_MEASUREMENTS']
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
# endregion
# region 09 SNAPSHOT | readiness, hash dan status stale
def all_rows(db,table,order='rowid'):
    return [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY {order}')]
def group_sizes_for(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [sum(r['group_index']==i for r in rows) for i in range(len(GROUPS))]
def paper_catalog(db):
    rows=all_rows(db,'criteria','group_index,code')
    return [tuple(r[k] for k in ('code','group_index','label','direction','unit','definition')) for r in rows]==CRITERIA
# SHA-256 atas input terurut menandai hasil lama sebagai stale setelah perubahan. Ini bukan tanda tangan atau audit anti-tamper.
def dataset_fingerprint(db):
    snapshot={table:all_rows(db,table,order) for table,order in [
      ('candidates','id'),('criteria','group_index,code'),('measurements','candidate_id,code'),('experts','id'),('judgments','expert_id,level,pair_i,pair_j')]}
    for c in snapshot['candidates']:c.pop('updated_at',None)
    for c in snapshot['measurements']:c.pop('updated_at',None)
    return hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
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
    mode=workspace_mode(db)
    judgment_status=[]
    sizes=group_sizes_for(db)
    for e in ordered_experts(db):
        levels=[level_status(e['judgments'][lev],lev,sizes) for lev in LEVELS]
        judgment_status.append({'expert_id':e['id'],'levels':levels,
            'complete':all(s['complete'] for s in levels),'consistent':all(s['consistent'] for s in levels)})
    readiness={'measured':len(complete),'expected':len(candidates)*len(criteria), 'complete':len(complete)==len(candidates)*len(criteria), 'experts':len(experts), 'mode':mode,'coordinates_verified':sum(c['coordinate_verified'] for c in candidates),'identities_verified':sum(c['identity_verified'] for c in candidates),
               'identities_required':mode=='field','judgments_complete':bool(judgment_status) and all(s['complete'] and s['consistent'] for s in judgment_status),
               'has_baseline':bool(rows)}
    result={'paper':PAPER_TITLE,'storage':storage_mode(),'mode':mode,'candidates':candidates,'criteria':criteria,'paper_criteria':[dict(zip(('code','group_index','label','direction','unit','definition'),row)) for row in CRITERIA],'groups':GROUPS,'measurements':measures,'experts':experts,'judgments':judgments,'judgment_status':judgment_status,'observations':observations,'runs':runs,'readiness':readiness,'references':REFERENCES,'assumptions':ASSUMPTIONS,'dataset_hash':fingerprint,'app_version':'2.0.0'}
    if not compact:result['audit']=all_rows(db,'audit','id DESC')[:60]
    return result
# endregion
# region 10 WORKSPACE | health, peta, simulasi dan reset
@app.get('/api/health')
def health():
    storage=storage_mode()
    status={'service':'jpo-decision-lab','status':'ok','version':'2.0.0','storage':storage,'persistent':storage!='ephemeral'}
    try:
        with connect() as db:db.execute('SELECT 1').fetchone()
    except Exception:
        status['status']='database_unavailable'
        return JSONResponse(status_code=503,content=status)
    return status
@app.get('/api/geography/jatinangor')
def jatinangor_boundary():
    """Batas studi generalisasi, bukan batas hukum atau hasil survei."""
    feature_collection = json.loads(GEOGRAPHY_JSON)
    feature_collection["reference_areas"] = REFERENCE_AREAS
    return JSONResponse(feature_collection,headers={'Cache-Control':'no-store'})
@app.get('/api/workspace')
def workspace():
    with connect() as db:return payload(db)
@app.post('/api/workspace/demo')
def generate_demo(data:DemoRequest):
    if os.environ.get('JPO_ENV','development')=='production':fail(403,'Skenario sintetis dinonaktifkan pada mode produksi')
    with connect() as db:
        if not paper_catalog(db):fail(409,'Generator simulasi hanya mendukung katalog asli paper. Pulihkan katalog sebelum memulai simulasi; masukkan data sendiri untuk kriteria khusus.')
        demo_reset(db,data.seed)
        return payload(db)
@app.post('/api/workspace/clear')
def clear(data:ResetRequest):
    with connect() as db:
        for table in ('observations','runs','judgments','experts','measurements'):
            db.execute(f'DELETE FROM {table}')
        db.execute("UPDATE candidates SET latitude=NULL,longitude=NULL,coordinate_source=NULL,coordinate_verified=0,identity_verified=0,note='',updated_at=?",(now(),))
        set_mode(db,'empty');audit(db,'workspace_cleared',{'origin':'user'})
        return payload(db)
# endregion
# region 11 KONFIGURASI | kandidat dan kriteria
@app.post('/api/candidates')
def create_candidate(data:CandidateCreate):
    name=data.label.strip()
    if len(name)<3:fail(422,'Nama titik minimal 3 karakter')
    with connect() as db:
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
@app.delete('/api/candidates/{candidate_id}')
def remove_candidate(candidate_id:str):
    with connect() as db:
        if workspace_mode(db)=='synthetic':fail(409,'Kosongkan skenario simulasi sebelum mengubah kandidat')
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        if len(all_rows(db,'candidates'))<=2:fail(422,'TOPSIS memerlukan minimal dua kandidat')
        db.execute('DELETE FROM observations WHERE candidate_id=?',(candidate_id,))
        db.execute('DELETE FROM measurements WHERE candidate_id=?',(candidate_id,))
        db.execute('DELETE FROM candidates WHERE id=?',(candidate_id,))
        audit(db,'candidate_removed',{'id':candidate_id})
        return payload(db)
@app.put('/api/criteria')
def replace_criteria(data:CriteriaConfig):
    rows=data.criteria
    if len({r.code for r in rows})!=len(rows):fail(422,'Kode kriteria harus unik')
    # Batas 1-9 subkriteria per kelompok sesuai cakupan tabel RI. Lima kelompok paper tetap dipertahankan.
    if any(not 1<=sum(r.group_index==i for r in rows)<=9 for i in range(len(GROUPS))):fail(422,'Setiap kelompok membutuhkan 1–9 subkriteria (batas tabel RI)')
    original={r[0]:r for r in CRITERIA}
    for r in rows:
        if r.code in original and tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition'))!=original[r.code]:
            fail(422,'Definisi kode asli paper tidak boleh diubah. Gunakan kode baru untuk indikator alternatif.')
    with connect() as db:
        # Perbandingan pakar disimpan berdasarkan indeks posisi. Mengubah katalog saat ada judgment dapat menggeser arti pasangan.
        if workspace_mode(db)!='empty' or any(all_rows(db,t) for t in ('measurements','experts','judgments','observations','runs')):
            fail(409,'Ekspor dan kosongkan data penelitian terlebih dahulu sebelum mengubah struktur kriteria')
        db.execute('DELETE FROM criteria')
        for r in rows:
            db.execute('INSERT INTO criteria(code,group_index,label,direction,unit,definition) VALUES(?,?,?,?,?,?)',tuple(getattr(r,k) for k in ('code','group_index','label','direction','unit','definition')))
        audit(db,'criteria_configured',{'codes':[r.code for r in rows]})
        return payload(db)
@app.put('/api/candidates/{candidate_id}')
def update_candidate(candidate_id:str,data:CandidateUpdate):
    with connect() as db:
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        db.execute('UPDATE candidates SET label=?,latitude=?,longitude=?,coordinate_source=?,coordinate_verified=?,identity_verified=?,note=?,updated_at=? WHERE id=?',(
            data.label.strip(),data.latitude,data.longitude,(data.coordinate_source or '').strip() or None,int(data.coordinate_verified),int(data.identity_verified),data.note.strip(),now(),candidate_id))
        audit(db,'candidate_changed',{'id':candidate_id,'has_verified_coordinate':data.coordinate_verified})
        return payload(db)
# endregion
# region 12 PENGUKURAN | validasi, upsert, impor CSV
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
# Upsert pada primary key komposit membuat pengeditan memperbarui satu sel, bukan membuat duplikat.
def store_measurement(db,data):
    val=validate_measurement(data)
    if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
    if not db.execute('SELECT 1 FROM criteria WHERE code=?',(data.code,)).fetchone():fail(404,'Kriteria tidak ditemukan')
    db.execute('INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id,code) DO UPDATE SET value=excluded.value,source=excluded.source,period=excluded.period,origin=excluded.origin,checked=excluded.checked,updated_at=excluded.updated_at',(
        data.candidate_id,data.code,val,data.source.strip(),data.period.strip(),'field',int(data.checked),now()))
@app.put('/api/measurements')
def update_measurement(data:MeasurementUpdate):
    with connect() as db:
        if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum mengisi data lapangan.')
        store_measurement(db,data)
        if data.code in ('C2.1','C2.2') and data.checked:
            error=pedestrian_pair(db,data.candidate_id)
            if error:fail(422,error+'; tinjau pasangan nilai atau tandai draft terlebih dahulu')
        set_mode(db,'field')
        audit(db,'measurement_changed',{'candidate':data.candidate_id,'criterion':data.code,'checked':data.checked})
        return payload(db)
@app.post('/api/import/measurements.csv')
def import_measurements(data:CSVImport):
    required={'candidate_id','criterion_code','value','origin','checked','source','period'}
    with connect() as db:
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
# endregion
# region 13 PAKAR | penilai dan pairwise judgment
@app.post('/api/experts')
def add_expert(data:ExpertRequest):
    with connect() as db:
        if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif. Kosongkan data sebelum menambah penilai asli.')
        name=data.name.strip()
        if len(name)<3:fail(422,'Nama penilai minimal 3 karakter')
        if db.execute('SELECT 1 FROM experts WHERE lower(name)=lower(?)',(name,)).fetchone():fail(409,'Penilai dengan nama tersebut sudah ada')
        cur=db.execute('INSERT INTO experts(name,origin) VALUES(?,?)',(name,'field'))
        set_mode(db,'field');audit(db,'expert_added',{'id':cur.lastrowid})
        return payload(db)
@app.delete('/api/experts/{expert_id}')
def remove_expert(expert_id:int):
    with connect() as db:
        if workspace_mode(db)=='synthetic':fail(409,'Panel simulasi hanya dapat dihapus dengan Kosongkan data')
        row=db.execute('SELECT name FROM experts WHERE id=?',(expert_id,)).fetchone()
        if row is None:fail(404,'Penilai tidak ditemukan')
        db.execute('DELETE FROM judgments WHERE expert_id=?',(expert_id,))
        db.execute('DELETE FROM experts WHERE id=?',(expert_id,))
        audit(db,'expert_removed',{'id':expert_id,'name':row['name']})
        return payload(db)
@app.put('/api/judgments')
def update_judgments(data:JudgmentBatch):
    with connect() as db:
        if workspace_mode(db)=='synthetic':fail(409,'Skenario simulasi sedang aktif; penilaian simulasi tidak dapat diubah')
        if not db.execute('SELECT 1 FROM experts WHERE id=?',(data.expert_id,)).fetchone():fail(404,'Penilai tidak ditemukan')
        for x in data.pairs:
            if x.level not in LEVELS:fail(422,'Matriks perbandingan tidak dikenal')
            if not (0<=x.i<x.j<level_size(x.level,group_sizes_for(db))):fail(422,'Indeks pasangan di luar rentang')
        for x in data.pairs:
            if x.intensity is None:
                db.execute('DELETE FROM judgments WHERE expert_id=? AND level=? AND pair_i=? AND pair_j=?',(data.expert_id,x.level,x.i,x.j))
            else:
                db.execute('INSERT INTO judgments(expert_id,level,pair_i,pair_j,intensity) VALUES(?,?,?,?,?) ON CONFLICT(expert_id,level,pair_i,pair_j) DO UPDATE SET intensity=excluded.intensity',(
                    data.expert_id,x.level,x.i,x.j,x.intensity))
        audit(db,'judgments_updated',{'expert_id':data.expert_id,'count':sum(x.intensity is not None for x in data.pairs),
                                          'cleared':sum(x.intensity is None for x in data.pairs)})
        return payload(db)
def ordered_experts(db):
    ex=all_rows(db,'experts','id');rows=all_rows(db,'judgments','expert_id,level,pair_i,pair_j')
    for e in ex:
        e['judgments']={lev:{} for lev in LEVELS}
        for r in rows:
            if r['expert_id']==e['id']:
                e['judgments'][r['level']][(r['pair_i'],r['pair_j'])]=r['intensity']
    return ex
# endregion
# region 14 PEMERINGKATAN | proses DSS dan snapshot
@app.post('/api/rankings')
# Orkestrator ranking: validasi input -> Fuzzy AHP dan CR -> TOPSIS -> robustness -> simpan snapshot dan audit atomik.
def compute_rankings():
    with connect() as db:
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
        cur=db.execute('INSERT INTO runs(created_at,mode,dataset_hash,result_json) VALUES(?,?,?,?)',(
          now(),workspace_mode(db),hash_,json.dumps(result,ensure_ascii=False)))
        audit(db,'ranking_computed',{'run_id':cur.lastrowid,'mode':workspace_mode(db),'top':rank['ranked'][0]['candidate_id']})
        return payload(db)
# endregion
# region 15 OBSERVASI | rekam, terapkan, hitung ulang
@app.post('/api/observations')
# Pencatatan agregat manual tidak langsung mengubah matriks keputusan. Tidak ada kamera atau pipeline CV yang berjalan di sini.
def observe(data:ObservationInput):
    with connect() as db:
        if not db.execute('SELECT 1 FROM candidates WHERE id=?',(data.candidate_id,)).fetchone():fail(404,'Kandidat tidak ditemukan')
        mode=workspace_mode(db)
        if mode not in ('field','synthetic'):fail(409,'Isi data awal terlebih dahulu')
        if not db.execute('SELECT 1 FROM runs WHERE mode=? LIMIT 1',(mode,)).fetchone():
            fail(409,'Hitung peringkat awal (baseline) di Pemeringkatan sebelum mencatat observasi')
        cur=db.execute('INSERT INTO observations(candidate_id,pedestrians_hour,peak_15min,vehicles_hour,speed_kmh,calibrated,source,period,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(
            data.candidate_id,data.pedestrians_hour,data.peak_15min,data.vehicles_hour,data.speed_kmh,int(data.calibrated),data.source.strip(),data.period.strip(),'synthetic' if mode=='synthetic' else 'field',now()))
        audit(db,'observation_recorded',{'id':cur.lastrowid,'origin':mode})
        return payload(db)
@app.post('/api/observations/{observation_id}/apply')
# Penerapan eksplisit memutakhirkan indikator terkait; hasil baseline menjadi stale sampai dihitung ulang oleh pengguna.
def apply_observation(observation_id:int):
    with connect() as db:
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
            db.execute('INSERT INTO measurements(candidate_id,code,value,source,period,origin,checked,updated_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id,code) DO UPDATE SET value=excluded.value,source=excluded.source,period=excluded.period,origin=excluded.origin,checked=excluded.checked,updated_at=excluded.updated_at',(
               obs['candidate_id'],code,val,f"Observation #{observation_id}: {obs['source']}",obs['period'],origin,1,now()))
        db.execute('UPDATE observations SET applied=1 WHERE id=?',(observation_id,))
        audit(db,'observation_applied',{'id':observation_id,'codes':[x[0] for x in updates]})
        return payload(db)
# endregion
# region 16 EKSPOR DAN FRONTEND | CSV, JSON, halaman HTML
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
@app.get('/api/export/measurements.csv')
def export_measurement_csv():
    with connect() as db:
        snapshot=payload(db,compact=True)
        content=csv_measurements(snapshot['measurements'],snapshot['candidates'],snapshot['criteria'])
        prefix='SIMULASI' if snapshot['mode']=='synthetic' else 'PENELITIAN'
        return Response(content=content,media_type='text/csv; charset=utf-8',headers={
            'Content-Disposition':f'attachment; filename="jpo_{prefix.lower()}_measurements.csv"',
            'Cache-Control':'no-store'})
@app.get('/api/export')
# JSON merupakan snapshot aplikasi (hasil terbaru dan audit terbatas), bukan backup database lengkap atau mekanisme restore.
def export():
    with connect() as db:
        data=payload(db);data['exported_at']=now()
        return JSONResponse(data,headers={'Content-Disposition':'attachment; filename="jpo-research-workspace.json"'})
@app.get('/')
def index():
    return FileResponse(ROOT/'frontend.html',headers={'Cache-Control':'no-store'})
# endregion
# region 17 GEOJSON | HDX-BPS 2020; bukan data survei
GEOGRAPHY_JSON = r'''{"type":"FeatureCollection","metadata":{"boundary_kind":"generalized visual administrative boundary","fitness":"not legal boundary, not survey grade","source":"HDX-BPS 2020","source_url":"https://github.com/JfrAziz/indonesia-district","source_date":"2019-12-20","original_outer_vertices":1057,"display_outer_vertices":391,"aggregation":"dissolve of 12 village geometries"},"features":[{"type":"Feature","properties":{"code":"32.11.15","name":"KECAMATAN JATINANGOR","parent_name":"KABUPATEN SUMEDANG","source":"HDX-BPS-2020","source_date":"2019-12-20","valid_on":"2020-04-01","geometry_kind":"Dissolved perimeter of twelve village MultiPolygons","render_simplification_tolerance_degrees":0.00007,"usage":"Research cartographic context only; not a certified legal boundary"},"geometry":{"type":"Polygon","coordinates":[[[107.75885,-6.94373],[107.75779,-6.94212],[107.75765,-6.94117],[107.75808,-6.93995],[107.75778,-6.93957],[107.75727,-6.93945],[107.75696,-6.93835],[107.75715,-6.93787],[107.7574,-6.93782],[107.75756,-6.93721],[107.75782,-6.93675],[107.75771,-6.93663],[107.7574,-6.93668],[107.75739,-6.93653],[107.7576,-6.9361],[107.75755,-6.93588],[107.75766,-6.93562],[107.75755,-6.93529],[107.75795,-6.93512],[107.75802,-6.93483],[107.75799,-6.93409],[107.75771,-6.93345],[107.75726,-6.93296],[107.7573,-6.93239],[107.75774,-6.93236],[107.75786,-6.93213],[107.75783,-6.93166],[107.75741,-6.9315],[107.7576,-6.93024],[107.75762,-6.92934],[107.75737,-6.92917],[107.75687,-6.92917],[107.75694,-6.92878],[107.75716,-6.9287],[107.75737,-6.92816],[107.75771,-6.92803],[107.75784,-6.92751],[107.75771,-6.92733],[107.75776,-6.92719],[107.75837,-6.92704],[107.75849,-6.92673],[107.75802,-6.92587],[107.75858,-6.92546],[107.75876,-6.92544],[107.75879,-6.92476],[107.75837,-6.92422],[107.75835,-6.924],[107.75865,-6.92279],[107.75853,-6.9222],[107.75863,-6.92192],[107.75887,-6.92164],[107.75907,-6.92097],[107.75986,-6.92088],[107.76009,-6.92061],[107.75988,-6.92043],[107.75965,-6.9204],[107.7596,-6.92024],[107.7598,-6.91898],[107.75952,-6.91894],[107.75951,-6.91879],[107.7592,-6.91873],[107.75919,-6.91863],[107.75982,-6.91783],[107.75924,-6.91745],[107.75926,-6.91735],[107.75962,-6.91731],[107.75967,-6.91723],[107.75982,-6.91668],[107.75977,-6.91638],[107.75962,-6.91632],[107.75934,-6.91644],[107.75906,-6.91574],[107.75884,-6.91554],[107.7587,-6.91493],[107.75842,-6.9146],[107.75858,-6.91423],[107.75887,-6.91401],[107.75881,-6.91376],[107.75913,-6.91356],[107.75943,-6.91299],[107.75932,-6.91278],[107.76014,-6.91237],[107.7604,-6.91172],[107.76101,-6.91132],[107.76175,-6.91012],[107.76225,-6.90954],[107.76222,-6.90903],[107.7626,-6.90702],[107.76347,-6.90604],[107.76337,-6.90475],[107.76407,-6.90345],[107.76459,-6.90281],[107.76466,-6.90248],[107.76463,-6.90166],[107.76451,-6.9014],[107.76395,-6.90117],[107.76392,-6.90054],[107.76357,-6.89956],[107.76363,-6.89934],[107.76434,-6.89918],[107.76451,-6.89873],[107.76474,-6.89842],[107.76518,-6.89812],[107.76525,-6.89792],[107.76513,-6.89745],[107.76487,-6.89711],[107.76352,-6.89663],[107.76343,-6.89645],[107.76349,-6.89604],[107.76334,-6.89572],[107.76216,-6.89427],[107.76263,-6.89376],[107.76287,-6.89382],[107.76313,-6.89417],[107.76332,-6.89422],[107.76353,-6.8941],[107.76374,-6.89331],[107.76413,-6.89335],[107.76454,-6.89362],[107.76471,-6.89401],[107.76652,-6.89375],[107.76655,-6.89343],[107.76726,-6.89385],[107.76796,-6.89453],[107.77099,-6.89832],[107.77168,-6.89779],[107.77282,-6.89823],[107.77397,-6.89772],[107.77432,-6.89712],[107.77523,-6.89707],[107.77545,-6.89674],[107.77588,-6.89659],[107.77729,-6.89564],[107.77709,-6.89514],[107.77752,-6.89472],[107.77771,-6.89464],[107.77815,-6.89472],[107.77943,-6.89513],[107.77942,-6.89536],[107.78016,-6.89567],[107.78027,-6.89581],[107.78005,-6.89631],[107.77991,-6.89635],[107.78026,-6.89641],[107.78017,-6.89702],[107.78092,-6.89774],[107.78075,-6.8991],[107.7813,-6.89963],[107.78201,-6.89987],[107.78214,-6.90045],[107.7824,-6.90052],[107.78297,-6.9004],[107.78303,-6.90009],[107.78321,-6.89995],[107.78371,-6.90002],[107.78392,-6.90033],[107.78418,-6.90035],[107.7846,-6.90028],[107.78523,-6.89989],[107.78509,-6.89918],[107.78491,-6.89896],[107.78505,-6.89883],[107.78503,-6.89859],[107.78491,-6.89852],[107.78532,-6.89742],[107.78564,-6.89752],[107.78596,-6.89723],[107.78597,-6.89699],[107.78563,-6.89617],[107.78585,-6.89593],[107.78596,-6.89553],[107.78663,-6.89565],[107.78723,-6.89649],[107.78745,-6.89709],[107.78747,-6.8977],[107.78698,-6.89884],[107.78734,-6.89953],[107.78778,-6.89962],[107.78804,-6.89999],[107.78747,-6.9006],[107.78755,-6.90073],[107.788,-6.90071],[107.78824,-6.90135],[107.78813,-6.90199],[107.78805,-6.9022],[107.78779,-6.90237],[107.78773,-6.90291],[107.78699,-6.90493],[107.78691,-6.90532],[107.78706,-6.90595],[107.78701,-6.90637],[107.78672,-6.90677],[107.78619,-6.90678],[107.78603,-6.90671],[107.78604,-6.90655],[107.78637,-6.90646],[107.78648,-6.90618],[107.78578,-6.90599],[107.78531,-6.90628],[107.78438,-6.90738],[107.78348,-6.9074],[107.78329,-6.90768],[107.78331,-6.90783],[107.78375,-6.90826],[107.7837,-6.90842],[107.78294,-6.90864],[107.7825,-6.90953],[107.78266,-6.90986],[107.78418,-6.91041],[107.78443,-6.91075],[107.78429,-6.91129],[107.78385,-6.91173],[107.78346,-6.91195],[107.78287,-6.91285],[107.78296,-6.913],[107.78337,-6.91304],[107.78391,-6.91285],[107.78422,-6.91323],[107.7842,-6.91347],[107.784,-6.91379],[107.78365,-6.9141],[107.78304,-6.91421],[107.78306,-6.91449],[107.78351,-6.91489],[107.78377,-6.91493],[107.78441,-6.91472],[107.78447,-6.91555],[107.78407,-6.91675],[107.78416,-6.91694],[107.78454,-6.91715],[107.78463,-6.9179],[107.78478,-6.91799],[107.78499,-6.91792],[107.78537,-6.91754],[107.78591,-6.91743],[107.78604,-6.91751],[107.78603,-6.9177],[107.78569,-6.91811],[107.78575,-6.91843],[107.78533,-6.91927],[107.78534,-6.91948],[107.78608,-6.92005],[107.78629,-6.92053],[107.78635,-6.92109],[107.7862,-6.92117],[107.78559,-6.92096],[107.78572,-6.92162],[107.78598,-6.92195],[107.78648,-6.92176],[107.78707,-6.92201],[107.78722,-6.92198],[107.78713,-6.92184],[107.78726,-6.92166],[107.78756,-6.92145],[107.78776,-6.92146],[107.78839,-6.92227],[107.78885,-6.92225],[107.78999,-6.92104],[107.79026,-6.92089],[107.79039,-6.92118],[107.79108,-6.92161],[107.79115,-6.92207],[107.7915,-6.92205],[107.79225,-6.92264],[107.79314,-6.92257],[107.79324,-6.92305],[107.79375,-6.92359],[107.79397,-6.92371],[107.7946,-6.92353],[107.79554,-6.92376],[107.79868,-6.92613],[107.79935,-6.92695],[107.79998,-6.92734],[107.80029,-6.92767],[107.80057,-6.92843],[107.80134,-6.9297],[107.80159,-6.9299],[107.80162,-6.9302],[107.80196,-6.93084],[107.80204,-6.93176],[107.80235,-6.93195],[107.80312,-6.93434],[107.80304,-6.93592],[107.80201,-6.93768],[107.80158,-6.93814],[107.80152,-6.93856],[107.80163,-6.94053],[107.80265,-6.94361],[107.80281,-6.94456],[107.80263,-6.94526],[107.80233,-6.94588],[107.80155,-6.94678],[107.79937,-6.94891],[107.79864,-6.94972],[107.79852,-6.95009],[107.79837,-6.95008],[107.79794,-6.95068],[107.79779,-6.9516],[107.7978,-6.95318],[107.79726,-6.95349],[107.79658,-6.95323],[107.79647,-6.95345],[107.79645,-6.95552],[107.7967,-6.95588],[107.79673,-6.95631],[107.79654,-6.95952],[107.7966,-6.96016],[107.79678,-6.96055],[107.7966,-6.96073],[107.79537,-6.96063],[107.79496,-6.96142],[107.79412,-6.96147],[107.79332,-6.9613],[107.79302,-6.96145],[107.79166,-6.96109],[107.79147,-6.9612],[107.79133,-6.96175],[107.78264,-6.95888],[107.78267,-6.95867],[107.78211,-6.95848],[107.78239,-6.95677],[107.78163,-6.95666],[107.7816,-6.95629],[107.78113,-6.95621],[107.7811,-6.95579],[107.78136,-6.95512],[107.77949,-6.95487],[107.77942,-6.95518],[107.77851,-6.95506],[107.77809,-6.95718],[107.77663,-6.9567],[107.77659,-6.95686],[107.77399,-6.95603],[107.77383,-6.9577],[107.77359,-6.95832],[107.77445,-6.95845],[107.77419,-6.95949],[107.77169,-6.95913],[107.77166,-6.95892],[107.77146,-6.95879],[107.77088,-6.95865],[107.7709,-6.95852],[107.76897,-6.95743],[107.76966,-6.95617],[107.76989,-6.95553],[107.77018,-6.95517],[107.77063,-6.95496],[107.76667,-6.95367],[107.76488,-6.95221],[107.76478,-6.95265],[107.76408,-6.95291],[107.76424,-6.9533],[107.76427,-6.9539],[107.76499,-6.95401],[107.76481,-6.95495],[107.76384,-6.95497],[107.76374,-6.95599],[107.76298,-6.95633],[107.76222,-6.95616],[107.76192,-6.95355],[107.76151,-6.95332],[107.75992,-6.95276],[107.75913,-6.95488],[107.7587,-6.95492],[107.75847,-6.95543],[107.7577,-6.9556],[107.7569,-6.9556],[107.75693,-6.95535],[107.75658,-6.9556],[107.75522,-6.95604],[107.75476,-6.95444],[107.75421,-6.95381],[107.75366,-6.9526],[107.75376,-6.95173],[107.75405,-6.95133],[107.75391,-6.95116],[107.75411,-6.95081],[107.75482,-6.95028],[107.75525,-6.9494],[107.75545,-6.94937],[107.7556,-6.94919],[107.75593,-6.94854],[107.75605,-6.94791],[107.75621,-6.94782],[107.75653,-6.94715],[107.75684,-6.94718],[107.75716,-6.94707],[107.75754,-6.94628],[107.75784,-6.94619],[107.75898,-6.94392],[107.75885,-6.94373]]]}}]}'''
if os.environ.get('VERCEL'):
    initialize()
# endregion
