"""Opt-in six-database acceptance against an installed loopback desktop backend.

Uses the existing local administrator only in memory. Does not seed databases,
change accounts or loosen query gates. Model calls incur configured API charges.
Reports contain checks/usage/task references, never credentials or raw errors.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
from decimal import Decimal
import io
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
from dotenv import dotenv_values

from app.datasources import datasource_schema, execute_datasource, list_datasources
from scripts.verify_configured_datasources import _monthly_query
from scripts.verify_desktop_backend import write_report
from scripts.verify_desktop_live import loopback_url

BACKENDS = {'sqlite', 'mysql', 'postgres', 'oracle', 'sqlserver', 'clickhouse'}


def canonical(rows, *, numeric=(), dates=(), months=()):
    """Normalize only declared typed columns; preserve duplicate rows and cents."""
    result = []
    for row in rows:
        values = []
        for i, value in enumerate(row):
            if value is None:
                values.append('<NULL>')
            elif i in numeric:
                values.append(format(Decimal(str(value)).normalize(), 'f'))
            elif i in dates or i in months:
                text = value.isoformat() if isinstance(value, (date, datetime)) else str(value)
                values.append(text[:7] if i in months else text[:10])
            else:
                values.append(str(value))
        result.append(tuple(values))
    return sorted(result)


def join_query(schema):
    """Choose a join only from observed schema; no invented foreign keys."""
    tables = {str(k).lower(): {str(c).lower() for c in v} for k, v in schema.items()}
    if 'customer_id' in tables.get('sales', {}) and 'id' in tables.get('customers', {}):
        predicate = 's.customer_id = c.id'
    elif all('region' in tables.get(t, {}) for t in ('sales', 'customers')):
        predicate = 's.region = c.region'
    else:
        raise ValueError('E_ACCEPTANCE_JOIN_SCHEMA')
    return ('SELECT s.region, SUM(s.amount) AS total_amount FROM sales s '
            'JOIN customers c ON ' + predicate + ' GROUP BY s.region ORDER BY s.region')


def verify(ready_file: Path, *, include_model=True):
    base = loopback_url(ready_file)
    checks = []
    report = {'scope': 'installed desktop backend; real local databases and optional model; synthetic business data',
              'base_url': base, 'model_enabled': include_model, 'checks': checks,
              'datasources': [], 'model_cases': []}

    def check(name, passed, **evidence):
        checks.append({'name': name, 'passed': bool(passed), **evidence})

    env = dotenv_values(ROOT / '.env')
    local = {ds['id']: ds for ds in list_datasources()}
    with httpx.Client(base_url=base, trust_env=False, timeout=120) as client:
        login = client.post('/api/v1/auth/login', json={
            'username': env.get('LOCAL_ADMIN_USERNAME') or 'admin',
            'password': env.get('LOCAL_ADMIN_PASSWORD') or '',
        })
        if login.status_code != 200:
            raise RuntimeError('E_ACCEPTANCE_LOGIN')
        tokens = login.json()
        headers = {'Authorization': 'Bearer ' + tokens['access_token']}
        snapshots = {}
        try:
            response = client.get('/api/v1/data-sources', headers=headers)
            sources = response.json() if response.status_code == 200 else []
            check('six_backends_exposed', {ds['backend'] for ds in sources} == BACKENDS)

            def query(ds_id, **payload):
                response = client.post('/api/v1/query', headers=headers, json={
                    'question': '桌面六库只读验收', 'datasource': ds_id,
                    'client_request_id': 'desktop-matrix-' + uuid4().hex, **payload,
                })
                result = response.json()
                if result.get('status') == 'approval_required':
                    # Exercise, never bypass, the existing admin approval gate.
                    approved = client.post('/api/v1/approvals/' + result['approval_id'] + '/approve', headers=headers)
                    check(ds_id + '/approval_gate', not result.get('rows') and approved.status_code == 200)
                    response, result = approved, approved.json()
                return response.status_code, result

            def matches(status, result, expected, **types):
                return (status == 200 and not result.get('error') and bool(expected)
                        and canonical(result.get('rows') or [], **types) == canonical(expected, **types))

            for source in sources:
                ds_id = source['id']
                prefix = ds_id + '/'
                try:
                    ds = local[ds_id]
                    schema = datasource_schema(ds)
                    lowered = {str(k).lower(): {str(c).lower() for c in v} for k, v in schema.items()}
                    date_column = 'sold_at' if 'sold_at' in lowered['sales'] else 'created_at'

                    def reference(sql, params=None):
                        columns, rows, truncated = execute_datasource(ds, sql, params or {}, 1000)
                        if not columns or truncated:
                            raise ValueError('E_ACCEPTANCE_REFERENCE')
                        return rows

                    health = client.post(f'/api/v1/data-sources/{ds_id}/test', headers=headers)
                    check(prefix + 'connection', health.status_code == 200 and health.json().get('ok'))
                    remote_schema = client.get(f'/api/v1/data-sources/{ds_id}/schema', headers=headers)
                    actual = remote_schema.json() if remote_schema.status_code == 200 else {}
                    check(prefix + 'schema', remote_schema.status_code == 200 and
                          {str(k).lower(): {str(c).lower() for c in v} for k, v in actual.items()} == lowered)
                    details = client.get(f'/api/v1/data-gateways/{ds_id}/schema-details', headers=headers)
                    check(prefix + 'schema_details', details.status_code == 200 and bool(details.json().get('tables')))

                    snapshot_sql = f'SELECT id, region, amount, {date_column} FROM sales ORDER BY id'
                    snapshot = reference(snapshot_sql)
                    status, result = query(ds_id, sql=snapshot_sql)
                    check(prefix + 'all_sales_match_reference', matches(status, result, snapshot, numeric=(0, 2), dates=(3,)))
                    snapshots[ds_id] = canonical(snapshot, numeric=(0, 2), dates=(3,))
                    report['datasources'].append({'id': ds_id, 'backend': source['backend'], 'sales_count': len(snapshot)})

                    sql = 'SELECT region, SUM(amount) AS total_amount FROM sales WHERE amount >= :minimum GROUP BY region ORDER BY region'
                    expected = reference(sql, {'minimum': 3000})
                    status, result = query(ds_id, sql=sql, params={'minimum': 3000})
                    check(prefix + 'parameter_binding', matches(status, result, expected, numeric=(1,)))
                    status, result = query(ds_id, sql='SELECT region FROM sales WHERE region = :region', params={'region': "华东' OR 1=1 --"})
                    check(prefix + 'injection_stays_literal', status == 200 and not result.get('error') and result.get('row_count') == 0)

                    monthly = _monthly_query(source['backend'], date_column)
                    expected = reference(monthly)
                    status, result = query(ds_id, sql=monthly)
                    check(prefix + 'native_monthly_aggregate', matches(status, result, expected, numeric=(1,), months=(0,)))
                    join = join_query(schema)
                    expected = reference(join)
                    status, result = query(ds_id, sql=join)
                    check(prefix + 'join_result', matches(status, result, expected, numeric=(1,)))
                    for name, unsafe in [('write_denied', 'DELETE FROM sales'),
                                         ('stacked_denied', 'SELECT region FROM sales; DELETE FROM sales')]:
                        status, result = query(ds_id, sql=unsafe)
                        check(prefix + name, bool(result.get('error')) and not result.get('rows'))

                    if include_model:
                        question = '只查询 sales 表：先筛选每条销售金额不低于3000的记录，按 region 分组，依次返回 region 和金额合计 total_amount，按 region 排序。'
                        status, model = query(ds_id, question=question)
                        expected = reference(sql, {'minimum': 3000})
                        check(prefix + 'model_result', matches(status, model, expected, numeric=(1,)),
                              http=status, task_id=model.get('task_id'), error_code=(model.get('error') or {}).get('code'))
                        report['model_cases'].append({'id': ds_id, 'turn': 1, 'sql': model.get('sql'), 'usage': model.get('usage')})
                        if not model.get('task_id') or model.get('error'):
                            raise RuntimeError('E_ACCEPTANCE_MODEL')
                        status, follow = query(ds_id, question='只保留华东区域，保留上一轮每条金额不低于3000的筛选和其他统计口径，只返回区域和合计。',
                                               task_id=model['task_id'], follow_up=True)
                        expected = reference('SELECT region, SUM(amount) AS total_amount FROM sales WHERE amount >= :minimum AND region = :region GROUP BY region',
                                             {'minimum': 3000, 'region': '华东'})
                        check(prefix + 'model_follow_up', matches(status, follow, expected, numeric=(1,)),
                              task_id=follow.get('task_id'), error_code=(follow.get('error') or {}).get('code'))
                        report['model_cases'].append({'id': ds_id, 'turn': 2, 'sql': follow.get('sql'), 'usage': follow.get('usage')})
                        conversation = client.get('/api/v1/tasks/' + model['task_id'] + '/conversation', headers=headers)
                        check(prefix + 'two_turn_conversation', conversation.status_code == 200 and len(conversation.json().get('turns', [])) == 2)
                        check(prefix + 'provider_usage', all((item.get('usage') or {}).get('usage_source') == 'provider'
                              and (item.get('usage') or {}).get('total_tokens', 0) > 0 for item in report['model_cases'] if item['id'] == ds_id))
                        exported = client.post('/api/v1/export', headers=headers, json={
                            'question': '六库成功轮次引用导出验收', 'task_id': follow.get('task_id'),
                            'result_trace_id': follow.get('trace_id'), 'datasource': ds_id,
                        })
                        export_ok = False
                        if exported.status_code == 200:
                            job = exported.json()['job_id']
                            for _ in range(100):
                                job_status = client.get('/api/v1/export/' + job, headers=headers).json()
                                if job_status.get('status') in {'completed', 'failed'}:
                                    break
                                time.sleep(.1)
                            if job_status.get('status') == 'completed':
                                download = client.get('/api/v1/export/' + job + '/download', headers=headers)
                                if download.status_code == 200:
                                    csv_rows = list(csv.reader(io.StringIO(download.content.decode('utf-8-sig'))))
                                    export_ok = bool(csv_rows) and canonical(csv_rows[1:], numeric=(1,)) == canonical(expected, numeric=(1,))
                        check(prefix + 'result_reference_csv', export_ok, http=exported.status_code)
                    after = reference(snapshot_sql)
                    check(prefix + 'business_rows_unchanged', canonical(after, numeric=(0, 2), dates=(3,)) == snapshots[ds_id])
                except Exception as error:
                    check(prefix + 'execution', False, error_type=type(error).__name__)
            baseline = snapshots.get('mysql-main')
            check('all_six_demo_snapshots_identical', bool(baseline) and len(snapshots) == 6 and all(rows == baseline for rows in snapshots.values()))
        finally:
            client.post('/api/v1/auth/logout', json={'refresh_token': tokens['refresh_token']})
    report['passed'] = sum(item['passed'] for item in checks)
    report['failed'] = len(checks) - report['passed']
    report['status'] = 'failed' if report['failed'] else 'passed'
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ready-file', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--skip-model', action='store_true')
    args = parser.parse_args()
    try:
        report = verify(args.ready_file, include_model=not args.skip_model)
    except Exception as error:
        report = {'status': 'failed', 'error_type': type(error).__name__}
    write_report(args.output, report)
    print(json.dumps({key: report.get(key) for key in ('status', 'passed', 'failed', 'error_type')}, ensure_ascii=False))
    for item in report.get('checks', []):
        print(('PASS ' if item['passed'] else 'FAIL ') + item['name'])
    raise SystemExit(0 if report['status'] == 'passed' else 1)
