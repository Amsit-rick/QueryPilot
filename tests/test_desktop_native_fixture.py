import json

from fastapi.testclient import TestClient
from desktop.tests.native_fixture import make_fixture


def test_native_ui_fixture_labels_identity_and_data_as_synthetic():
    client = TestClient(make_fixture())
    assert client.get('/health').json()['synthetic_fixture'] is True
    assert '合成' in client.get('/api/v1/auth/me').json()['username']
    assert '合成' in client.get('/api/v1/data-sources').json()[0]['name']


def test_native_ui_fixture_streams_and_keeps_follow_up_history():
    client = TestClient(make_fixture())
    for number in [1,2]:
        response=client.post('/api/v1/query/stream',json={'question':f'第 {number} 轮'})
        events=[json.loads(line) for line in response.text.splitlines()]
        assert [event['sequence'] for event in events]==[0,1,2,3]
        assert events[-1]['event']=='completed'
        assert '合成数据' in events[1]['data']['answer']
        assert events[1]['data']['usage']['total_tokens']==0
    assert len(client.get('/api/v1/tasks/native-fixture-task/conversation').json()['turns'])==2
    assert '华东' in client.get('/api/v1/export/native-fixture-csv/download').text
