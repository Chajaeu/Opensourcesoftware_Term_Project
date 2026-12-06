"""Explainable document workload estimation and deadline-aware scheduling."""
import re, math
from datetime import date, timedelta
from collections import defaultdict
from io import BytesIO
import networkx as nx
from adaptive import calibration, marginal_segments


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


def review_rate(importance, understanding, difficulty):
    """Explainable heuristic: 15–35%, high priority + weak understanding >=30%."""
    rate=.15 + .025*(importance-1) + (.05 if understanding<=2 else 0) + (.05 if difficulty>=70 else 0)
    if importance>=4 and understanding<=2: rate=max(rate,.30)
    return min(.35,rate)


def build_tasks(state):
    tasks=[]
    for s in state.get('subjects',[]):
        pace=calibration(state,s)['factor'] if state.get('adaptive',False) else 1
        if not state.get('adaptive',False):
            history=[x for x in state.get('logs',[]) if x.get('subject_id')==s['id'] and x.get('actual',0)>0 and x.get('planned',0)>0]
            if history:
                ratio=sum(x['actual'] for x in history)/sum(x['planned'] for x in history)
                pace=max(.6,min(2.5,.5+.5*ratio))
        for doc in s.get('documents',[]):
            pages=doc['pages']; batch=[]; total=0; raw_total=0
            def flush():
                if not batch:return
                first,last=batch[0]['page'],batch[-1]['page']
                tasks.append({'id':f"{s['id']}:{doc['id']}:{first}-{last}",'subject_id':s['id'],'name':s['name'],'label':f"{doc['name']} · p.{first}–{last}",'minutes':total,'deadline':s['deadline'],'importance':s['importance'],'kind':'study','pages':len(batch),'baseline_minutes':sum(estimate(p,s['understanding'],1,s.get('difficulty_override')) for p in batch)})
            for p in pages:
                m=estimate(p,s['understanding'],pace,s.get('difficulty_override'))
                if batch and raw_total+p['minutes']>35:flush();batch=[];total=0;raw_total=0
                batch.append(p);total+=m;raw_total+=p['minutes']
            flush()
        study=sum(t['minutes'] for t in tasks if t['subject_id']==s['id'])
        raw=sum(p['minutes'] for doc in s.get('documents',[]) for p in doc['pages'])
        if study:
            scores=[p['difficulty'] for doc in s.get('documents',[]) for p in doc['pages']]
            difficulty=s.get('difficulty_override')
            if difficulty is None: difficulty=sum(scores)/max(1,len(scores))
            rate=review_rate(s['importance'],s['understanding'],difficulty)
            review=max(15,round(study*rate))
            # Stable IDs: slot count is independent of personalisation and pace.
            slots=max(1,math.ceil(raw*.2/30))
        else:
            review=int(s.get('manual_minutes',60)); slots=max(1,math.ceil(review/30))
        for j in range(slots):
            minutes=review//slots+(j<review%slots)
            tasks.append({'id':f"{s['id']}:review:{j}",'subject_id':s['id'],'name':s['name'],'label':'복습 / 문제 풀이','minutes':minutes,'deadline':s['deadline'],'importance':s['importance'],'kind':'review','pages':0})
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
    # Aggregate interchangeable minutes per subject/assignment. The transportation
    # network is integral; network simplex returns a global minimum-cost flow.
    groups=defaultdict(list)
    for t in tasks: groups[t['subject_id']].append(t)
    required=sum(t['minutes'] for t in tasks)
    if not required:
        return {'days':days,'unplanned':[],'required':0,'scheduled':0,'completed':len(completed),'tasks':tasks,'optimization':'optimal','buffer_percent':10}
    graph=nx.DiGraph()
    graph.add_node('source',demand=-required); graph.add_node('sink',demand=required)
    # Lexicographic objective: maximize assigned minutes, then importance-weighted
    # coverage, then minimize lateness and use of the preferred 10% reserve.
    max_day_cost= len(days)*50+30
    adaptive=state.get('adaptive',False)
    priority_unit=required*max_day_cost+1
    coverage_unit=required*700*priority_unit+required*max_day_cost+1
    for i,day in enumerate(days):
        node=('day',i); reserve=('reserve',i)
        preferred=min(day['remaining'],max(0,day['capacity']-day['capacity']//10-day['used']))
        graph.add_edge(node,'sink',capacity=preferred,weight=0)
        graph.add_edge(node,reserve,capacity=day['remaining']-preferred,weight=30)
        graph.add_edge(reserve,'sink',capacity=day['remaining']-preferred,weight=0)
    for sid,ts in groups.items():
        node=('task',sid); amount=sum(t['minutes'] for t in ts); importance=ts[0]['importance']
        subject=next((s for s in state.get('subjects',[]) if s['id']==sid),None)
        if adaptive and subject:
            for j,(capacity,utility) in enumerate(marginal_segments(amount,importance,subject['understanding'])):
                segment=('utility',sid,j)
                graph.add_edge('source',segment,capacity=capacity,weight=0)
                graph.add_edge(segment,node,capacity=capacity,weight=0)
                graph.add_edge(segment,'sink',capacity=capacity,weight=coverage_unit+utility*priority_unit)
        else:
            graph.add_edge('source',node,capacity=amount,weight=0)
            graph.add_edge(node,'sink',capacity=amount,weight=coverage_unit+importance*(100 if adaptive else 1)*priority_unit)
        for i,day in enumerate(days):
            if day['date']<=ts[0]['deadline'] and day['remaining']>0:
                graph.add_edge(node,('day',i),capacity=min(amount,day['remaining']),weight=i*(10*importance))
    _,flow=nx.network_simplex(graph)
    # Convert subject-level minutes to ordered page blocks, then review. No page
    # group is reordered; an unfinished block can continue on the next date.
    unplanned=[]
    for sid,ts in sorted(groups.items(),key=lambda item:(item[1][0]['deadline'],-item[1][0]['importance'],item[0])):
        pending=[dict(t,remaining=t['minutes']) for t in ts]; pos=0
        for i,day in enumerate(days):
            amount=flow[('task',sid)].get(('day',i),0)
            while amount and pos<len(pending):
                t=pending[pos]; m=min(amount,t['remaining']); t['remaining']-=m; amount-=m
                day['remaining']-=m; day['blocks'].append(dict(t,minutes=m,part=t['remaining']>0))
                if not t['remaining']: pos+=1
        unplanned.extend(dict(t,minutes=t['remaining']) for t in pending if t['remaining'])
    if adaptive:
        space_reviews(days,state)
    return {'days':days,'unplanned':unplanned,'required':required,'scheduled':sum(b['minutes'] for d in days for b in d['blocks']),'completed':len(completed),'tasks':tasks,'optimization':'optimal','buffer_percent':10}


def space_reviews(days,state):
    """Move allocated review blocks to later free capacity, never sacrifice coverage.
    This is a feasible post-processing heuristic, not part of the flow optimum.
    """
    for subject in state.get('subjects',[]):
        sid=subject['id']; last=-1; review_index=0
        study_days=[i for i,d in enumerate(days) if any(b['subject_id']==sid and b['kind']=='study' for b in d['blocks'])]
        if study_days: last=max(study_days)
        for i,d in enumerate(days):
            for b in list(d['blocks']):
                if b['subject_id']!=sid or b['kind']!='review' or b.get('_spaced'): continue
                target=max(i,last+(1 if review_index==0 else 3))
                candidates=[j for j in range(max(i+1,target),len(days)) if days[j]['date']<=b['deadline'] and days[j]['remaining']>=b['minutes']]
                if candidates:
                    j=candidates[0];d['blocks'].remove(b);d['remaining']+=b['minutes'];days[j]['blocks'].append(b);days[j]['remaining']-=b['minutes'];last=j
                else: last=max(last,i)
                b['_spaced']=True;review_index+=1
    for d in days:
        for b in d['blocks']: b.pop('_spaced',None)
