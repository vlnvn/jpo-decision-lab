import math
from server.fuzzy_ahp.weights import ModelError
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
