"""Local-only HTTP application. Run: python app.py"""
import json, os, uuid, base64, threading, webbrowser, argparse
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date, timedelta
from engine import analyze_pdf, schedule
from adaptive import PROFILES, calibration, parse_records, infer_profile
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('STUDYOPT_DATA',str(ROOT/'data'/'state.json')))
LOCK=threading.RLock()
def empty():return {'subjects':[],'assignments':[],'logs':[],'daily_minutes':180,'overrides':{},'adaptive':True,'population':[]}
def ensure_colors(s):
    items=s['subjects']+s['assignments']
    used={x['color'] for x in items if isinstance(x.get('color'),int) and 0<=x['color']<12}
    for x in items:
        if not isinstance(x.get('color'),int) or not 0<=x['color']<12:
            x['color']=next((i for i in range(12) if i not in used),len(used)%12)
            used.add(x['color'])
    return s
def load():
    s=ensure_colors(json.loads(DATA.read_text(encoding='utf-8')) if DATA.exists() else empty());s['adaptive']=True;s.setdefault('population',[]);
    for sub in s['subjects']:
        if sub.get('profile') not in PROFILES: sub['profile']=infer_profile(sub['name'])
    return s
def payload(s):
    return {'state':s,'plan':schedule(s),'profiles':{k:v[0] for k,v in PROFILES.items()},'calibration':{x['id']:calibration(s,x) for x in s['subjects']}}
def save(s):
    DATA.parent.mkdir(parents=True,exist_ok=True); tmp=DATA.with_suffix('.tmp');tmp.write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8');tmp.replace(DATA)
def uid():return uuid.uuid4().hex[:12]
def integer(v,lo,hi):
    v=int(v)
    if not lo<=v<=hi:raise ValueError(f'{lo}~{hi} 범위의 값을 입력하세요.')
    return v
def deadline(v):
    d=date.fromisoformat(v)
    if d>date.today()+timedelta(days=365):raise ValueError('최대 1년 이내의 일정을 등록하세요.')
    return d.isoformat()
def demo():
    s=empty();s['daily_minutes']=240
    for n,days,imp,under,count in [('선형대수',3,5,2,42),('오픈소스 소프트웨어',5,4,3,58),('일반물리',7,5,1,65)]:
        pages=[{'page':i,'title':f'예시 학습 단원 {i}','chars':120+i*7,'difficulty':35+(i*13)%61,'minutes':3+(i%5),'unknown':False,'features':{}} for i in range(1,count+1)]
        s['subjects'].append({'id':uid(),'name':n,'deadline':(date.today()+timedelta(days=days)).isoformat(),'importance':imp,'understanding':under,'profile':{'선형대수':'math','오픈소스 소프트웨어':'computing','일반물리':'science'}[n],'manual_minutes':60,'difficulty_override':None,'documents':[{'id':uid(),'name':'예시 강의자료.pdf','pages':pages,'count':count,'difficulty':round(sum(p['difficulty'] for p in pages)/count),'unknown':0}]})
    s['assignments']=[{'id':uid(),'name':'텀프로젝트','deadline':(date.today()+timedelta(days=6)).isoformat(),'importance':5,'minutes':180}];return s
