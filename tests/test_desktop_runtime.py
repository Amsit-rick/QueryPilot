import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

import pytest

from app.desktop_runtime import bind_loopback, diagnostic_trace, publish_ready, remove_owned_ready, validate_paths


def test_local_runtime_generates_only_missing_metrics_credentials():
    from app.desktop_runtime import prepare_local_runtime_environment

    first = {'AUTH_ENABLED': 'true', 'METRICS_TOKEN': ''}
    assert prepare_local_runtime_environment(first) is True
    generated = first['METRICS_TOKEN']
    assert len(generated) >= 32
    assert prepare_local_runtime_environment(first) is False
    assert first['METRICS_TOKEN'] == generated
    second = {'AUTH_ENABLED': 'true'}
    assert prepare_local_runtime_environment(second) is True
    assert second['METRICS_TOKEN'] != generated


@pytest.mark.parametrize('value', ['short-but-explicit', 'configured-metrics-token-kept-unchanged'])
def test_local_runtime_preserves_explicit_metrics_values(value):
    from app.desktop_runtime import prepare_local_runtime_environment

    values = {'AUTH_ENABLED': 'true', 'METRICS_TOKEN': value}
    assert prepare_local_runtime_environment(values) is False
    assert values['METRICS_TOKEN'] == value


def test_local_runtime_does_not_enable_auth_or_generate_credentials_when_disabled():
    from app.desktop_runtime import prepare_local_runtime_environment

    values = {'AUTH_ENABLED': 'false'}
    assert prepare_local_runtime_environment(values) is False
    assert values == {'AUTH_ENABLED': 'false'}


def test_runtime_requires_explicit_config_and_real_web_build(tmp_path):
    env = tmp_path / 'desktop.env'
    with pytest.raises(ValueError, match='E_DESKTOP_CONFIG'):
        validate_paths(env, tmp_path / 'ui', tmp_path / 'ready.json')
    env.write_text('MODEL_API_KEY=private-value', encoding='utf-8')
    with pytest.raises(ValueError, match='E_DESKTOP_WEB_UI'):
        validate_paths(env, tmp_path / 'ui', tmp_path / 'ready.json')


def test_ready_file_must_not_overwrite_config_or_existing_files(tmp_path):
    ui = tmp_path / 'ui'
    ui.mkdir()
    (ui / 'index.html').write_text('ui', encoding='utf-8')
    env = tmp_path / 'desktop.env'
    env.write_text('private', encoding='utf-8')
    with pytest.raises(ValueError, match='E_DESKTOP_READY'):
        validate_paths(env, ui, env)
    assert env.read_text() == 'private'


def test_listener_uses_an_os_assigned_loopback_port():
    listener = bind_loopback()
    try:
        host, port = listener.getsockname()
        assert host == '127.0.0.1'
        assert port > 0
        with pytest.raises(OSError):
            other = socket.socket()
            try:
                other.bind((host, port))
            finally:
                other.close()
    finally:
        listener.close()


def test_opt_in_diagnostics_never_print_exception_messages_or_arguments(capsys):
    class Code:
        co_filename = 'app/service.py'
    class Frame:
        f_globals = {'__name__':'app.service'}
        f_code = Code()
        f_lineno = 42
    error = RuntimeError('MODEL_API_KEY=private-secret SQL=private-data')
    diagnostic_trace(Frame(), 'exception', (RuntimeError, error, None))
    output = capsys.readouterr().err
    assert 'RuntimeError' in output and 'service.py:42' in output
    assert 'private' not in output and 'MODEL_API_KEY' not in output


def test_ready_handshake_contains_no_settings_and_cleanup_is_owner_bound(tmp_path):
    ready = tmp_path / 'ready.json'
    publish_ready(ready, 'http://127.0.0.1:12345', pid=123, parent_pid=456)
    assert json.loads(ready.read_text()) == {
        'desktop_protocol': 1, 'url': 'http://127.0.0.1:12345', 'pid': 123, 'parent_pid': 456,
    }
    remove_owned_ready(ready, pid=999)
    assert ready.exists()
    remove_owned_ready(ready, pid=123)
    assert not ready.exists()


@pytest.mark.parametrize('authenticated', [False, True], ids=['unauthenticated-fixture', 'authenticated-no-metrics-config'])
def test_real_child_serves_workspace_on_random_port_without_existing_env(tmp_path, authenticated):
    root = Path(__file__).resolve().parents[1]
    ui = tmp_path / 'ui'
    ui.mkdir()
    (ui / 'index.html').write_text('<div id="app">desktop-smoke</div>', encoding='utf-8')
    env = tmp_path / 'desktop.env'
    env.write_text(
        f'AUTH_ENABLED={str(authenticated).lower()}\nDATABASE_BACKEND=sqlite\nDEFAULT_DATASOURCE=sqlite-demo\nMODEL_API_KEY=\nMETRICS_TOKEN=\n'
        'JWT_SECRET=desktop-test-only-not-a-real-key-0123456789\nMYSQL_PASSWORD=desktop-test-only-password\n',
        encoding='utf-8',
    )
    original_config = env.read_bytes()
    ready = tmp_path / 'ready.json'
    process = subprocess.Popen(
        [sys.executable, '-m', 'app.desktop_runtime', '--env-file', str(env),
         '--web-ui-dir', str(ui), '--ready-file', str(ready), '--watch-parent-stdin'],
        cwd=tmp_path, env={**os.environ, 'PYTHONPATH': str(root), 'PYTHONUTF8': '1'},
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 25
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists(), f'child exited with {process.poll()}'
        data = json.loads(ready.read_text())
        assert process.pid in {data['pid'], data['parent_pid']}
        assert data['url'].startswith('http://127.0.0.1:')
        opener = build_opener(ProxyHandler({}))
        with opener.open(data['url'] + '/api/v1/desktop/manifest', timeout=5) as response:
            assert json.load(response)['web_ui_available'] is True
        with opener.open(data['url'] + '/workspace', timeout=5) as response:
            assert b'desktop-smoke' in response.read()
        if authenticated:
            from urllib.error import HTTPError
            with pytest.raises(HTTPError) as denied:
                opener.open(data['url'] + '/api/v1/auth/me', timeout=5)
            assert denied.value.code == 401
        assert env.read_bytes() == original_config
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        assert not ready.exists(), 'backend must stop and remove its owned readiness file'
