# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

root = Path(SPECPATH).parent
datas = [(str(root / 'frontend' / 'dist'), 'web-ui')]
# Explicit public runtime defaults; never collect a whole data/project directory.
for name in ('datasources.json', 'catalog.json', 'access_policy.json'):
    datas.append((str(root / 'data' / name), 'runtime-defaults'))
for distribution in ('mcp', 'langgraph', 'langchain-core', 'langchain-openai', 'sqlglot'):
    datas += copy_metadata(distribution)

# python-oracledb Thin imports these from its compiled crypto implementation.
# They are not visible to Python bytecode analysis or an app-only collection.
oracle_crypto_imports = [
    'cryptography.x509',
    'cryptography.hazmat.primitives.hashes',
    'cryptography.hazmat.primitives.serialization',
    'cryptography.hazmat.primitives.ciphers.algorithms',
    'cryptography.hazmat.primitives.ciphers.modes',
    'cryptography.hazmat.primitives.ciphers.aead',
    'cryptography.hazmat.primitives.asymmetric.ec',
    'cryptography.hazmat.primitives.asymmetric.padding',
    'cryptography.hazmat.primitives.kdf.pbkdf2',
]

analysis = Analysis(
    [str(root / 'scripts' / 'desktop_backend_entry.py')], pathex=[str(root)],
    # SQLGlot resolves dialects with importlib; static analysis misses them.
    binaries=[], datas=datas, hiddenimports=collect_submodules('app') + collect_submodules('sqlglot.dialects') + oracle_crypto_imports,
    excludes=['tkinter', 'matplotlib', 'IPython', 'notebook', 'pytest'],
)
pyz = PYZ(analysis.pure)
executable = EXE(
    pyz, analysis.scripts, [], exclude_binaries=True, name='querypilot-backend',
    debug=False, strip=False, upx=False, console=True,
)
collection = COLLECT(executable, analysis.binaries, analysis.datas, strip=False, upx=False, name='querypilot-backend')
