"""PyInstaller entrypoint; configuration is selected at runtime, never bundled."""

from app.desktop_runtime import main

if __name__ == '__main__':
    raise SystemExit(main())
