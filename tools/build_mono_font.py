"""D2Coding(네이버, SIL OFL 1.1) 공식 TTF 에서 웹용 서브셋 WOFF2 를 만든다.

OFL 의 Reserved Font Name 조항 때문에, 글자를 덜어낸 파일은 'D2Coding' 이라는 이름을 쓰지 않고 'CF Record Mono' 로 바꾼다.
원본: https://github.com/naver/d2-coding-font/releases (VER1.4.0). 필요: pip install fonttools brotli

    python tools/build_mono_font.py <Regular.ttf> <Bold.ttf>
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "assets" / "fonts"
NAME = "CF Record Mono"

# 타이머·번호만 있는 화면은 latin 조각(작음)만 받고, 한글이 나올 때 hangul 조각을 받는다. styles/fonts.css 의 unicode-range 와 같아야 한다.
LATIN = [*range(0x20, 0x7F), *range(0xA0, 0x100), *range(0x2010, 0x2027), 0x20A9, 0x2122, *range(0x2190, 0x2194)]
HANGUL = [*range(0x3131, 0x318F), *range(0x25A0, 0x25D0), 0x2605, 0x2606]
for hi in range(0xB0, 0xC9):  # KS X 1001 완성형 2,350자
    for lo in range(0xA1, 0xFF):
        HANGUL.append(ord(bytes([hi, lo]).decode("euc-kr")))


def build(src: Path, weight: int, part: str, codes: list[int]) -> None:
    font = TTFont(src)
    options = subset.Options(flavor="woff2", layout_features=["*"], name_IDs=["*"], name_languages=["*"], notdef_outline=True)
    s = subset.Subsetter(options)
    s.populate(unicodes=codes)
    s.subset(font)
    style = "Bold" if weight == 700 else "Regular"
    names = {1: NAME, 2: style, 3: f"{NAME} {style}", 4: f"{NAME} {style}", 6: f"CFRecordMono-{style}", 16: NAME, 17: style}
    for rec in font["name"].names:
        if rec.nameID in names:
            rec.string = names[rec.nameID]
    font.flavor = "woff2"
    dest = OUT / f"cf-record-mono-{part}-{weight}.woff2"
    font.save(dest)
    print(dest.name, dest.stat().st_size)


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    OUT.mkdir(parents=True, exist_ok=True)
    for src, weight in zip(sys.argv[1:], (400, 700)):
        build(Path(src), weight, "latin", LATIN)
        build(Path(src), weight, "hangul", HANGUL)


if __name__ == "__main__":
    main()
