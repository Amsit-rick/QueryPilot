import ast
from pathlib import Path

import pytest

from app.desktop_runtime import seed_public_defaults
from scripts.build_desktop_backend import build_command
from scripts.verify_desktop_backend import write_report


def test_backend_build_requires_built_frontend(tmp_path):
    with pytest.raises(ValueError, match='E_DESKTOP_WEB_UI'):
        build_command(tmp_path)
    (tmp_path / 'frontend/dist').mkdir(parents=True)
    (tmp_path / 'frontend/dist/index.html').write_text('built', encoding='utf-8')
    command = build_command(tmp_path)
    assert 'PyInstaller' in command
    assert str(tmp_path / 'desktop/backend.spec') in command
    assert not any('.env' in part for part in command)


def test_spec_collects_only_known_public_data_not_private_project_dirs():
    root = Path(__file__).resolve().parents[1]
    text = (root / 'desktop/backend.spec').read_text(encoding='utf-8')
    ast.parse(text)
    assert "('datasources.json', 'catalog.json', 'access_policy.json')" in text
    assert "collect_submodules('sqlglot.dialects')" in text
    # Oracle Thin's C extension imports this dependency at runtime, beyond
    # PyInstaller's Python bytecode analysis. A source-only test cannot prove
    # packaged Oracle connectivity; the six-DB installed matrix does that.
    assert "'cryptography.hazmat.primitives.kdf.pbkdf2'" in text
    for forbidden in ['.env', 'demo.db', 'interview-materials', 'copytree', 'data/runtime']:
        assert forbidden not in text


def test_runtime_defaults_never_overwrite_existing_configuration(tmp_path):
    resources = tmp_path / 'resources/runtime-defaults'
    resources.mkdir(parents=True)
    for name in ('datasources.json', 'catalog.json', 'access_policy.json'):
        (resources / name).write_text('{"public":true}', encoding='utf-8')
    working = tmp_path / 'working'
    (working / 'data').mkdir(parents=True)
    policy = working / 'data/access_policy.json'
    policy.write_text('{"existing":"preserve"}', encoding='utf-8')
    seed_public_defaults(resources.parent, working)
    assert policy.read_text() == '{"existing":"preserve"}'
    assert (working / 'data/catalog.json').read_text() == '{"public":true}'


def test_missing_runtime_defaults_do_not_silently_create_partial_files(tmp_path):
    resources = tmp_path / 'runtime-defaults'
    resources.mkdir()
    (resources / 'datasources.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='E_DESKTOP_RESOURCES'):
        seed_public_defaults(tmp_path, tmp_path / 'working')
    assert not (tmp_path / 'working/data/datasources.json').exists()


def test_failed_smoke_report_replaces_previous_success_atomically(tmp_path):
    import json
    report = tmp_path / 'report.json'
    write_report(report, {'status':'passed'})
    write_report(report, {'status':'failed'})
    assert json.loads(report.read_text()) == {'status':'failed'}
    assert len(list(tmp_path.iterdir())) == 1
