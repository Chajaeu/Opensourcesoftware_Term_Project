import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import analyze_pdf, estimate, schedule, build_tasks
from app import empty as new_empty
def empty():
    s=new_empty();s["adaptive"]=False;return s
from io import BytesIO
from pypdf import PdfWriter

def assignment(id, minutes, deadline='2026-12-02', importance=3):
    return dict(id=id,name=id,minutes=minutes,deadline=deadline,importance=importance)

def test_pdf_blank():
    w=PdfWriter();w.add_blank_page(width=200,height=200);f=BytesIO();w.write(f)
    d=analyze_pdf(f.getvalue(),'blank.pdf');assert d['count']==1 and d['unknown']==1

def test_deadline_and_capacity():
    s=empty();s['daily_minutes']=60;s['assignments']=[assignment('early',90,'2026-12-01'),assignment('later',90)]
    p=schedule(s,'2026-12-01');assert p['scheduled']==120 and p['required']==180
    assert all(sum(b['minutes'] for b in d['blocks'])<=60 for d in p['days'])
    assert all(d['date']<=b['deadline'] for d in p['days'] for b in d['blocks'])

def test_priority():
    s=empty();s['daily_minutes']=30;s['assignments']=[assignment('low',30,'2026-12-01',1),assignment('high',30,'2026-12-01',5)]
    p=schedule(s,'2026-12-01');assert p['days'][0]['blocks'][0]['name']=='high'

def test_override_and_past():
    s=empty();s['assignments']=[assignment('expired',30,'2026-11-30'),assignment('future',60)];s['overrides']={'2026-12-01':0}
    p=schedule(s,'2026-12-01');assert p['scheduled']==60 and p['unplanned'][0]['name']=='expired'

def test_log():
    s=empty();s['daily_minutes']=60;s['assignments']=[assignment('a',60)];p=schedule(s,'2026-12-01');b=p['days'][0]['blocks'][0];s['logs']=[dict(task_id=b['id'],subject_id='a',date='2026-12-01',planned=30,actual=40,completed=True)]
    p=schedule(s,'2026-12-01');assert p['required']==30 and p['days'][0]['used']==40 and p['scheduled']==30

def test_estimate():
    p={'difficulty':50,'minutes':5};assert estimate(p,1)>estimate(p,5);assert estimate(p,3,2)>estimate(p,3)

def test_stable_pages():
    s=empty();s['subjects']=[dict(id='s',name='subject',deadline='2026-12-03',importance=3,understanding=1,documents=[dict(id='d',name='x',pages=[dict(page=i,minutes=5,difficulty=50) for i in range(1,20)])])];a=[t['id'] for t in build_tasks(s)];s['subjects'][0]['understanding']=5;assert a==[t['id'] for t in build_tasks(s)]

def test_split_progress():
    s=empty();s['daily_minutes']=15;s['assignments']=[assignment('a',30)];b=schedule(s,'2026-12-01')['days'][0]['blocks'][0];assert b['part'];s['logs']=[dict(task_id=b['id'],subject_id='a',date='2026-12-01',planned=15,actual=15,completed=False)];p=schedule(s,'2026-12-01');assert p['required']==15 and p['scheduled']==15


def test_global_optimum_against_enumeration():
    from itertools import product
    s=empty();s['daily_minutes']=10
    s['assignments']=[assignment('a',12,'2026-12-01',2),assignment('b',15,'2026-12-02',5)]
    p=schedule(s,'2026-12-01')
    def objective(a,b,c):
        return (a+b+c,2*a+5*(b+c),-(50*c+30*(max(0,a+b-9)+max(0,c-9))))
    best=max(objective(a,b,c) for a,b,c in product(range(11),repeat=3) if a+b<=10 and b+c<=15)
    a=sum(b['minutes'] for b in p['days'][0]['blocks'] if b['name']=='a')
    b=sum(b['minutes'] for b in p['days'][0]['blocks'] if b['name']=='b')
    c=sum(b['minutes'] for b in p['days'][1]['blocks'] if b['name']=='b')
    assert objective(a,b,c)==best


def test_review_rate():
    from engine import review_rate
    assert review_rate(5,1,90)>=.30
    assert review_rate(4,2,20)>=.30
    assert review_rate(3,3,90)>review_rate(3,3,20)
    assert review_rate(1,5,20)==.15


def test_reserve_and_early_priority():
    s=empty();s['daily_minutes']=100
    s['assignments']=[assignment('high',90,'2026-12-03',5),assignment('low',90,'2026-12-03',1)]
    p=schedule(s,'2026-12-01');assert p['scheduled']==180
    assert sum(b['minutes'] for b in p['days'][0]['blocks'] if b['name']=='high')==90
    assert all(sum(b['minutes'] for b in d['blocks'])<=100 for d in p['days'])


def test_color_persistence():
    from app import ensure_colors
    s=empty();s['subjects']=[dict(id='a'),dict(id='b')];s['assignments']=[dict(id='c')]
    ensure_colors(s);colors=[x['color'] for x in s['subjects']+s['assignments']];assert len(set(colors))==3
    s['subjects'].pop(0);ensure_colors(s);assert s['subjects'][0]['color']==colors[1]
