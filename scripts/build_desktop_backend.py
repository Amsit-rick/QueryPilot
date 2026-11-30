"""Build only whitelisted runtime resources; this script never reads .env."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


def build_command(root: Path) -> list[str]:
    if not (root / 'frontend/dist/index.html').is_file():
        raise ValueError('E_DESKTOP_WEB_UI: 请先运行 npm --prefix frontend run build')
    return [
        sys.executable, '-m', 'PyInstaller', '--noconfirm',
        '--distpath', str(root / 'desktop/resources/backend'),
        '--workpath', str(root / 'artifacts/desktop/pyinstaller'),
        str(root / 'desktop/backend.spec'),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='构建 QueryPilot 本机后端（不包含私有配置和业务数据）')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    command = build_command(root)
    if args.dry_run:
        print(subprocess.list2cmdline(command))
        return 0
    subprocess.run(command, cwd=root, check=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
