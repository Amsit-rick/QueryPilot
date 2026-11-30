"""Loopback-only synthetic UI fixture; never bundled or used as a real API.

It intentionally has no real authentication, model, or database. All visible
identity and results are marked synthetic. Use only for native-window QA.
"""
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from app.desktop_web_ui import install_web_ui


def make_fixture() -> FastAPI:
    app = FastAPI(title='QueryPilot synthetic native UI fixture')
    turns: list[dict] = []

    @app.get('/ready')
    def ready():
        return {'status':'ready','database':{'connected':True},'redis':{'required':False},'synthetic_fixture':True}

    @app.get('/health')
    def health():
        return {'status':'ok','synthetic_fixture':True}

    @app.post('/api/v1/auth/refresh')
    def refresh():
        return {'access_token':'synthetic-native-ui-token'}

    @app.get('/api/v1/auth/me')
    def identity():
        return {'username':'桌面验收账号（合成）','display_name':'合成验收','roles':['admin'],'tenant_id':'synthetic-fixture','is_active':True}

    @app.get('/api/v1/data-sources')
    def sources():
        return [{'id':'native-fixture','name':'桌面 UI 验收 · 合成数据','backend':'sqlite','readonly':True}]

    @app.get('/api/v1/tasks')
    def tasks():
        return []

    @app.get('/api/v1/tasks/native-fixture-task/branches')
    def branches():
        return {'branches':[]}

    @app.get('/api/v1/tasks/native-fixture-task/conversation')
    def conversation():
        return {'task_id':'native-fixture-task','datasource_id':'native-fixture','status':'completed','title':'桌面原生验收（合成）','turns':turns}

    @app.post('/api/v1/query/stream')
    def query(payload:dict):
        number = len(turns) + 1
        result = {
            'answer':f'桌面客户端验收结果 {number}（合成数据）','task_id':'native-fixture-task',
            'trace_id':f'native-fixture-{number}','columns':['区域','销售额'],
            'row_count':2,'sql':'SELECT region, amount FROM sales',
            'usage':{'input_tokens':0,'output_tokens':0,'total_tokens':0,'cost_cny':0,'usage_source':'none'},
        }
        rows = [['华东',1200],['华南',980]]
        turns.append({'id':result['trace_id'],'trace_id':result['trace_id'],'question':str(payload.get('question','')),'status':'completed','result':{**result,'rows':rows}})
        events = [
            {'event':'snapshot','data':{'state':{'rows':[],'terminal':False}}},
            {'event':'result','data':result}, {'event':'rows','data':{'rows':rows}},
            {'event':'completed','data':{'status':'completed'}},
        ]
        body = ''.join(json.dumps({'version':'2','stream_id':f'native-stream-{number}','sequence':sequence,**event},ensure_ascii=False)+'\n' for sequence,event in enumerate(events))
        return StreamingResponse(iter([body.encode('utf-8')]),media_type='application/x-ndjson')

    @app.post('/api/v1/export')
    def export():
        return {'job_id':'native-fixture-csv','status':'queued'}

    @app.get('/api/v1/export/native-fixture-csv')
    def export_status():
        return {'job_id':'native-fixture-csv','status':'completed','row_count':2}

    @app.get('/api/v1/export/native-fixture-csv/download')
    def download():
        return Response('区域,销售额\n华东,1200\n华南,980\n',media_type='text/csv')

    install_web_ui(app,lambda:str(root/'frontend/dist'))
    return app


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(make_fixture(),host='127.0.0.1',port=17845,access_log=False)
