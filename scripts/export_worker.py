"""Redis export worker for EXPORT_EXECUTION_MODE=redis."""
import logging
import asyncio
from app.config import settings
from app.datasources import get_datasource
from app.export_queue import dequeue_export, enqueue_dead_letter
from app.export_store import get_job_payload, update_job, recover_stale_jobs
from app.exporter import write_csv
from app.identity_store import get_user_by_id
from app.guardrails import QueryError
from app.services.export_execution_service import execute_export_query


async def _governed_execute(job: dict):
    # Import the application factory lazily; never run an ASGI server here.
    from app.main import get_query_application_service

    identity = {
        'subject': str(job.get('user_id') or 'local-dev'),
        'tenant_id': job.get('tenant_id'),
        'roles': [] if settings.auth_enabled else ['analyst'],
    }
    return await execute_export_query(
        sql=job['sql'], params=job['params'], datasource_id=job['datasource_id'],
        identity=identity, execute_query=get_query_application_service().execute,
        load_user=get_user_by_id, auth_enabled=settings.auth_enabled,
    )

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

def process(job_id: str) -> None:
    job = get_job_payload(job_id)
    if not job or job["status"] != "queued":
        return
    update_job(job_id, status="running")
    last_error = None
    for attempt in range(settings.export_max_retries + 1):
        try:
            datasource = get_datasource(job["datasource_id"])
            if not datasource:
                raise RuntimeError("数据源不存在")
            columns, rows = asyncio.run(_governed_execute(job))
            path, count = write_csv(columns, rows, settings.export_dir)
            update_job(job_id, status="completed", file_path=path, row_count=count)
            return
        except Exception as exc:
            last_error = exc
            if isinstance(exc, QueryError):
                break
            if attempt < settings.export_max_retries:
                logging.warning("export job %s attempt %s failed; retrying", job_id, attempt + 1)
    logging.exception("export job %s failed after retries", job_id)
    error = last_error.code if isinstance(last_error, QueryError) else 'E_EXPORT_FAILED'
    update_job(job_id, status="failed", error_message=error)
    try:
        enqueue_dead_letter(settings.redis_url, job_id, error)
    except Exception:
        logging.exception("failed to write dead-letter record for %s", job_id)

def main() -> None:
    if settings.export_execution_mode != "redis":
        raise SystemExit("EXPORT_EXECUTION_MODE 必须设置为 redis")
    try:
        recovered = recover_stale_jobs()
        logging.info("export worker started; recovered %s stale jobs", recovered)
    except Exception:
        logging.exception("stale job recovery failed")
    while True:
        job_id = dequeue_export(settings.redis_url, timeout=5)
        if job_id:
            process(job_id)

if __name__ == "__main__":
    main()
