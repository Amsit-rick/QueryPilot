"""Generate the project's simple Q icon using only Python's standard library."""
from pathlib import Path
import struct
import zlib


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)


def icon_bytes() -> bytes:
    size = 256
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            dx, dy = x - 124, y - 122
            radius = (dx * dx + dy * dy) ** 0.5
            rounded = (max(abs(x - 127.5) - 79.5, 0) ** 2 + max(abs(y - 127.5) - 79.5, 0) ** 2) <= 48 ** 2
            white = 47 <= radius <= 64 or (147 <= x <= 192 and abs(y - (x + 5)) <= 10)
            rows.extend((246, 250, 249, 255) if white and rounded else (40, 104, 95, 255) if rounded else (0, 0, 0, 0))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(rows), 9)) + chunk(b'IEND', b'')
    return struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(png), 22) + png


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[1] / 'desktop/src-tauri/icons/icon.ico'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(icon_bytes())
    print('Generated desktop/src-tauri/icons/icon.ico')
