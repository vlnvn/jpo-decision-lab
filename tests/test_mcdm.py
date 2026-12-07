import math
import pytest
from server.fuzzy_ahp.weights import consistency,calculate_weights,ModelError,RI,LEVELS,GROUP_SIZES,pairs
from server.topsis.ranking import topsis
from server.topsis.robustness import sensitivity

def test_cr_consistent_reciprocal():
    base=[4.,2.,1.,1.,.5]
    matrix=[[a/b for b in base] for a in base]
    assert consistency(matrix)['cr']==pytest.approx(0,abs=1e-12)

def test_bad_cr_rejected():
    fake={lev:{} for lev in LEVELS}
    for lev,n in zip(LEVELS,[5,*GROUP_SIZES]):
        for i,j in pairs(n):fake[lev][(i,j)]=1
    fake['main'][(0,1)]=9
    fake['main'][(1,2)]=9
    fake['main'][(0,2)]=-9
    with pytest.raises(ModelError,match='tidak konsisten'):
        calculate_weights([{'name':'Reviewer test','judgments':fake}])

def test_topsis_benefit_cost_known_solution():
    # Two dimensions, point A best on both: x larger, cost smaller.
    r=topsis([[10,1],[1,10]],[.5,.5],['Benefit','Cost'])
    assert r['ranked'][0]['candidate_index']==0
    assert r['ranked'][0]['score']==pytest.approx(1.0)
    assert r['ranked'][1]['score']==pytest.approx(0.0)

def test_topsis_equal_candidates_undefined():
    with pytest.raises(ModelError,match='identical|equal|undefined'):
        topsis([[1,1],[1,1]],[.5,.5],['Benefit','Cost'])

def test_topsis_missing_rejected():
    with pytest.raises((ModelError,TypeError)):
        topsis([[1,None],[2,3]],[.5,.5],['Benefit','Cost'])

def test_sensitivity_deterministic():
    matrix=[[float((i+j)%6+1) for j in range(14)] for i in range(4)]
    weights=[1/14]*14
    out=sensitivity(matrix,weights,['Benefit' if j%2 else 'Cost' for j in range(14)])
    assert len(out)==10 and out[0]['group']==0 and out[-1]['group']==4


def test_tfn_upper_bound_is_triangular():
    # Saaty 9 must stay a triangle (8,9,9), consistent with docs/METHOD.md.
    from server.fuzzy_ahp.weights import tfn
    assert tfn(9)==(8.,9.,9.)
    assert tfn(-9)==pytest.approx((1/9,1/9,1/8))
    assert tfn(1)==(1.,1.,1.) and tfn(3)==(2.,3.,4.)

def test_buckley_two_by_two_hand_computed():
    # Intensity 3 -> TFN (2,3,4). Row geometric means: (sqrt2, sqrt3, 2) and (1/2, 1/sqrt3, 1/sqrt2).
    from server.fuzzy_ahp.weights import fuzzy_level_weights,judgment_matrix
    w,_=fuzzy_level_weights([judgment_matrix(2,{(0,1):3},True)])
    r0=(math.sqrt(2),math.sqrt(3),2.);r1=(.5,1/math.sqrt(3),1/math.sqrt(2))
    sl,sm,su=r0[0]+r1[0],r0[1]+r1[1],r0[2]+r1[2]
    c0=(r0[0]/su+r0[1]/sm+r0[2]/sl)/3;c1=(r1[0]/su+r1[1]/sm+r1[2]/sl)/3
    assert w==pytest.approx([c0/(c0+c1),c1/(c0+c1)])
    assert w[0]>w[1]

def test_equal_judgments_give_equal_weights():
    judg={lev:{p:1 for p in pairs(n)} for lev,n in zip(LEVELS,[5,*GROUP_SIZES])}
    out=calculate_weights([{'name':'Netral','judgments':judg}])
    assert out['group_weights']==pytest.approx([.2]*5)
    assert sum(out['weights'])==pytest.approx(1)
    # Equal group weights split equally among each group's subcriteria.
    assert out['weights'][0]==pytest.approx(.2/4) and out['weights'][4]==pytest.approx(.2/2)

def test_incomplete_matrix_names_expert_and_level():
    judg={lev:{} for lev in LEVELS}
    with pytest.raises(ModelError,match=r'Panel A · Keselamatan \(0/6\)'):
        calculate_weights([{'name':'Panel A','judgments':judg}])

