"""Optional same-origin UI hosting for browsers and the restricted desktop window."""

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse


_RESERVED = {'api', 'health', 'metrics', 'docs', 'redoc', 'openapi.json'}
_ASSET_TYPES = {'.js', '.css', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.ico', '.woff', '.woff2', '.ttf'}
_SAME_ORIGIN = '<meta name="query-pilot-api-base" content="">'


def _build_root(directory: str) -> Path | None:
    if not str(directory).strip():
        return None
    root = Path(directory).resolve()
    index = root / 'index.html'
    if not root.is_dir() or not index.is_file() or not index.resolve().is_relative_to(root):
        return None
    return root


def install_web_ui(app: FastAPI, directory: Callable[[], str]) -> None:
    """Register last, after API routes; unconfigured hosting stays disabled."""

    @app.get('/api/v1/desktop/manifest', include_in_schema=False)
    def desktop_manifest():
        return {
            'product': 'query-pilot', 'desktop_protocol': 1,
            'web_ui_available': _build_root(directory()) is not None,
            'workspace_path': '/workspace',
        }

    @app.get('/{ui_path:path}', include_in_schema=False)
    def desktop_document(ui_path: str):
        root = _build_root(directory())
        parts = Path(ui_path).parts
        if root is None or (parts and parts[0] in _RESERVED):
            raise HTTPException(404, 'Not Found')
        if '\\' in ui_path or any(part.startswith('.') for part in parts):
            raise HTTPException(404, 'Not Found')
        target = (root / ui_path).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404, 'Not Found')
        if target.is_file() and target.suffix.lower() in _ASSET_TYPES:
            return FileResponse(target, headers={'Cache-Control': 'no-cache'})
        if Path(ui_path).suffix or (parts and parts[0] == 'assets'):
            raise HTTPException(404, 'Not Found')
        return HTMLResponse(
            _SAME_ORIGIN + '\n' + (root / 'index.html').read_text(encoding='utf-8'),
            headers={'Cache-Control': 'no-store'},
        )
