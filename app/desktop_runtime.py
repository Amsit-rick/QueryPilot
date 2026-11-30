"""Owned local backend entrypoint. No credentials are accepted on the command line."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import secrets
import socket
import shutil
import sys
import threading
from collections.abc import MutableMapping
from uuid import uuid4


def prepare_local_runtime_environment(values: MutableMapping[str, str] | None = None) -> bool:
    """Supply an in-memory metrics credential for the owned loopback backend.

    Match the local CMD launcher's missing-token behavior without writing .env
    or weakening authentication. Explicit values, including invalid short ones,
    remain subject to the normal production configuration guard.
    """
    environment = os.environ if values is None else values
    auth_enabled = environment.get('AUTH_ENABLED', '').strip().lower() in {'true', '1', 'yes', 'on', 't', 'y'}
    if auth_enabled and not environment.get('METRICS_TOKEN', '').strip():
        environment['METRICS_TOKEN'] = secrets.token_urlsafe(32)
        return True
    return False


def diagnostic_trace(frame, event, arg):
    """Opt-in code locations only: never print exception text, args or locals."""
    if event == 'exception' and str(frame.f_globals.get('__name__', '')).startswith('app.'):
        error_type, error, _traceback = arg
        if error_type not in {StopIteration, StopAsyncIteration, GeneratorExit}:
            name = getattr(error, 'name', '') if isinstance(error, ModuleNotFoundError) else ''
            dependency = name if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]{0,120}', str(name)) else ''
            print(f'DESKTOP_DIAGNOSTIC {error_type.__name__} {Path(frame.f_code.co_filename).name}:{frame.f_lineno} dependency={dependency}', file=sys.stderr)
    return diagnostic_trace


def validate_paths(env_file: Path, web_ui: Path, ready_file: Path) -> None:
    if not env_file.is_file():
        raise ValueError('E_DESKTOP_CONFIG: 请选择已有的后端配置文件')
    if not (web_ui / 'index.html').is_file():
        raise ValueError('E_DESKTOP_WEB_UI: 缺少前端构建，请先构建网页资源')
    if ready_file.exists() or ready_file.resolve() == env_file.resolve():
        raise ValueError('E_DESKTOP_READY: 启动握手文件已存在，拒绝覆盖')


def bind_loopback() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(('127.0.0.1', 0))
        listener.listen(128)
        listener.setblocking(False)
        return listener
    except BaseException:
        listener.close()
        raise


def seed_public_defaults(resources: Path, working_dir: Path) -> None:
    defaults = resources / 'runtime-defaults'
    if not defaults.is_dir():
        return
    names = ('datasources.json', 'catalog.json', 'access_policy.json')
    if any(not (defaults / name).is_file() for name in names):
        raise ValueError('E_DESKTOP_RESOURCES: 缺少公开运行资源')
    target = working_dir / 'data'
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        source = defaults / name
        try:
            with (target / name).open('xb') as output, source.open('rb') as input_file:
                shutil.copyfileobj(input_file, output)
        except FileExistsError:
            pass


def publish_ready(path: Path, url: str, *, pid: int, parent_pid: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps({
            'desktop_protocol': 1, 'url': url, 'pid': pid,
            'parent_pid': os.getppid() if parent_pid is None else parent_pid,
        }), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def remove_owned_ready(path: Path, *, pid: int) -> None:
    try:
        if json.loads(path.read_text(encoding='utf-8')).get('pid') == pid:
            path.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError, AttributeError):
        pass


async def _serve(app, ready_file: Path, *, watch_parent_stdin: bool = False) -> None:
    import uvicorn

    listener = bind_loopback()
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, access_log=False))
    if watch_parent_stdin:
        loop = asyncio.get_running_loop()

        def parent_closed():
            try:
                sys.stdin.buffer.read(1)
            finally:
                try:
                    loop.call_soon_threadsafe(setattr, server, 'should_exit', True)
                except RuntimeError:
                    pass

        # The desktop owns the pipe's only writer. EOF also handles a crashed
        # launcher and Windows virtualenv redirectors without global PID killing.
        threading.Thread(target=parent_closed, daemon=True).start()
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError('E_DESKTOP_BACKEND_STARTUP')
            await asyncio.sleep(0.025)
        publish_ready(ready_file, f'http://127.0.0.1:{port}', pid=os.getpid())
        await task
    finally:
        server.should_exit = True
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        listener.close()
        remove_owned_ready(ready_file, pid=os.getpid())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='QueryPilot 本机后端；保留配置中的认证和数据访问策略')
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--ready-file', type=Path, required=True)
    parser.add_argument('--watch-parent-stdin', action='store_true')
    parser.add_argument('--diagnostic-errors', action='store_true', help='log code locations and exception types only, without payloads')
    resource_root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    default_ui = resource_root / ('web-ui' if getattr(sys, 'frozen', False) else 'frontend/dist')
    parser.add_argument('--web-ui-dir', type=Path, default=default_ui)
    args = parser.parse_args(argv)
    env_file = args.env_file.resolve()
    web_ui = args.web_ui_dir.resolve()
    ready_file = args.ready_file.resolve()
    try:
        validate_paths(env_file, web_ui, ready_file)
        # The config file is explicitly chosen by the user. Its relative paths
        # keep their existing meaning; no private config is copied into a bundle.
        from dotenv import load_dotenv
        os.chdir(env_file.parent)
        load_dotenv(env_file, override=True, encoding='utf-8-sig')
        prepare_local_runtime_environment()
        seed_public_defaults(resource_root, env_file.parent)
        os.environ['WEB_UI_DIR'] = str(web_ui)
        if args.diagnostic_errors:
            sys.settrace(diagnostic_trace)
            threading.settrace(diagnostic_trace)
        from app.main import app
        asyncio.run(_serve(app, ready_file, watch_parent_stdin=args.watch_parent_stdin))
        return 0
    except (Exception, SystemExit):
        # Do not return raw configuration, driver or model errors to the shell UI.
        print('E_DESKTOP_BACKEND_STARTUP: 本机后端未能启动，请核对配置、依赖与服务状态。', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
