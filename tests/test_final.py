import json, threading
from urllib.request import urlopen, Request
from datetime import date, timedelta
import app
from adaptive import infer_profile


def test_auto_classification():
    for name,profile in [('선형대수','math'),('컴퓨터 시스템 구조','computing'),('일반물리학','science'),('반도체 공학','engineering'),('간호학','medicine'),('교육학','education'),('미술사','arts'),('민법','social'),('철학','humanities'),('경제학','business'),('특별세미나','general')]:
        assert infer_profile(name)==profile


def test_empty_start_auto_subject_reset(monkeypatch,tmp_path):
    monkeypatch.setattr(app,'DATA',tmp_path/'state.json')
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{server.server_port}'
    def get(path):
        with urlopen(url+path,timeout=5) as r:return json.load(r)
    def post(data):
        req=Request(url+'/api/action',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=5) as r:return json.load(r)
    try:
        assert get('/api/health')['version']=='3.3.0'
        assert not get('/api/state')['state']['subjects']
        sub=dict(action='subject',name='선형대수',deadline=(date.today()+timedelta(days=3)).isoformat(),importance=5,understanding=2,profile='auto')
        result=post(sub)
        assert result['state']['subjects'][0]['profile']=='math'
        assert result['plan']['required']>0
        result=post(dict(sub,id=result['state']['subjects'][0]['id'],profile='science'))
        assert result['state']['subjects'][0]['profile']=='science'
        result=post({'action':'sample_population'});assert len(result['state']['population'])==330
        result=post({'action':'reset'});assert not result['state']['subjects'] and not result['state']['population'] and not result['plan']['required']
        assert not get('/api/state')['state']['subjects']
    finally:
        server.shutdown();server.server_close();thread.join()
