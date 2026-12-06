from app import empty, demo
from adaptive import calibration, parse_records, marginal_segments
from engine import schedule, build_tasks
from itertools import product

def test_calibration_and_csv():
    s=empty();sub={'id':'x','profile':'math'}
    assert calibration(s,sub)['factor']==1.2
    s['population']=parse_records('profile,baseline_minutes,actual_minutes,understanding_before,understanding_after\nmath,30,60,2,4\n')
    assert calibration(s,sub)['factor']>1.2
    s['logs']=[dict(subject_id='x',kind='study',baseline_minutes=30,actual=90,completed=True)]*20
    c=calibration(s,sub);assert c['personal_weight']==.5 and c['factor']>c['group_factor']

def test_invalid_csv():
    import pytest
    with pytest.raises(ValueError):parse_records('profile,baseline_minutes,actual_minutes,understanding_before,understanding_after\nmath,0,60,2,4\n')

def test_marginal_utility():
    seg=marginal_segments(101,3,2);assert sum(x[0] for x in seg)==101
    assert all(a[1]>b[1] for a,b in zip(seg,seg[1:]))

def subject(id,under=3):
    return dict(id=id,name=id,deadline='2026-12-05',importance=3,understanding=under,profile='general',documents=[dict(id='d',name='x',pages=[dict(page=i,minutes=5,difficulty=50) for i in range(1,9)])])

def test_spacing_preserves_coverage():
    s=empty();s['subjects']=[subject('x')];s['daily_minutes']=120
    p=schedule(s,'2026-12-01');assert p['required']==p['scheduled']
    study=[d['date'] for d in p['days'] if any(b['kind']=='study' for b in d['blocks'])]
    review=[d['date'] for d in p['days'] if any(b['kind']=='review' for b in d['blocks'])]
    assert min(review)>max(study)
    assert all(sum(b['minutes'] for b in d['blocks'])<=d['capacity'] for d in p['days'])

def test_adaptive_flow_utility_optimum():
    s=empty();s['subjects']=[subject('a',2),subject('b',4)];s['daily_minutes']=20
    for sub in s['subjects']:sub['deadline']='2026-12-01'
    ts=build_tasks(s);amount={k:sum(t['minutes'] for t in ts if t['subject_id']==k) for k in ('a','b')}
    def utility(k,n):
        total=0
        for cap,val in marginal_segments(amount[k],3,2 if k=='a' else 4):
            m=min(n,cap);total+=m*val;n-=m
        return total
    p=schedule(s,'2026-12-01');a=sum(b['minutes'] for b in p['days'][0]['blocks'] if b['subject_id']=='a');b=20-a
    assert utility('a',a)+utility('b',b)==max(utility('a',i)+utility('b',20-i) for i in range(21))

def test_demo_and_legacy():
    s=demo();p=schedule(s);assert p['scheduled']>0
    s['adaptive']=False;assert schedule(s)['scheduled']>0

def test_v31_sample_changes_plan():
    from pathlib import Path
    from adaptive import infer_profile
    s=demo(); before=schedule(s)['required']
    assert [infer_profile(x['name']) for x in s['subjects']]==['math','computing','science']
    s['population']=parse_records(Path('examples/synthetic_learning_data.csv').read_text())
    assert len(s['population'])==330
    assert all(calibration(s,x)['group_count']==30 for x in s['subjects'])
    assert schedule(s)['required']!=before

def test_empty_template_rejected():
    import pytest
    from adaptive import FIELDS
    with pytest.raises(ValueError,match='학습 기록이 없습니다'):parse_records(','.join(FIELDS)+'\n')


def test_legacy_saved_mode_migrates(monkeypatch, tmp_path):
    import app, json
    s=demo(); s['adaptive']=False
    f=tmp_path/'state.json'; f.write_text(json.dumps(s), encoding='utf-8')
    monkeypatch.setattr(app, 'DATA', f)
    loaded=app.load()
    assert loaded['adaptive'] is True
    assert loaded['subjects']==s['subjects'] or len(loaded['subjects'])==len(s['subjects'])
    assert schedule(loaded)['required']==schedule(dict(s,adaptive=True))['required']
