"""Export only rows returned by the governed query application boundary."""
from collections.abc import Awaitable, Callable

from app.guardrails import QueryError
from app.rbac import authorize
from app.schemas.queries import ExportRequest, QueryRequest


def resolve_export_source(request: ExportRequest, identity: dict, load_detail: Callable) -> dict:
    if not request.task_id and not request.result_trace_id:
        return {'sql': request.sql or '', 'params': dict(request.params), 'datasource': request.datasource}
    if not request.task_id or not request.result_trace_id or request.sql or request.params:
        raise QueryError('E_EXPORT_REFERENCE', '请提供完整的任务/轮次引用，且不能同时覆盖 SQL 或参数')
    try:
        detail = load_detail(task_id=request.task_id, tenant_id=identity.get('tenant_id', 'default'), owner_id=str(identity.get('subject', '')))
    except LookupError as error:
        raise QueryError('E_EXPORT_RESULT_NOT_FOUND', '结果不存在或无权访问') from error
    for artifact in detail.get('artifacts', []):
        kind = artifact.get('kind') if isinstance(artifact, dict) else artifact.kind
        metadata = artifact.get('metadata', {}) if isinstance(artifact, dict) else artifact.metadata
        receipt = metadata.get('_export_execution', {})
        if kind != 'table' or receipt.get('trace_id') != request.result_trace_id:
            continue
        datasource = receipt.get('datasource_id')
        if request.datasource and request.datasource != datasource:
            raise QueryError('E_EXPORT_REFERENCE', '结果引用与数据源不一致')
        return {'sql': receipt['sql'], 'params': dict(receipt.get('params') or {}), 'datasource': datasource}
    raise QueryError('E_EXPORT_RESULT_NOT_FOUND', '未找到可导出的成功结果；旧历史记录请重新查询后再导出')


async def execute_export_query(
    *, sql: str, params: dict, datasource_id: str, identity: dict,
    execute_query: Callable[[QueryRequest, dict], Awaitable[dict]],
    load_user: Callable[[int], dict | None], auth_enabled: bool,
) -> tuple[list, list]:
    current = dict(identity)
    subject = str(current.get('subject', ''))
    if auth_enabled and subject.isdigit():
        user = load_user(int(subject))
        if not user or not user.get('is_active') or user.get('tenant_id') != current.get('tenant_id'):
            raise QueryError('E_EXPORT_IDENTITY', '导出账号不存在、已停用或租户不匹配')
        current['roles'] = [user['role']]
    authorize(current, 'export')
    # A new query task is intentional: permission/grants/cost/approval are
    # checked again at execution, including after a queue wait or role change.
    result = await execute_query(QueryRequest(
        question='导出已提交的只读查询结果', sql=sql, params=params,
        datasource=datasource_id,
    ), current)
    if result.get('status') == 'approval_required':
        raise QueryError('E_EXPORT_APPROVAL_REQUIRED', '导出查询需要审批，未生成文件')
    if isinstance(result.get('error'), dict):
        raise QueryError('E_EXPORT_QUERY_DENIED', '导出查询未通过受治理查询链路')
    columns, rows = result.get('columns'), result.get('rows')
    if not isinstance(columns, list) or not columns or not isinstance(rows, list):
        raise QueryError('E_EXPORT_RESULT', '导出查询未返回可用的表格结果')
    return columns, rows
