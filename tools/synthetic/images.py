"""합성 이미지 생성·판독 (표준 라이브러리만).

- PNG 는 zlib 로 직접 쓴다.
- JPEG/WebP 는 로컬에 이미 있는 Chrome/Edge 의 headless canvas 로 인코딩한다 (설치·다운로드 없음, 임시 프로필 사용 후 삭제).
- `read_info` 는 파일 앞부분으로 형식과 크기(px)를 읽는다 (테스트·측정용).
그림 내용은 색 그라데이션 + 잡음 + 번호 블록이다. 잡음은 사진과 비슷한 파일 크기를 내기 위한 것이며 실제 인물·장소가 아니다.
"""
from __future__ import annotations

import base64
import json
import os
import random
import re
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

BROWSERS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)

_DIGITS = {  # 3x5 블록 글꼴
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001",
    "8": "111101111101111", "9": "111101111001111",
}


def find_browser() -> str | None:
    env = os.environ.get("CHROME_PATH")
    for p in ([env] if env else []) + list(BROWSERS):
        if p and Path(p).is_file():
            return p
    return None


def _color(seed: int) -> tuple[int, int, int]:
    r = random.Random(seed)
    return r.randrange(40, 196), r.randrange(40, 196), r.randrange(40, 196)


def write_png(path: Path, width: int, height: int, index: int, noise: int = 3) -> None:
    """RGB PNG. 잡음 있는 행 61개를 만들어 섞어 쓴다 (큰 이미지도 몇 초 안에 만들고, zlib 창을 벗어나 압축이 과하지 않다)."""
    rnd = random.Random(index * 7919 + width)
    base = _color(index)
    span = noise * 2 + 1
    pool = []
    for _ in range(61):
        raw = rnd.randbytes(width * 3)
        row = bytearray(width * 3)
        for x in range(width):
            g = (x * 55) // width
            j = x * 3
            row[j] = base[0] + g + raw[j] % span - noise
            row[j + 1] = base[1] + g + raw[j + 1] % span - noise
            row[j + 2] = base[2] + g + raw[j + 2] % span - noise
        pool.append(bytes(row))
    text = str(index)
    cell = max(1, min(width // (len(text) * 4 + 2), height // 7))
    ox, oy = (width - cell * (len(text) * 4 - 1)) // 2, (height - cell * 5) // 2
    comp = zlib.compressobj(6)
    out = []
    for y in range(height):
        row = pool[rnd.randrange(len(pool))]
        gy = (y - oy) // cell if y >= oy else -1
        if 0 <= gy < 5:
            buf = bytearray(row)
            for i, ch in enumerate(text):
                for gx in range(3):
                    if _DIGITS[ch][gy * 3 + gx] == "1":
                        a = (ox + cell * (i * 4 + gx)) * 3
                        buf[a:a + cell * 3] = b"\xf5\xf5\xf5" * cell
            row = bytes(buf)
        out.append(comp.compress(b"\x00" + row))
    out.append(comp.flush())

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", b"".join(out)) + chunk(b"IEND", b""))


_PAGE = """<!doctype html><meta charset="utf-8"><pre id="out"></pre><script>
const specs = %s;
const out = [];
for (const s of specs) {
  const c = document.createElement('canvas'); c.width = s.w; c.height = s.h;
  const g = c.getContext('2d');
  const grad = g.createLinearGradient(0, 0, s.w, s.h);
  grad.addColorStop(0, 'hsl(' + (s.i * 47 %% 360) + ',45%%,30%%)');
  grad.addColorStop(1, 'hsl(' + (s.i * 47 %% 360 + 80) + ',45%%,65%%)');
  g.fillStyle = grad; g.fillRect(0, 0, s.w, s.h);
  const img = g.getImageData(0, 0, s.w, s.h), d = img.data;
  let x = (s.i * 2654435761) >>> 0 || 1;
  for (let p = 0; p < d.length; p += 4) {
    x ^= x << 13; x >>>= 0; x ^= x >>> 17; x ^= x << 5; x >>>= 0;
    const n = (x %% 25) - 12; d[p] += n; d[p + 1] += n; d[p + 2] += n;
  }
  g.putImageData(img, 0, 0);
  g.strokeStyle = '#fff'; g.lineWidth = Math.max(4, s.w / 200); g.strokeRect(g.lineWidth, g.lineWidth, s.w - 2 * g.lineWidth, s.h - 2 * g.lineWidth);
  g.fillStyle = '#fff'; g.textAlign = 'center'; g.font = 'bold ' + Math.round(Math.min(s.w, s.h) / 9) + 'px sans-serif';
  g.fillText('SYNTHETIC #' + s.i, s.w / 2, s.h / 2);
  g.fillText(s.w + ' x ' + s.h, s.w / 2, s.h / 2 + Math.min(s.w, s.h) / 7);
  out.push(c.toDataURL(s.mime, 0.86));
}
document.getElementById('out').textContent = 'BEGIN' + JSON.stringify(out) + 'END';
</script>"""


def write_with_browser(jobs: list[tuple[Path, int, int, int]], browser: str, batch: int = 3) -> None:
    """jobs = (경로(.jpg/.jpeg/.webp), 너비, 높이, 번호). headless 브라우저 canvas 로 인코딩."""
    tmp = Path(tempfile.mkdtemp(prefix="cf-synimg-"))
    try:
        for start in range(0, len(jobs), batch):
            part = jobs[start:start + batch]
            specs = [{"w": w, "h": h, "i": i, "mime": "image/webp" if p.suffix.lower() == ".webp" else "image/jpeg"}
                     for p, w, h, i in part]
            page = tmp / f"p{start}.html"
            page.write_text(_PAGE % json.dumps(specs), encoding="utf-8")
            r = subprocess.run(
                [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                 "--disable-extensions", "--disable-sync", "--disable-background-networking",
                 f"--user-data-dir={tmp / 'profile'}", "--dump-dom", page.as_uri()],
                capture_output=True, timeout=180)
            m = re.search(rb"BEGIN(\[.*?\])END", r.stdout, re.S)
            if not m:
                raise RuntimeError(f"브라우저 이미지 인코딩 실패 (종료 코드 {r.returncode})")
            for (path, w, h, _), url, spec in zip(part, json.loads(m.group(1)), specs):
                head, _, data = url.partition(",")
                if spec["mime"] not in head:
                    raise RuntimeError(f"브라우저가 {spec['mime']} 인코딩을 지원하지 않습니다")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(base64.b64decode(data))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_info(data: bytes) -> tuple[str, int, int] | None:
    """(형식, 너비, 높이). 알 수 없거나 헤더가 깨졌으면 None."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            return "png", w, h
        if data[:3] == b"\xff\xd8\xff":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    return None
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return "jpeg", w, h
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
            return None
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            tag = data[12:16]
            if tag == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return "webp", w & 0x3FFF, h & 0x3FFF
            if tag == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return "webp", (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
            if tag == b"VP8X":
                return "webp", int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    except (struct.error, IndexError):
        return None
    return None
