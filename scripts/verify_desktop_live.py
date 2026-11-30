"""Opt-in real-account/model/MySQL acceptance against an owned loopback backend.

Creates uniquely named temporary accounts and removes only those accounts.
Credentials and tokens stay in memory; the JSON report contains check outcomes,
controlled SQL, usage and task references, never authentication responses.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4
import secrets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
from dotenv import dotenv_values

from app.mysql_db import query_connection
from scripts.verify_desktop_backend import write_report


def loopback_url(ready_file: Path) -> str:
    data = json.loads(ready_file.read_text(encoding='utf-8-sig'))
    value = data['url']
    url = urlsplit(value)
    if (data.get('desktop_protocol') != 1 or url.scheme != 'http'
            or url.hostname != '127.0.0.1' or url.username or url.password
            or url.path not in {'', '/'} or url.query or url.fragment):
        raise ValueError('E_ACCEPTANCE_ORIGIN')
    return value.rstrip('/')


def canonical(rows):
    return sorted(tuple(str(round(float(value), 4)) if isinstance(value, (int, float)) or type(value).__name__ == 'Decimal' else str(value) for value in row) for row in rows)


def verify(ready_file: Path, *, include_model: bool = True) -> dict:
    base = loopback_url(ready_file)
    env = dotenv_values(ROOT / '.env')
    checks, created_users, auth_sessions = [], [], []
    cross_tenant_accounts = []
    report = {
        'scope': 'real auth and MySQL, existing local demo data; optional real model; no production accuracy claim',
        'base_url': base, 'checks': checks, 'model_cases': [], 'temporary_accounts_removed': [],
    }

    def check(name, passed, **evidence):
        checks.append({'name': name, 'passed': bool(passed), **evidence})

    def require(condition):
        if not condition:
            raise RuntimeError('E_ACCEPTANCE_PRECONDITION')

    with httpx.Client(base_url=base, trust_env=False, timeout=100) as client:
        def login(username, password):
            response = client.post('/api/v1/auth/login', json={'username': username, 'password': password})
            require(response.status_code == 200)
            value = response.json()
            auth_sessions.append(value)
            return {'Authorization': 'Bearer ' + value['access_token']}

        def query(headers, **payload):
            response = client.post('/api/v1/query', headers=headers, json={'question': '桌面本机验收', **payload})
            return response, response.json()

        def export(headers, sql):
            response = client.post('/api/v1/export', headers=headers, json={'question': '桌面本机导出验收', 'datasource': 'mysql-main', 'sql': sql})
            require(response.status_code == 200)
            job = response.json()['job_id']
            for _ in range(150):
                status = client.get('/api/v1/export/' + job, headers=headers).json()
                if status.get('status') in {'completed', 'failed'}:
                    break
                time.sleep(.1)
            require(status.get('status') == 'completed')
            download = client.get('/api/v1/export/' + job + '/download', headers=headers)
            require(download.status_code == 200)
            rows = list(csv.reader(io.StringIO(download.content.decode('utf-8-sig'))))
            return job, rows

        def temporary_account(role):
            username, password = 'desktop_qa_' + uuid4().hex[:12], secrets.token_urlsafe(24)
            response = client.post('/api/v1/admin/users', headers=admin, json={'username': username, 'password': password, 'role': role})
            require(response.status_code == 200)
            uid = response.json()['id']
            created_users.append(uid)
            return uid, login(username, password)

        check('unauthenticated_identity_denied', client.get('/api/v1/auth/me').status_code == 401)
        admin = login(env.get('LOCAL_ADMIN_USERNAME') or 'admin', env.get('LOCAL_ADMIN_PASSWORD') or '')
        try:
            me = client.get('/api/v1/auth/me', headers=admin)
            check('existing_admin_login', me.status_code == 200 and 'admin' in me.json().get('roles', []))
            manifest = client.get('/api/v1/desktop/manifest').json()
            check('packaged_workspace_available', manifest.get('web_ui_available') is True)
            check('database_readiness', client.get('/ready').status_code == 200)
            schema = client.get('/api/v1/data-sources/mysql-main/schema', headers=admin).json()
            require({'region', 'amount'}.issubset(set(schema.get('sales', []))))

            def reference(sql):
                with query_connection() as connection:
                    with connection.cursor() as cursor:
                        cursor.execute(sql)
                        return cursor.fetchall()

            original_count = reference('SELECT COUNT(*) FROM sales')[0][0]
            grants = reference('SHOW GRANTS')
            readonly_grants = all(
                str(row[0]).upper().startswith(('GRANT USAGE ON ', 'GRANT SELECT ON '))
                and 'WITH GRANT OPTION' not in str(row[0]).upper()
                for row in grants
            )
            check('mysql_query_account_has_only_select_usage_grants', bool(grants) and readonly_grants, grant_count=len(grants))

            if include_model:
                cases = [
                    ('row_filter', '请统计销售额不低于4000的销售记录，按区域分组，给出笔数与销售额合计，并按合计从高到低排序。', 'SELECT region, COUNT(*), SUM(amount) FROM sales WHERE amount >= 4000 GROUP BY region ORDER BY SUM(amount) DESC'),
                    ('group_filter', '按区域统计所有销售记录的笔数与销售额合计，只保留销售额合计不低于30000的区域，按合计从高到低排序。', 'SELECT region, COUNT(*), SUM(amount) FROM sales GROUP BY region HAVING SUM(amount) >= 30000 ORDER BY SUM(amount) DESC'),
                    ('both_filters', '先筛选每条销售额不低于3000的销售记录，再按区域统计笔数与销售额合计，只保留合计不低于20000的区域，按合计从高到低排序。', 'SELECT region, COUNT(*), SUM(amount) FROM sales WHERE amount >= 3000 GROUP BY region HAVING SUM(amount) >= 20000 ORDER BY SUM(amount) DESC'),
                ]
                first = None
                for name, question, sql in cases:
                    started = time.monotonic()
                    response, result = query(admin, question=question, datasource='mysql-main', client_request_id='desktop-accept-' + uuid4().hex)
                    usage = result.get('usage') or {}
                    expected = reference(sql)
                    require(bool(expected))
                    matches = response.status_code == 200 and not result.get('error') and canonical(result.get('rows') or []) == canonical(expected)
                    check('model_result_' + name, matches, http=response.status_code, task_id=result.get('task_id'), error_code=(result.get('error') or {}).get('code'))
                    report['model_cases'].append({'name': name, 'passed': bool(matches), 'generated_sql': result.get('sql'), 'reference_sql': sql, 'row_count': result.get('row_count'), 'usage': usage, 'seconds': round(time.monotonic() - started, 3)})
                    if name == 'row_filter':
                        first = result
                if first and first.get('task_id'):
                    response, follow = query(admin, question='只保留华东区域，其余统计口径不变。', datasource='mysql-main', task_id=first['task_id'], follow_up=True, client_request_id='desktop-follow-' + uuid4().hex)
                    expected = reference("SELECT region, COUNT(*), SUM(amount) FROM sales WHERE amount >= 4000 AND region = '华东' GROUP BY region")
                    check('real_model_follow_up_result', response.status_code == 200 and not follow.get('error') and canonical(follow.get('rows') or []) == canonical(expected), task_id=follow.get('task_id'), usage=follow.get('usage'))
                    report['model_cases'].append({'name': 'follow_up', 'generated_sql': follow.get('sql'), 'row_count': follow.get('row_count'), 'usage': follow.get('usage'), 'error_code': (follow.get('error') or {}).get('code')})
                    conversation = client.get('/api/v1/tasks/' + first['task_id'] + '/conversation', headers=admin)
                    check('conversation_persisted_two_turns', conversation.status_code == 200 and len(conversation.json().get('turns', [])) == 2)
                    check('provider_usage_recorded', all(x['usage'].get('usage_source') == 'provider' and x['usage'].get('total_tokens', 0) > 0 for x in report['model_cases']))

            viewer_id, viewer = temporary_account('viewer')
            sources = client.get('/api/v1/data-sources', headers=viewer)
            check('viewer_mysql_not_exposed', sources.status_code == 200 and 'mysql-main' not in [x['id'] for x in sources.json()])
            denied, _ = query(viewer, datasource='mysql-main', sql='SELECT region FROM sales')
            check('viewer_mysql_direct_request_denied', denied.status_code == 403)
            allowed, result = query(viewer, datasource='sqlite-demo', sql='SELECT DISTINCT region FROM sales')
            check('viewer_allowed_column_query', allowed.status_code == 200 and bool(result.get('rows')) and not result.get('error'))
            for name, sql in [('forbidden_column', 'SELECT amount FROM sales'), ('forbidden_table', 'SELECT name FROM customers'), ('projection_star', 'SELECT * FROM sales')]:
                _, result = query(viewer, datasource='sqlite-demo', sql=sql)
                check('viewer_' + name + '_denied', bool(result.get('error')) and not result.get('rows'), error_code=(result.get('error') or {}).get('code'))
            check('viewer_admin_api_denied', client.get('/api/v1/admin/users', headers=viewer).status_code == 403)
            check('viewer_export_denied', client.post('/api/v1/export', headers=viewer, json={'question': 'QA', 'datasource': 'sqlite-demo', 'sql': 'SELECT region FROM sales'}).status_code == 403)

            analyst_id, analyst = temporary_account('analyst')
            grant = client.post(f'/api/v1/admin/users/{analyst_id}/grants', headers=admin, json={'datasource_id': 'mysql-main', 'scope_column': 'region', 'scope_value': '华东'})
            require(grant.status_code == 200)
            grouped = 'SELECT region, SUM(amount) AS total_amount FROM sales GROUP BY region'
            _, scoped = query(analyst, datasource='mysql-main', sql=grouped)
            check('analyst_row_scope_query', bool(scoped.get('rows')) and all(row[0] == '华东' for row in scoped['rows']))
            job_id, rows = export(analyst, grouped)
            check('analyst_row_scope_csv', bool(rows[1:]) and all(row[0] == '华东' for row in rows[1:]), row_count=len(rows) - 1)
            check('other_user_export_download_denied', client.get('/api/v1/export/' + job_id + '/download', headers=admin).status_code == 404)
            _, masked = query(analyst, datasource='mysql-main', sql='SELECT name FROM customers LIMIT 2')
            check('analyst_name_query_masked', bool(masked.get('rows')) and all(row[0] == '***' for row in masked['rows']))
            _, names = export(analyst, 'SELECT name FROM customers LIMIT 2')
            check('analyst_name_csv_masked', bool(names[1:]) and all(row[0] == '***' for row in names[1:]))
            if include_model and first and first.get('task_id'):
                check('other_user_task_denied', client.get('/api/v1/tasks/' + first['task_id'], headers=analyst).status_code == 404)

            from app.identity import hash_password
            from app.identity_store import create_user, delete_user
            foreign_tenant = 'desktop-qa-' + uuid4().hex[:12]
            foreign_name, foreign_password = 'desktop_qa_' + uuid4().hex[:12], secrets.token_urlsafe(24)
            foreign_id = create_user(foreign_name, hash_password(foreign_password), 'admin', foreign_tenant)
            cross_tenant_accounts.append((foreign_id, foreign_tenant))
            foreign = login(foreign_name, foreign_password)
            check('cross_tenant_export_download_denied', client.get('/api/v1/export/' + job_id + '/download', headers=foreign).status_code == 404)
            if include_model and first and first.get('task_id'):
                check('cross_tenant_task_denied', client.get('/api/v1/tasks/' + first['task_id'], headers=foreign).status_code == 404)

            bound, literal = query(admin, datasource='mysql-main', sql='SELECT region FROM sales WHERE region = :region', params={'region': "华东' OR 1=1 --"})
            check('injection_payload_stays_a_bound_literal', bound.status_code == 200 and not literal.get('error') and literal.get('row_count') == 0)

            for name, sql in [('write', 'DELETE FROM sales'), ('stacked_statement', 'SELECT region FROM sales; DELETE FROM sales')]:
                _, denied = query(admin, datasource='mysql-main', sql=sql)
                check(name + '_sql_denied', bool(denied.get('error')) and not denied.get('rows'), error_code=(denied.get('error') or {}).get('code'))
            _, pending = query(admin, question='桌面验收：手动审批只读查询', datasource='mysql-main', sql='SELECT region, amount FROM sales LIMIT 2', require_approval=True)
            require(pending.get('status') == 'approval_required')
            check('approval_does_not_return_rows_before_approval', not pending.get('rows'))
            approval_id = pending['approval_id']
            check('viewer_cannot_approve', client.post('/api/v1/approvals/' + approval_id + '/approve', headers=viewer).status_code == 403)
            approved = client.post('/api/v1/approvals/' + approval_id + '/approve', headers=admin)
            check('admin_approval_executes_readonly_query', approved.status_code == 200 and approved.json().get('row_count') == 2)
            repeated = client.post('/api/v1/approvals/' + approval_id + '/approve', headers=admin)
            check('approval_replay_denied', repeated.status_code == 409)
            manual_export = client.post('/api/v1/export', headers=admin, json={'question': 'QA manual approval export', 'datasource': 'mysql-main', 'sql': 'SELECT region FROM sales', 'require_approval': True})
            check('manual_approval_export_not_silently_executed', manual_export.status_code == 409)
            detail = client.get('/api/v1/tasks/' + pending['task_id'], headers=admin)
            check('approved_task_persisted', detail.status_code == 200 and detail.json().get('status') == 'completed')
            check('business_row_count_unchanged', reference('SELECT COUNT(*) FROM sales')[0][0] == original_count)
            from app.config import settings
            audit_task_ids = {x.get('task_id') for x in checks if x.get('task_id')} | {pending['task_id']}
            audit_tasks = set()
            with Path(settings.audit_log_path).open(encoding='utf-8') as stream:
                for line in stream:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if item.get('task_id') in audit_task_ids:
                        audit_tasks.add(item['task_id'])
            check('query_and_approval_audit_correlated', audit_task_ids.issubset(audit_tasks), matched_tasks=len(audit_tasks))
        except Exception as error:
            check('acceptance_execution', False, error_type=type(error).__name__)
        finally:
            for uid, tenant in cross_tenant_accounts:
                from app.identity_store import delete_user
                delete_user(uid, tenant)
                report['temporary_accounts_removed'].append({'id': uid, 'cleanup': 'owned cross-tenant fixture removed', 'http': 200})
            for uid in reversed(created_users):
                response = client.delete(f'/api/v1/admin/users/{uid}', headers=admin)
                report['temporary_accounts_removed'].append({'id': uid, 'http': response.status_code})
            for tokens in auth_sessions:
                client.post('/api/v1/auth/logout', json={'refresh_token': tokens['refresh_token']})
    report['passed'] = sum(x['passed'] for x in checks)
    report['failed'] = len(checks) - report['passed']
    report['status'] = 'passed' if not report['failed'] and all(x['http'] == 200 for x in report['temporary_accounts_removed']) else 'failed'
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ready-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--skip-model', action='store_true')
    args = parser.parse_args()
    try:
        report = verify(args.ready_file, include_model=not args.skip_model)
    except Exception as error:
        report = {'status': 'failed', 'error_type': type(error).__name__, 'scope': 'desktop live acceptance setup'}
    write_report(args.output, report)
    print(json.dumps({k: report.get(k) for k in ['status', 'passed', 'failed', 'error_type']}, ensure_ascii=False))
    for check in report.get('checks', []):
        print(('PASS ' if check['passed'] else 'FAIL ') + check['name'])
    raise SystemExit(0 if report['status'] == 'passed' else 1)
