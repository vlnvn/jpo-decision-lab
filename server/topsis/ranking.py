import math
import numpy as np
from server.fuzzy_ahp.weights import ModelError

def topsis(matrix, weights, directions):
    """Vector TOPSIS: normalization, weighted ideals, Euclidean distances and relative closeness."""
    m, n = len(matrix), len(weights)
    if m < 2 or any(len(row) != n for row in matrix) or len(directions) != n:
        raise ModelError('Bentuk matriks keputusan TOPSIS tidak valid')
    if any(not isinstance(x,(int,float)) or not math.isfinite(x) or x<0 for row in matrix for x in row):
        raise ModelError('Nilai matriks keputusan tidak valid')
    if any(not math.isfinite(x) or x<0 for x in weights) or abs(sum(weights)-1)>1e-8:
        raise ModelError('Bobot TOPSIS tidak valid')
    if any(d not in ('Benefit','Cost') for d in directions):
        raise ModelError('Arah kriteria tidak valid')
    data = np.asarray(matrix, dtype=float)
    # hypot avoids overflow/underflow; zero columns contribute zero to both ideals.
    norms = np.hypot.reduce(data, axis=0)
    if not np.isfinite(norms).all():raise ModelError('Norma kolom melebihi kapasitas numerik; periksa skala satuan')
    weighted = np.divide(data, norms, out=np.zeros_like(data), where=norms!=0) * weights
    benefit = np.array(directions) == 'Benefit'
    high, low = weighted.max(axis=0), weighted.min(axis=0)
    positive, negative = np.where(benefit,high,low), np.where(benefit,low,high)
    d_plus, d_minus = (np.hypot.reduce(weighted-ideal, axis=1) for ideal in (positive,negative))
    if np.any(d_plus+d_minus==0):raise ModelError('Semua alternatif identik (equal); peringkat tidak terdefinisi (undefined)')
    scores = d_minus/(d_plus+d_minus)
    # Stable index order is only a display tie-break; equal scores share a competition rank.
    order = np.argsort(-scores, kind='stable').tolist()
    ranked, anchor = [], 0
    for position, i in enumerate(order):
        if abs(scores[order[anchor]]-scores[i])>1e-10:anchor=position
        ranked.append(dict(candidate_index=i,score=float(scores[i]),d_plus=float(d_plus[i]),d_minus=float(d_minus[i]),rank=anchor+1))
    return dict(ranked=ranked,ideal_positive=positive.tolist(),ideal_negative=negative.tolist(),
                norms=norms.tolist(),zero_norm_columns=np.flatnonzero(norms==0).tolist())