class Handler(BaseHTTPRequestHandler):
    def reply(self,obj,status=200):
        b=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
    def do_GET(self):
        if self.path=='/api/health':
            self.reply({'app':'StudyOptimizer','version':'3.3.0','root':str(ROOT)});return
        if self.path=='/api/state':
            try:
                with LOCK:s=load();self.reply(payload(s))
            except Exception as e:self.reply({'error':str(e) or '데이터를 읽을 수 없습니다.'},500)
            return
        files={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/app.js':('app.js','application/javascript')}
        path=self.path.split('?',1)[0]
        if path not in files:self.send_error(404);return
        name,mime=files[path];b=(ROOT/'static'/name).read_bytes();self.send_response(200);self.send_header('Content-Type',mime+'; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
    def do_POST(self):
        if self.path!='/api/action':self.send_error(404);return
        try:
            if self.headers.get('Origin') and self.headers['Origin'] not in (f'http://{self.headers.get("Host")}',):raise ValueError('허용되지 않은 요청입니다.')
            length=int(self.headers.get('Content-Length','0'))
            if length>42_000_000:raise ValueError('업로드는 30MB 이하로 제한됩니다.')
            x=json.loads(self.rfile.read(length));a=x['action']
            with LOCK:
                s=load()
                if a=='subject':
                    obj={'name':str(x['name']).strip()[:100],'deadline':deadline(x['deadline']),'importance':integer(x['importance'],1,5),'understanding':integer(x['understanding'],1,5),'manual_minutes':integer(x.get('manual_minutes',60),15,600),'difficulty_override':None if x.get('difficulty_override') in (None,'') else integer(x['difficulty_override'],0,100)}
                    obj['profile']=x.get('profile','auto')
                    if obj['profile']=='auto':obj['profile']=infer_profile(obj['name'])
                    if obj['profile'] not in PROFILES:raise ValueError('학문 분야를 선택하세요.')
                    if not obj['name']:raise ValueError('과목명을 입력하세요.')
                    old=next((v for v in s['subjects'] if v['id']==x.get('id')),None)
                    if old:old.update(obj)
                    else:s['subjects'].append(dict(obj,id=uid(),documents=[]))
                elif a=='assignment':
                    obj={'name':str(x['name']).strip()[:100],'deadline':deadline(x['deadline']),'importance':integer(x['importance'],1,5),'minutes':integer(x['minutes'],15,10080)}
                    if not obj['name']:raise ValueError('과제명을 입력하세요.')
                    old=next((v for v in s['assignments'] if v['id']==x.get('id')),None)
                    if old:old.update(obj)
                    else:s['assignments'].append(dict(obj,id=uid()))
                elif a=='upload':
                    sub=next(v for v in s['subjects'] if v['id']==x['id']);raw=base64.b64decode(x['data'],validate=True)
                    if len(raw)>30*1024*1024:raise ValueError('PDF는 30MB 이하만 지원합니다.')
                    doc=analyze_pdf(raw,str(x['name'])[:150]);doc['id']=uid();sub['documents'].append(doc)
                elif a=='delete_doc':
                    sub=next(v for v in s['subjects'] if v['id']==x['id']);sub['documents']=[d for d in sub['documents'] if d['id']!=x['doc_id']]
                elif a=='delete':
                    for key in ('subjects','assignments'):s[key]=[v for v in s[key] if v['id']!=x['id']]
                elif a=='settings':s['daily_minutes']=integer(x['daily_minutes'],0,1440)
                elif a=='override':s['overrides'][deadline(x['date'])]=integer(x['minutes'],0,1440)
                elif a=='log':
                    if x['date']!=date.today().isoformat():raise ValueError('오늘의 학습만 기록할 수 있습니다.')
                    plan=schedule(s); block=next((b for d in plan['days'] if d['date']==x['date'] for b in d['blocks'] if b['id']==x['task_id']),None)
                    if not block:raise ValueError('해당 학습 일정이 변경되었습니다. 새로고침하세요.')
                    s['logs'].append({'id':uid(),'task_id':block['id'],'subject_id':block['subject_id'],'name':block['name'],'label':block['label'],'date':date.today().isoformat(),'planned':block['minutes'],'actual':integer(x['actual'],1,1440),'completed':not block['part'],'kind':block['kind'],'fragment':block['part'] or any(l['task_id']==block['id'] for l in s['logs']),'baseline_minutes':block.get('baseline_minutes',0),'profile':next((v.get('profile','general') for v in s['subjects'] if v['id']==block['subject_id']),'general'),'understanding_before':integer(x.get('understanding_before',3),1,5),'understanding_after':integer(x.get('understanding_after',3),1,5)})
                elif a=='import_population':
                    s['population']=parse_records(str(x['csv']));s['population_source']='imported'
                elif a=='sample_population':
                    s['population']=parse_records((ROOT/'examples'/'synthetic_learning_data.csv').read_text());s['population_source']='synthetic'
                elif a=='infer_profiles':
                    for sub in s['subjects']:
                        if sub.get('profile','general')=='general': sub['profile']=infer_profile(sub['name'])
                elif a=='clear_population':s['population']=[];s.pop('population_source',None)
                elif a=='undo':s['logs']=[v for v in s['logs'] if v['id']!=x['id']]
                elif a=='demo':s=demo()
                elif a=='reset':s=empty()
                else:raise ValueError('지원하지 않는 작업입니다.')
                ensure_colors(s);result=payload(s);save(s);self.reply(result)
        except Exception as e:self.reply({'error':str(e) or '요청을 처리할 수 없습니다.'},400)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);url=f'http://127.0.0.1:{args.port}';print('StudyOptimizer:',url,flush=True)
    if not args.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:server.server_close()
