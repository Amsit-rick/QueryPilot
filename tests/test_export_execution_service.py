import asyncio

import pytest
from fastapi import HTTPException

from app.guardrails import QueryError


def test_result_reference_resolves_server_bindings_with_owner_scope():
    from app.services.export_execution_service import resolve_export_source
    from app.schemas.queries import ExportRequest

    def load(**scope):
        assert scope == {'task_id': 'qa-task', 'tenant_id': 'qa', 'owner_id': '7'}
        return {'artifacts': [{'kind': 'table', 'metadata': {'_export_execution': {
            'trace_id': 'qa-turn', 'sql': 'SELECT region FROM sales WHERE region = :r',
            'params': {'r': '华东'}, 'datasource_id': 'mysql-main',
        }}}]}

    source = resolve_export_source(ExportRequest(question='QA', task_id='qa-task', result_trace_id='qa-turn'), {'subject': '7', 'tenant_id': 'qa'}, load)
    assert source['params'] == {'r': '华东'}
    assert source['datasource'] == 'mysql-main'


@pytest.mark.parametrize('overrides', [{'sql': 'SELECT * FROM sales'}, {'params': {'r': 'other'}}, {'datasource': 'other-source'}])
def test_result_reference_cannot_override_server_query_or_datasource(overrides):
    from app.services.export_execution_service import resolve_export_source
    from app.schemas.queries import ExportRequest

    artifact = {'artifacts': [{'kind': 'table', 'metadata': {'_export_execution': {'trace_id': 'turn', 'sql': 'SELECT region FROM sales', 'params': {}, 'datasource_id': 'mysql-main'}}}]}
    with pytest.raises(QueryError) as denied:
        resolve_export_source(ExportRequest(question='QA', task_id='task', result_trace_id='turn', **overrides), {'subject': '7', 'tenant_id': 'qa'}, lambda **scope: artifact)
    assert denied.value.code == 'E_EXPORT_REFERENCE'


def test_result_reference_ownership_failure_stays_not_found():
    from app.services.export_execution_service import resolve_export_source
    from app.schemas.queries import ExportRequest

    def denied(**scope):
        raise LookupError('private task exists')

    with pytest.raises(QueryError) as result:
        resolve_export_source(ExportRequest(question='QA', task_id='task', result_trace_id='turn'), {'subject': '7', 'tenant_id': 'qa'}, denied)
    assert result.value.code == 'E_EXPORT_RESULT_NOT_FOUND'
    assert 'private' not in str(result.value)


def test_export_reuses_governed_query_and_current_account_permissions():
    from app.services.export_execution_service import execute_export_query

    observed = {}

    async def execute(request, identity):
        observed.update(request=request, identity=identity)
        return {'columns': ['region', 'name'], 'rows': [['华东', '***']], 'row_count': 1}

    result = asyncio.run(execute_export_query(
        sql='SELECT region, name FROM customers', params={}, datasource_id='mysql-main',
        identity={'subject': '7', 'tenant_id': 'qa', 'roles': ['admin']},
        execute_query=execute,
        load_user=lambda uid: {'id': uid, 'tenant_id': 'qa', 'role': 'analyst', 'is_active': True},
        auth_enabled=True,
    ))
    assert result == (['region', 'name'], [['华东', '***']])
    assert observed['identity']['roles'] == ['analyst']
    assert observed['request'].sql == 'SELECT region, name FROM customers'
    assert observed['request'].datasource == 'mysql-main'
    assert observed['request'].task_id is None


@pytest.mark.parametrize('user', [None, {'tenant_id': 'other', 'role': 'admin', 'is_active': True}, {'tenant_id': 'qa', 'role': 'admin', 'is_active': False}])
def test_export_rejects_missing_disabled_or_cross_tenant_owner_before_query(user):
    from app.services.export_execution_service import execute_export_query

    async def never_execute(*args):
        pytest.fail('unauthorized export reached the query pipeline')

    with pytest.raises(QueryError) as denied:
        asyncio.run(execute_export_query(
            sql='SELECT region FROM sales', params={}, datasource_id='mysql-main',
            identity={'subject': '7', 'tenant_id': 'qa', 'roles': ['admin']},
            execute_query=never_execute, load_user=lambda uid: user, auth_enabled=True,
        ))
    assert denied.value.code == 'E_EXPORT_IDENTITY'


