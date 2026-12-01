"""Explainable document workload estimation and deadline-aware scheduling."""
import re, math
from datetime import date, timedelta
from collections import defaultdict
from io import BytesIO


def analyze_pdf(data, filename):
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise ValueError('암호화된 PDF는 지원하지 않습니다.')
    if len(reader.pages) > 500:
        raise ValueError('파일당 최대 500페이지까지 지원합니다.')
    pages=[]
    for i,p in enumerate(reader.pages,1):
        text=p.extract_text() or ''
        words=re.findall(r'[\w가-힣]+',text)
        chars=len(re.sub(r'\s','',text))
        math_count=len(re.findall(r'[∑∫√∂∆∇≤≥≠±∞λμσπθ]|\b\w+\s*=\s*\w+|\b\d+\s*[+*/^]\s*\d+',text))
        code=len(re.findall(r'\b(?:def|class|return|import|while|for|if|public|SELECT)\b',text))
        exercise=len(re.findall(r'연습문제|예제|증명|정리\s*\d|exercise|example|prove|theorem',text,re.I))
        long_words=sum(len(w)>=9 for w in words)
        features={'density':min(chars/1000,1),'formula':min(math_count/12,1),'code':min(code/12,1),'exercise':min(exercise/4,1),'terms':min(long_words/max(len(words),1)*4,1)}
        score=round(100*(.25*features['density']+.30*features['formula']+.15*features['code']+.15*features['exercise']+.15*features['terms']))
        unknown=chars<25
        if unknown: score=50
        minutes=round(max(2, min(15, 2+chars/350+score/22))) if not unknown else 5
        title=next((s.strip()[:90] for s in text.splitlines() if len(s.strip())>3),f'페이지 {i}')
        pages.append({'page':i,'title':title,'chars':chars,'difficulty':score,'minutes':minutes,'unknown':unknown,'features':features})
    return {'name':filename,'pages':pages,'count':len(pages),'difficulty':round(sum(p['difficulty'] for p in pages)/max(1,len(pages))), 'unknown':sum(p['unknown'] for p in pages)}


def estimate(page, understanding, pace=1, difficulty_override=None):
    d=page['difficulty'] if difficulty_override is None else difficulty_override
    base=page['minutes']+(d-page['difficulty'])/22
    return max(1,round(base*(1.45-.15*understanding)*pace))


def build_tasks(state):
    tasks=[]
    for s in state.get('subjects',[]):
        pace=1
        history=[x for x in state.get('logs',[]) if x.get('subject_id')==s['id'] and x.get('actual',0)>0 and x.get('planned',0)>0]
        if history:
            ratio=sum(x['actual'] for x in history)/sum(x['planned'] for x in history)
            pace=max(.6,min(2.5,.5+.5*ratio))
        for doc in s.get('documents',[]):
            pages=doc['pages']; batch=[]; total=0; raw_total=0
            def flush():
                if not batch:return
                first,last=batch[0]['page'],batch[-1]['page']
                tasks.append({'id':f"{s['id']}:{doc['id']}:{first}-{last}",'subject_id':s['id'],'name':s['name'],'label':f"{doc['name']} · p.{first}–{last}",'minutes':total,'deadline':s['deadline'],'importance':s['importance'],'kind':'study','pages':len(batch)})
            for p in pages:
                m=estimate(p,s['understanding'],pace,s.get('difficulty_override'))
                if batch and raw_total+p['minutes']>35:flush();batch=[];total=0;raw_total=0
                batch.append(p);total+=m;raw_total+=p['minutes']
            flush()
        study=sum(t['minutes'] for t in tasks if t['subject_id']==s['id'])
        review=max(15,round(sum(p['minutes'] for doc in s.get('documents',[]) for p in doc['pages'])*.2)) if study else int(s.get('manual_minutes',60))
        for j in range(math.ceil(review/30)):
            tasks.append({'id':f"{s['id']}:review:{j}",'subject_id':s['id'],'name':s['name'],'label':'복습 / 문제 풀이','minutes':min(30,review-j*30),'deadline':s['deadline'],'importance':s['importance'],'kind':'review','pages':0})
    for a in state.get('assignments',[]):
        for j in range(math.ceil(a['minutes']/30)):
            tasks.append({'id':f"{a['id']}:assignment:{j}",'subject_id':a['id'],'name':a['name'],'label':f'과제 수행 · {j+1}단계','minutes':min(30,a['minutes']-j*30),'deadline':a['deadline'],'importance':a['importance'],'kind':'assignment','pages':0})
    return tasks


def schedule(state, today=None):
    today=today or date.today().isoformat(); start=date.fromisoformat(today)
    completed={x['task_id'] for x in state.get('logs',[]) if x.get('completed')}
    tasks=[t for t in build_tasks(state) if t['id'] not in completed]
    for t in tasks:
        progress=sum(x.get('planned',0) for x in state.get('logs',[]) if x.get('task_id')==t['id'])
        t['minutes']=max(0,t['minutes']-progress)
    tasks=[t for t in tasks if t['minutes']>0]
    # Completed IDs are stable across pace changes only when document grouping remains fixed;
    # grouping is based on raw workload in build_tasks (see tests).
    end=max([start]+[date.fromisoformat(t['deadline']) for t in tasks]); end=min(end,start+timedelta(days=365))
    days=[]; d=start
    while d<=end:
        ds=d.isoformat(); cap=int(state.get('overrides',{}).get(ds,state.get('daily_minutes',180)))
        used=sum(x.get('actual',0) for x in state.get('logs',[]) if x.get('date')==ds)
        days.append({'date':ds,'capacity':cap,'used':used,'remaining':max(0,cap-used),'blocks':[]});d+=timedelta(days=1)
    pending=[dict(t,remaining=t['minutes']) for t in tasks]
    # Earliest deadline first, then importance; within a subject preserve source order.
    pending.sort(key=lambda t:(t['deadline'],-t['importance'],t['kind']=='review'))
    for day in days:
        for t in pending:
            if day['remaining']<=0:break
            if t['remaining']<=0 or day['date']>t['deadline']:continue
            m=min(day['remaining'],t['remaining']); t['remaining']-=m;day['remaining']-=m
            day['blocks'].append(dict(t,minutes=m,part=t['remaining']>0))
    unplanned=[dict(t,minutes=t['remaining']) for t in pending if t['remaining']]
    return {'days':days,'unplanned':unplanned,'required':sum(t['minutes'] for t in tasks),'scheduled':sum(b['minutes'] for d in days for b in d['blocks']),'completed':len(completed),'tasks':tasks}