def test_leave_one_out_shape():
    from server.topsis.robustness import leave_one_out
    out=leave_one_out([[10,1],[6,4],[5,5],[1,10]],[.5,.5],['Benefit','Cost'])
    assert len(out)==4 and all(len(x['order'])==3 for x in out)
    assert all(x['removed_index'] not in x['order'] for x in out)

def test_spearman_bounds():
    from server.topsis.robustness import spearman
    assert spearman({'a':1,'b':2,'c':3},{'a':1,'b':2,'c':3})==1
    assert spearman({'a':1,'b':2,'c':3},{'a':3,'b':2,'c':1})==-1
def test_ties_and_undefined_leave_one_out():
    from server.topsis.robustness import leave_one_out,spearman
    result=leave_one_out([[1],[1],[2]],[1],['Benefit'])
    assert result[2]['status']=='undefined'
    assert result[0]['reversals']==[]
    assert spearman({'a':1,'b':1,'c':3},{'a':1,'b':2,'c':3})==pytest.approx(math.sqrt(3)/2)
    assert spearman({'a':1,'b':1},{'a':1,'b':2}) is None

def test_weights_dynamic_group_sizes():
    sizes=[5,1,2,3,1]
    judg={lev:{p:1 for p in pairs(n)} for lev,n in zip(LEVELS,[5,*sizes])}
    result=calculate_weights([{'name':'Panel test','judgments':judg}],sizes)
    assert len(result['weights'])==sum(sizes)
    assert sum(result['weights'])==pytest.approx(1)
    assert result['local_weights'][1]==[1.]
    matrix=[[float(j+1) for j in range(sum(sizes))],[float(j+2) for j in range(sum(sizes))]]
    assert len(sensitivity(matrix,result['weights'],['Benefit']*sum(sizes),group_sizes=sizes))==10

def test_topsis_scale_stability_for_finite_norms():
    base=topsis([[1,2],[2,1]],[.5,.5],['Benefit','Cost'])['ranked']
    scaled=topsis([[1e200,2e-200],[2e200,1e-200]],[.5,.5],['Benefit','Cost'])['ranked']
    assert [x['score'] for x in scaled]==pytest.approx([x['score'] for x in base])


def test_shapely_boundary_includes_vertex_but_not_outside():
    from server.map.geometry import boundary, district_covers
    lng, lat = next(iter(boundary().exterior.coords))
    assert district_covers(lat, lng)
    assert not district_covers(0, 0)
    assert not district_covers(float('nan'), lng)


def test_reused_modal_weights_match_independent_crisp_aggregation():
    from server.fuzzy_ahp.weights import judgment_matrix, fuzzy_level_weights, crisp_weights, geo
    judgments = [{(0,1):3,(0,2):4,(1,2):2}, {(0,1):2,(0,2):5,(1,2):3}]
    fuzzy = [judgment_matrix(3,values,True) for values in judgments]
    _, triangles = fuzzy_level_weights(fuzzy)
    crisp = [judgment_matrix(3,values,False) for values in judgments]
    aggregate = [[geo([m[i][j] for m in crisp]) for j in range(3)] for i in range(3)]
    assert [t[1] for t in triangles] == pytest.approx(crisp_weights(aggregate))


def test_numpy_topsis_matches_scalar_reference_on_seeded_matrices():
    import random
    rng=random.Random(20261207)
    for m,n in [(2,2),(4,14),(9,45)]:
        matrix=[[rng.uniform(0,1000) for _ in range(n)] for _ in range(m)]
        weights=[1/n]*n
        directions=['Benefit' if j%2 else 'Cost' for j in range(n)]
        norms=[math.hypot(*col) for col in zip(*matrix)]
        weighted=[[v/norms[j]*weights[j] for j,v in enumerate(row)] for row in matrix]
        columns=list(zip(*weighted))
        positive=[(max if d=='Benefit' else min)(c) for c,d in zip(columns,directions)]
        negative=[(min if d=='Benefit' else max)(c) for c,d in zip(columns,directions)]
        scores=[math.dist(row,negative)/(math.dist(row,positive)+math.dist(row,negative)) for row in weighted]
        result=topsis(matrix,weights,directions)
        assert result['norms']==pytest.approx(norms)
        assert result['ideal_positive']==pytest.approx(positive)
        assert result['ideal_negative']==pytest.approx(negative)
        assert [r['candidate_index'] for r in result['ranked']]==sorted(range(m),key=lambda i:-scores[i])
        for row in result['ranked']:
            assert row['score']==pytest.approx(scores[row['candidate_index']],rel=1e-12,abs=1e-12)
