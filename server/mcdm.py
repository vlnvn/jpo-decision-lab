"""Deterministic two-stage Fuzzy AHP / TOPSIS.

Buckley fuzzy geometric mean, centroid defuzzification and Saaty CR are
IMPLEMENTATION choices; the manuscript does not uniquely prescribe them.
"""
from __future__ import annotations
import math

# RI (Random Index) dipakai untuk menghitung CR; tabel ini membatasi ukuran matriks sampai 9.
RI={1:0,2:0,3:.58,4:.9,5:1.12,6:1.24,7:1.32,8:1.41,9:1.45}
# Ukuran bawaan mengikuti Tabel II. Pada runtime, API mengirim ukuran kelompok aktif.
GROUP_SIZES=[4,2,2,3,3]
LEVELS=['main','local0','local1','local2','local3','local4']
LEVEL_NAMES={'main':'Lima kelompok kriteria','local0':'Keselamatan','local1':'Kebutuhan pejalan kaki',
             'local2':'Aksesibilitas','local3':'Kelayakan teknis','local4':'Ekonomi'}
CR_LIMIT=0.10

class ModelError(ValueError): pass

# Simpan segitiga atas saja: n(n-1)/2 perbandingan independen. Diagonal dan kebalikannya dibentuk kembali.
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

# Normalisasi membuat jumlah bobot = 1 agar kontribusi antarkriteria dapat dibandingkan.
def normalized(weights):
    total=sum(weights)
    if total<=0 or not math.isfinite(total):raise ModelError('Jumlah bobot tidak valid')
    return [v/total for v in weights]

def crisp_weights(matrix):
    return normalized([geo(row) for row in matrix])

def consistency(matrix):
    # CR menggunakan aproksimasi lambda_max dari bobot geometric mean, bukan solver eigenvalue penuh.
    n=len(matrix);w=crisp_weights(matrix)
    # Matriks resiprokal 1x1 atau 2x2 konsisten secara konstruksi; RI = 0 sehingga pembagian dihindari.
    if n<3:return {'cr':0.,'ci':0.,'lambda_max':float(n)}
    lam=sum(sum(a*wj for a,wj in zip(row,w))/wi for row,wi in zip(matrix,w))/n
    # CI = (lambda_max - n)/(n - 1); CR = CI/RI. Clamp nol meredam galat floating-point.
    ci=max(0.,(lam-n)/(n-1))
    return {'cr':ci/RI[n],'ci':ci,'lambda_max':lam}

def level_status(values, level, group_sizes=GROUP_SIZES):
    """Completeness and (when complete) crisp CR of one expert's matrix."""
    n=level_size(level,group_sizes);total=len(pairs(n))
    filled=sum(1 for p in pairs(n) if p in values)
    status={'level':level,'filled':filled,'total':total,'complete':filled==total,'cr':None,'consistent':None}
    # CR baru bermakna setelah seluruh perbandingan tersedia; None berarti belum bisa dinilai.
    if filled==total:
        cr=consistency(judgment_matrix(n,values,False))['cr']
        status.update(cr=cr,consistent=cr<=CR_LIMIT+1e-12)
    return status

def fuzzy_level_weights(matrices):
    """Buckley: aggregate experts by geometric mean, fuzzy row geometric mean, centroid."""
    n=len(matrices[0])
    # Agregasi judgment beberapa pakar per komponen TFN dengan geometric mean (AIJ), bukan rata-rata skor akhir.
    avg=[[[geo([m[i][j][k] for m in matrices]) for k in range(3)] for j in range(n)] for i in range(n)]
    # Buckley: r_i adalah geometric mean setiap baris fuzzy; jumlah r_i dihitung per komponen.
    g=[[geo([t[k] for t in row]) for k in range(3)] for row in avg]
    sums=[sum(t[k] for t in g) for k in range(3)]
    # Perkalian dengan invers fuzzy dari jumlah seluruh r_i: (l/sum_u, m/sum_m, u/sum_l).
    triangles=[(t[0]/sums[2],t[1]/sums[1],t[2]/sums[0]) for t in g]
    # Centroid (l+m+u)/3 mengubah TFN menjadi angka crisp; normalisasi akhir diperlukan.
    return normalized([sum(t)/3 for t in triangles]),triangles

def calculate_weights(experts,group_sizes=GROUP_SIZES):
    if not experts:raise ModelError('Belum ada penilai. Tambahkan minimal satu penilai di Penilaian pakar.')
    # Report every incomplete matrix at once, so the user knows exactly what to fill.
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
        # Pembanding AHP menggunakan judgment yang sama pada skala crisp, sehingga perbedaan berasal dari metode pembobotan.
        crisp_avg=[[geo([m[i][j] for m in crisp_matrices]) for j in range(n)] for i in range(n)]
        crisp_group_weights.append(crisp_weights(crisp_avg))
    # Bobot global subkriteria = bobot kelompok induk x bobot lokal; urutannya harus sama dengan kolom matriks TOPSIS.
    global_weights=normalized([group_weights[0][g]*w for g in range(len(group_sizes)) for w in group_weights[g+1]])
    crisp_global=normalized([crisp_group_weights[0][g]*w for g in range(len(group_sizes)) for w in crisp_group_weights[g+1]])
    return {'weights':global_weights,'group_weights':group_weights[0],'local_weights':group_weights[1:],
            'fuzzy_group_weights':[list(t) for t in fuzzy_triangles[0]],
            'crisp_weights':crisp_global,'crisp_group_weights':crisp_group_weights[0],'diagnostics':diagnostics}

