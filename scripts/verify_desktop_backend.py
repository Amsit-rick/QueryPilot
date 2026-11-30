"""Smoke a built backend using only temporary simulated data and no model call."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from urllib.request import ProxyHandler, Request, build_opener


def verify(executable: Path, *, source: bool = False) -> dict:
    executable = executable.resolve(strict=True)
    opener = build_opener(ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix='querypilot-desktop-smoke-') as directory:
        root = Path(directory)
        config = root / 'desktop.env'
        config.write_text('AUTH_ENABLED=false\nDATABASE_BACKEND=sqlite\nDEFAULT_DATASOURCE=sqlite-demo\nMODEL_API_KEY=\nMETRICS_TOKEN=\n', encoding='utf-8')
        ready = root / 'ready.json'
        log = root / 'backend.log'
        with log.open('wb') as output:
            prefix = [sys.executable, '-m', 'app.desktop_runtime'] if source else [str(executable)]
            process = subprocess.Popen(
                [*prefix, '--env-file', str(config), '--ready-file', str(ready), '--watch-parent-stdin', '--diagnostic-errors'],
                cwd=root, stdin=subprocess.PIPE, stdout=output, stderr=output,
                env={**os.environ, 'PYTHONPATH':str(Path(__file__).resolve().parents[1]), 'PYTHONUTF8':'1'},
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            )
            try:
                deadline = time.monotonic() + 45
                while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.1)
                if not ready.exists():
                    # Only the controlled smoke config is used; no real secrets.
                    raise RuntimeError('packaged backend did not start: ' + log.read_text(encoding='utf-8', errors='replace')[-3500:])
                data = json.loads(ready.read_text())
                assert process.pid in {data['pid'], data['parent_pid']}
                url = data['url']
                with opener.open(url + '/api/v1/desktop/manifest', timeout=5) as response:
                    manifest = json.load(response)
                assert manifest['product'] == 'query-pilot' and manifest['web_ui_available'] is True
                with opener.open(url + '/workspace', timeout=5) as response:
                    assert b'query-pilot-api-base' in response.read()
                request = Request(url + '/api/v1/query', data=json.dumps({
                    'question':'统计各区域销售额', 'datasource':'sqlite-demo',
                    'sql':'SELECT region, SUM(amount) AS total_amount FROM sales WHERE amount > :threshold AND region <> :excluded GROUP BY region',
                    'params':{'threshold':0,'excluded':''},
                }).encode(), headers={'Content-Type':'application/json'})
                with opener.open(request, timeout=30) as response:
                    result = json.load(response)
                if result.get('error') or not result.get('rows'):
                    trace = root / 'data/agent-trace.jsonl'
                    stages = trace.read_text(encoding='utf-8')[-5000:] if trace.is_file() else 'no trace stages'
                    diagnostics = '\n'.join(line for line in log.read_text(encoding='utf-8', errors='replace').splitlines() if line.startswith('DESKTOP_DIAGNOSTIC'))[-4000:]
                    raise RuntimeError(f'controlled smoke query failed: {result}; stages: {stages}; locations: {diagnostics}')
                rows = result['row_count']
                denied = Request(url + '/api/v1/query', data=json.dumps({
                    'question':'拒绝写入测试', 'datasource':'sqlite-demo', 'sql':'DELETE FROM sales',
                }).encode(), headers={'Content-Type':'application/json'})
                with opener.open(denied, timeout=10) as response:
                    rejection = json.load(response)
                assert rejection.get('error',{}).get('code') == 'E_READONLY_VIOLATION', rejection
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            assert not ready.exists(), 'readiness file survived graceful shutdown'
        return {
            'status':'passed', 'scope':('source control' if source else 'Windows packaged backend') + ', temporary SQLite demo, explicit SQL, no LLM',
            'executable':str(Path(sys.executable) if source else executable),
            'sha256':None if source else hashlib.sha256(executable.read_bytes()).hexdigest(),
            'checks':['startup','manifest','same_origin_workspace','sqlite_readonly_query','parameter_binding','unsafe_sql_rejected','parent_pipe_shutdown'],
            'row_count':rows,
        }


def write_report(path: Path, result: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--executable', type=Path, default=Path('desktop/resources/backend/querypilot-backend/querypilot-backend.exe'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--source', action='store_true', help='run source backend as a control experiment')
    args = parser.parse_args()
    try:
        result = verify(args.executable, source=args.source)
    except Exception as error:
        if args.output:
            write_report(args.output, {'status':'failed','error_type':type(error).__name__,'scope':'controlled desktop backend smoke'})
        raise
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        write_report(args.output, result)
    print(text)
