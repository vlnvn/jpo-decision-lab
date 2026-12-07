from statistics import correlation, StatisticsError
from itertools import groupby
from server.fuzzy_ahp.weights import GROUP_SIZES, ModelError, normalized
from server.topsis.ranking import topsis
def sensitivity(matrix, weights, directions, fraction=.10, group_sizes=GROUP_SIZES, baseline=None):
    base={r['candidate_index'] for r in (baseline if baseline is not None else topsis(matrix,weights,directions))['ranked'] if r['rank']==1}
    scenarios=[];groups=[g for g,n in enumerate(group_sizes) for _ in range(n)]
    for g in range(len(group_sizes)):
        for factor in (1-fraction,1+fraction):
            # Ubah bobot seluruh subkriteria dalam satu kelompok sebesar faktor relatif, lalu normalisasi ulang. Data tetap.
            altered=normalized([v*(factor if groups[j]==g else 1) for j,v in enumerate(weights)])
            rank=topsis(matrix,altered,directions)['ranked']
            scenarios.append({'group':g,'factor':factor,'leader_changed':{r['candidate_index'] for r in rank if r['rank']==1}!=base,
                              'leader_index':rank[0]['candidate_index'],'leader_indices':[r['candidate_index'] for r in rank if r['rank']==1],'order':[r['candidate_index'] for r in rank]})
    return scenarios
def leave_one_out(matrix, weights, directions, baseline=None):
    """Rank-reversal check (paper IV.D): drop each alternative, re-run TOPSIS on the rest
    and report pairs of remaining alternatives whose relative order flips."""
    if len(matrix)<3:return []
    full=(baseline if baseline is not None else topsis(matrix,weights,directions))['ranked']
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
    # Ranking seri mendapat rata-rata posisi yang ditempati.
    result, start = {}, 1
    for _, tied in groupby(sorted(ranks, key=ranks.get), key=ranks.get):
        keys = list(tied)
        result.update(dict.fromkeys(keys, start + (len(keys)-1)/2))
        start += len(keys)
    return result
def spearman(rank_a, rank_b):
    if set(rank_a)!=set(rank_b) or len(rank_a)<2:return None
    # Spearman = Pearson atas midrank; correlation menangani rumus Pearson.
    a,b=average_ranks(rank_a),average_ranks(rank_b)
    try:
        return max(-1., min(1., correlation(list(a.values()), [b[k] for k in a])))
    except StatisticsError:
        return None  # Ranking konstan: korelasi tidak terdefinisi.
