"""Local, explainable calibration; no empirical population data is bundled."""
import csv, io, math
PROFILES={'general':('미분류 / 기타',1.0),'engineering':('공학',1.10),'computing':('컴퓨터·정보',1.10),'math':('수학·통계',1.20),'science':('자연과학',1.15),'medicine':('의약·보건',1.15),'humanities':('인문·어문',1.0),'social':('사회·법',1.05),'business':('경영·경제',1.0),'arts':('예술·체육',1.0),'education':('교육',1.0)}
FIELDS=['profile','baseline_minutes','actual_minutes','understanding_before','understanding_after']
def infer_profile(name):
    name=''.join(name.casefold().split())
    groups=[
        ('computing',('소프트웨어','프로그래밍','컴퓨터','알고리즘','블록체인','데이터베이스','인공지능','운영체제','정보보안','자료구조','computer','software','programming','algorithm','database','cybersecurity')),
        ('education',('교육학','교육과정','교육심리','교수법','pedagogy','education')),
        ('medicine',('의학','간호','약학','해부','생리학','보건','병리','medicine','nursing','anatomy','pharmacy')),
        ('engineering',('반도체','전자','전기공학','기계','건축','토목','재료공학','열역학','회로','engineering','semiconductor','circuit')),
        ('math',('선형대수','미적분','확률','통계','수학','linearalgebra','calculus','statistics','mathematics')),
        ('science',('물리','화학','생물','천문','지구과학','physics','chemistry','biology','astronomy')),
        ('business',('경영','경제','회계','재무','마케팅','business','economics','accounting','marketing')),
        ('social',('사회학','정치','법학','민법','형법','행정','심리학','sociology','politics','psychology','law')),
        ('humanities',('철학','문학','역사','언어','영어','국어','인문','philosophy','literature','history','linguistics','english')),
        ('arts',('미술','음악','체육','디자인','볼링','예술','music','design','sport','fineart')),
    ]
    for key,words in groups:
        if any(w in name for w in words):return key
    return 'general'

def parse_records(text):
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not reader.fieldnames or set(reader.fieldnames)!=set(FIELDS): raise ValueError('학습 데이터 CSV 열 형식이 일치하지 않습니다.')
    rows=[]
    for r in reader:
        if len(rows)>=10000: raise ValueError('최대 10,000행까지 지원합니다.')
        if r['profile'] not in PROFILES: raise ValueError('알 수 없는 학문 분야입니다.')
        row={'profile':r['profile']}
        for k in FIELDS[1:]:
            v=int(r[k]); lo,hi=(1,5) if k.startswith('understanding') else (1,1440)
            if not lo<=v<=hi: raise ValueError('학습 데이터 값이 허용 범위를 벗어났습니다.')
            row[k]=v
        rows.append(row)
    if not rows: raise ValueError('CSV에 학습 기록이 없습니다. 빈 양식 대신 예시 CSV 또는 실제 기록을 선택하세요.')
    return rows

def calibration(state, subject):
    profile=subject.get('profile','general'); prior=PROFILES.get(profile,PROFILES['general'])[1]
    all_rows=state.get('population',[]); group=[r for r in all_rows if r['profile']==profile]
    # Shrink sparse groups towards a declared heuristic prior, not invented observations.
    def ratio(r): return max(.4,min(3,r['actual_minutes']/r['baseline_minutes']))
    global_mean=(sum(map(ratio,all_rows))+20*prior)/(len(all_rows)+20)
    group_mean=(sum(map(ratio,group))+20*global_mean)/(len(group)+20)
    personal=[r for r in state.get('logs',[]) if r.get('subject_id')==subject['id'] and r.get('kind')=='study' and r.get('baseline_minutes',0)>0 and r.get('completed') and not r.get('fragment')]
    n=len(personal); w=n/(n+20)
    personal_mean=sum(max(.4,min(3,r['actual']/r['baseline_minutes'])) for r in personal)/n if n else group_mean
    return {'profile':profile,'prior':prior,'group_count':len(group),'population_count':len(all_rows),'group_factor':round(group_mean,3),'personal_count':n,'personal_weight':round(w,3),'factor':round((1-w)*group_mean+w*personal_mean,3)}

def marginal_segments(amount, importance, understanding):
    """Concave piecewise-linear utility; normalized coverage bands, no grade prediction."""
    return [(amount*(i+1)//4-amount*i//4, importance*100+(6-understanding)*8+ (3-i)*35) for i in range(4) if amount*(i+1)//4>amount*i//4]
