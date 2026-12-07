import math
from statistics import geometric_mean
from itertools import combinations
# RI (Random Index) dipakai untuk menghitung CR; tabel ini membatasi ukuran matriks sampai 9.
RI={1:0,2:0,3:.58,4:.9,5:1.12,6:1.24,7:1.32,8:1.41,9:1.45}
GROUP_SIZES=[4,2,2,3,3]
LEVELS=['main','local0','local1','local2','local3','local4']
LEVEL_NAMES={'main':'Lima kelompok kriteria','local0':'Keselamatan','local1':'Kebutuhan pejalan kaki',
             'local2':'Aksesibilitas','local3':'Kelayakan teknis','local4':'Ekonomi'}
CR_LIMIT=0.10
class ModelError(ValueError): pass
def pairs(n):
    return list(combinations(range(n), 2))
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
    return geometric_mean(values)  # Rata-rata geometrik, dihitung via standard library.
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
    # AIJ: agregasi komponen TFN antar pakar; Buckley: geometric mean per baris.
    aggregated = [[tuple(map(geo, zip(*cell))) for cell in zip(*rows)] for rows in zip(*matrices)]
    row_means = [tuple(map(geo, zip(*row))) for row in aggregated]
    # Invers jumlah TFN membalik urutan lower/upper sebelum pembagian komponen.
    inverse_denominator = tuple(map(sum, zip(*row_means)))[::-1]
    fuzzy_weights = [tuple(a/b for a,b in zip(row,inverse_denominator)) for row in row_means]
    # Centroid (l+m+u)/3 mengubah TFN menjadi angka crisp; normalisasi akhir diperlukan.
    return normalized([sum(t)/3 for t in fuzzy_weights]), fuzzy_weights
def calculate_weights(experts,group_sizes=GROUP_SIZES):
    if not experts:raise ModelError('Belum ada penilai. Tambahkan minimal satu penilai di Penilaian pakar.')
    gaps=[]
    for expert in experts:
        for level in LEVELS:
            required = pairs(level_size(level,group_sizes))
            filled = sum(pair in expert['judgments'].get(level,{}) for pair in required)
            if filled != len(required):gaps.append(f"{expert['name']} · {LEVEL_NAMES[level]} ({filled}/{len(required)})")
    if gaps:raise ModelError('Matriks perbandingan belum lengkap: '+'; '.join(gaps))
    group_weights, diagnostics, crisp_group_weights, fuzzy_triangles = [], [], [], []
    for level,n in zip(LEVELS,[len(group_sizes),*group_sizes]):
        matrices=[];crisp_matrices=[]
        for expert in experts:
            fm = judgment_matrix(n,expert['judgments'][level],True)
            cm = [[cell[1] for cell in row] for row in fm]
            diag=consistency(cm)
            diagnostics.append({'expert':expert['name'],'level':level,'cr':diag['cr']})
            if diag['cr']>CR_LIMIT+1e-12:
                raise ModelError(f"Penilaian tidak konsisten: {expert['name']} · {LEVEL_NAMES[level]}, CR={diag['cr']:.3f} (batas 0,10). Tinjau ulang perbandingan pada matriks ini.")
            matrices.append(fm)
            crisp_matrices.append(cm)
        weights,triangles=fuzzy_level_weights(matrices)
        group_weights.append(weights);fuzzy_triangles.append(triangles)
        crisp_avg = [list(map(geo, zip(*rows))) for rows in zip(*crisp_matrices)]
        crisp_group_weights.append(crisp_weights(crisp_avg))
    # Bobot global subkriteria = bobot kelompok induk x bobot lokal; urutannya harus sama dengan kolom matriks TOPSIS.
    def global_weights(levels):
        return normalized([parent*local for parent,group in zip(levels[0],levels[1:]) for local in group])
    return {'weights':global_weights(group_weights),'group_weights':group_weights[0],'local_weights':group_weights[1:],
            'fuzzy_group_weights':[list(t) for t in fuzzy_triangles[0]],
            'crisp_weights':global_weights(crisp_group_weights),'crisp_group_weights':crisp_group_weights[0],'diagnostics':diagnostics}
