from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.desktop_web_ui import install_web_ui


@pytest.fixture
def ui(tmp_path):
    (tmp_path / 'index.html').write_text('<div id="app"></div>', encoding='utf-8')
    (tmp_path / 'assets').mkdir()
    (tmp_path / 'assets' / 'app.js').write_text('export const ready = true', encoding='utf-8')
    (tmp_path / '.env').write_text('MODEL_API_KEY=must-not-leak', encoding='utf-8')
    return tmp_path


def client_for(directory):
    app = FastAPI()

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    install_web_ui(app, lambda: directory)
    return TestClient(app)


def test_manifest_reports_unconfigured_ui_without_local_paths():
    response = client_for('').get('/api/v1/desktop/manifest')
    assert response.status_code == 200
    assert response.json() == {
        'product': 'query-pilot', 'desktop_protocol': 1,
        'web_ui_available': False, 'workspace_path': '/workspace',
    }
    assert client_for('').get('/workspace').status_code == 404


@pytest.mark.parametrize('path', ['/', '/workspace', '/tasks/example', '/admin/skills'])
def test_spa_deep_links_have_same_origin_marker(ui, path):
    response = client_for(str(ui)).get(path)
    assert response.status_code == 200
    assert '<meta name="query-pilot-api-base" content="">' in response.text
    assert '<div id="app">' in response.text
    assert response.headers['cache-control'] == 'no-store'


def test_manifest_requires_a_real_frontend_build(ui):
    client = client_for(str(ui))
    assert client.get('/api/v1/desktop/manifest').json()['web_ui_available'] is True
    (ui / 'index.html').unlink()
    assert client.get('/api/v1/desktop/manifest').json()['web_ui_available'] is False


def test_static_assets_and_existing_api_are_preserved(ui):
    client = client_for(str(ui))
    assert client.get('/assets/app.js').status_code == 200
    assert client.get('/health').json() == {'status': 'ok'}
    assert client.get('/api/v1/missing').status_code == 404
    assert client.post('/workspace').status_code == 405


@pytest.mark.parametrize('path', ['/.env', '/assets/missing.js', '/assets/../.env', '/api/missing', '/metrics', '/unknown.json'])
def test_spa_does_not_serve_secrets_or_hide_missing_resources(ui, path):
    response = client_for(str(ui)).get(path)
    assert response.status_code == 404
    assert 'must-not-leak' not in response.text


def test_symlink_assets_cannot_escape_the_build(ui, tmp_path_factory):
    outside = tmp_path_factory.mktemp('outside') / 'secret.js'
    outside.write_text('private-data', encoding='utf-8')
    try:
        (ui / 'assets' / 'link.js').symlink_to(outside)
    except OSError:
        pytest.skip('symlink privilege unavailable')
    assert client_for(str(ui)).get('/assets/link.js').status_code == 404


def test_real_application_exposes_manifest_and_keeps_auth_routes(monkeypatch, ui):
    from app.config import settings
    from app.main import app
    monkeypatch.setattr(settings, 'web_ui_dir', str(ui))
    client = TestClient(app)
    assert client.get('/api/v1/desktop/manifest').json()['web_ui_available'] is True
    assert client.get('/workspace').status_code == 200
    assert client.post('/api/v1/auth/refresh').status_code == 401