@pytest.mark.parametrize('result', [
    {'status': 'approval_required', 'approval_id': 'qa'},
    {'error': {'code': 'E_COLUMN_FORBIDDEN', 'message': 'private response'}},
])
def test_export_never_writes_unapproved_or_denied_results(result):
    from app.services.export_execution_service import execute_export_query

    async def execute(*args):
        return result

    with pytest.raises(QueryError) as denied:
        asyncio.run(execute_export_query(
            sql='SELECT region FROM sales', params={}, datasource_id='sqlite-demo',
            identity={'subject': 'local-dev', 'tenant_id': 'default', 'roles': ['analyst']},
            execute_query=execute, load_user=lambda uid: None, auth_enabled=False,
        ))
    assert 'private response' not in str(denied.value)


def test_export_downgraded_viewer_is_rejected_before_execution():
    from app.services.export_execution_service import execute_export_query

    async def never_execute(*args):
        pytest.fail('viewer export must not execute')

    with pytest.raises(HTTPException) as denied:
        asyncio.run(execute_export_query(
            sql='SELECT region FROM sales', params={}, datasource_id='sqlite-demo',
            identity={'subject': '7', 'tenant_id': 'qa', 'roles': ['analyst']},
            execute_query=never_execute,
            load_user=lambda uid: {'tenant_id': 'qa', 'role': 'viewer', 'is_active': True},
            auth_enabled=True,
        ))
    assert denied.value.status_code == 403


def test_worker_writes_only_rows_returned_by_governed_executor(monkeypatch):
    from scripts import export_worker

    saved = []
    monkeypatch.setattr(export_worker, 'get_job_payload', lambda _: {
        'status': 'queued', 'datasource_id': 'mysql-main', 'sql': 'SELECT name FROM customers',
        'params': {}, 'tenant_id': 'qa', 'user_id': 7,
    })
    monkeypatch.setattr(export_worker, 'get_datasource', lambda _: {'id': 'mysql-main'})
    monkeypatch.setattr(export_worker, 'update_job', lambda job_id, **fields: saved.append(fields))

    async def governed(job):
        assert job['user_id'] == 7
        return ['name'], [['***']]

    def write(columns, rows, _directory):
        assert columns == ['name'] and rows == [['***']]
        return 'qa.csv', 1

    monkeypatch.setattr(export_worker, '_governed_execute', governed)
    monkeypatch.setattr(export_worker, 'write_csv', write)
    export_worker.process('qa-job')
    assert saved[-1] == {'status': 'completed', 'file_path': 'qa.csv', 'row_count': 1}


def test_worker_does_not_retry_or_write_a_rejected_export(monkeypatch):
    from scripts import export_worker

    saved, attempts = [], []
    monkeypatch.setattr(export_worker, 'get_job_payload', lambda _: {'status': 'queued', 'datasource_id': 'mysql-main'})
    monkeypatch.setattr(export_worker, 'get_datasource', lambda _: {'id': 'mysql-main'})
    monkeypatch.setattr(export_worker, 'update_job', lambda job_id, **fields: saved.append(fields))
    monkeypatch.setattr(export_worker, 'enqueue_dead_letter', lambda *args: None)
    monkeypatch.setattr(export_worker, 'write_csv', lambda *args: pytest.fail('rejected export wrote a file'))

    async def denied(job):
        attempts.append(job)
        raise QueryError('E_EXPORT_QUERY_DENIED', 'private response must not be persisted')

    monkeypatch.setattr(export_worker, '_governed_execute', denied)
    export_worker.process('qa-job')
    assert len(attempts) == 1
    assert saved[-1] == {'status': 'failed', 'error_message': 'E_EXPORT_QUERY_DENIED'}
