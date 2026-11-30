"""Isolated UI test server; auth/query APIs are mocked by Playwright, not this process."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from fastapi import FastAPI
import uvicorn
from app.desktop_web_ui import install_web_ui

app = FastAPI()

# Synthetic readiness for isolated UI contracts; no real database is queried.
@app.get('/ready')
def ready():
    return {'status': 'ready', 'database': {'connected': True}, 'redis': {'required': False}, 'synthetic_fixture': True}

@app.get('/health')
def health():
    return {'status': 'ok'}

install_web_ui(app, lambda: str(root / 'frontend/dist'))
uvicorn.run(app, host='127.0.0.1', port=17844, access_log=False)