def topsis(matrix, weights, directions):
    m=len(matrix);n=len(weights)
    if m<2 or any(len(row)!=n for row in matrix) or len(directions)!=n:raise ModelError('Bentuk matriks keputusan TOPSIS tidak valid')
    if any(not isinstance(x,(int,float)) or not math.isfinite(x) or x<0 for row in matrix for x in row):raise ModelError('Nilai matriks keputusan tidak valid')
    if any(not math.isfinite(x) or x<0 for x in weights) or abs(sum(weights)-1)>1e-8:raise ModelError('Bobot TOPSIS tidak valid')
    # Normalisasi vektor per kolom menghilangkan pengaruh satuan. hypot lebih stabil daripada sqrt(sum(x**2)).
    norms=[math.hypot(*(row[j] for row in matrix)) for j in range(n)]
    if any(not math.isfinite(x) for x in norms):raise ModelError('Norma kolom melebihi kapasitas numerik; periksa skala satuan')
    # Kolom seluruhnya nol tidak membedakan alternatif dan diberi kontribusi nol, bukan dibagi nol.
    weighted=[[0. if norms[j]==0 else (row[j]/norms[j])*weights[j] for j in range(n)] for row in matrix]
    # Solusi ideal positif/negatif dibentuk dari arah prioritas: Benefit maksimum, Cost minimum (dan sebaliknya).
    plus=[];minus=[]
    for j in range(n):
        vals=[row[j] for row in weighted]
        if directions[j] not in ('Benefit','Cost'):raise ModelError('Arah kriteria tidak valid')
        plus.append(max(vals) if directions[j]=='Benefit' else min(vals))
        minus.append(min(vals) if directions[j]=='Benefit' else max(vals))
    out=[]
    for i,row in enumerate(weighted):
        # D+ dan D- adalah jarak Euclidean ke solusi ideal. C* = D-/(D+ + D-), bukan probabilitas kecelakaan.
        dp=math.dist(row,plus);dm=math.dist(row,minus)
        # Jika kedua ideal berimpit, tidak ada dasar membedakan alternatif; jangan memaksakan skor/ranking.
        if dp+dm==0:raise ModelError('Semua alternatif identik (equal); peringkat tidak terdefinisi (undefined)')
        out.append({'candidate_index':i,'score':dm/(dp+dm),'d_plus':dp,'d_minus':dm})
    out.sort(key=lambda a:(-a['score'],a['candidate_index']))
    # Competition ranking (1,1,3) untuk skor dalam toleransi 1e-10 dari awal kelompok; indeks hanya tie-break tampilan.
    group_start=0
    for idx,r in enumerate(out):
        if abs(out[group_start]['score']-r['score'])>1e-10:group_start=idx
        r['rank']=group_start+1
    return {'ranked':out,'ideal_positive':plus,'ideal_negative':minus,'norms':norms,'zero_norm_columns':[j for j,x in enumerate(norms) if not x]}

def sensitivity(matrix, weights, directions, fraction=.10, group_sizes=GROUP_SIZES):
    # Bandingkan himpunan seluruh pemimpin, bukan kandidat pertama saja, agar ranking seri tidak salah dianggap berubah.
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
        # Indeks TOPSIS hasil subset bersifat lokal; kembalikan ke indeks kandidat awal sebelum memeriksa pembalikan.
        order=[keep[r['candidate_index']] for r in sub]
        ranks={keep[r['candidate_index']]:r['rank'] for r in sub}
        # Pembalikan hanya dihitung jika urutan ketat dua kandidat berubah arah; ikatan bukan pembalikan.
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
    """Pearson correlation of midranks; undefined for a constant ranking."""
    if set(rank_a)!=set(rank_b) or len(rank_a)<2:return None
    # Spearman adalah Pearson atas midrank. Rumus 1-6*sum(d^2)/(n*(n^2-1)) tidak tepat secara umum jika ada ties.
    a,b=average_ranks(rank_a),average_ranks(rank_b)
    n=len(a)
    mean=(n+1)/2
    x=[a[k]-mean for k in a];y=[b[k]-mean for k in a]
    denom=math.sqrt(sum(v*v for v in x)*sum(v*v for v in y))
    # Jika seluruh rank sama, varians nol dan korelasi tidak terdefinisi. Jangan mengembalikan 0 seolah valid.
    if denom==0:return None
    return max(-1.,min(1.,sum(u*v for u,v in zip(x,y))/denom))
