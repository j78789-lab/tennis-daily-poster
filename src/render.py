"""Pillow 로 1080x1350 JPEG 슬라이드를 만든다. 한글 글자는 AI 이미지에 맡기지 않고 직접 그린다."""
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1350
MARGIN = 80

_FONT_CANDIDATES = {
    "bold": [
        os.environ.get("FONT_BOLD", ""),
        "C:/Windows/Fonts/malgunbd.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ],
    "regular": [
        os.environ.get("FONT_REGULAR", ""),
        "C:/Windows/Fonts/malgun.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ],
}


# 배경이 AI 로 만들어졌을 때만 표기 (main.py 가 설정)
AI_NOTE = " · 이미지는 AI 생성"
AI_NOTE_LONG = "이미지는 AI로 생성되었습니다"

def _font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES[kind]:
        if path and Path(path).exists():
            try:
                if path.endswith(".ttc") and "NotoSansCJK" in path:
                    return ImageFont.truetype(path, size, index=1)  # KR
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    raise RuntimeError("한글 폰트를 찾지 못했어요. FONT_BOLD / FONT_REGULAR 환경변수로 경로를 지정하세요.")


def _hex(c: str) -> tuple:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = f"{cur} {word}".strip()
            if draw.textlength(trial, font=font) <= max_w:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            # 한 단어가 너무 길면 글자 단위로 자른다
            cur = ""
            for ch in word:
                if draw.textlength(cur + ch, font=font) > max_w:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
        lines.append(cur)
    return lines


def _fit(draw, text, kind, max_w, max_h, start, minimum, spacing=1.3):
    """박스에 들어갈 때까지 글자 크기를 줄인다."""
    size = start
    while True:
        font = _font(kind, size)
        lines = _wrap(draw, text, font, max_w)
        if len(lines) * size * spacing <= max_h or size <= minimum:
            return font, lines, size
        size -= 4


def _draw_lines(draw, lines, font, x, y, fill, size, spacing=1.3) -> int:
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill)
        y += int(size * spacing)
    return y


def cover_crop(img: Image.Image) -> Image.Image:
    r = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    x, y = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((x, y, x + W, y + H))


def fallback_background(accent: str) -> Image.Image:
    """AI 이미지가 없을 때 쓰는 테니스 코트 라인 일러스트."""
    img = Image.new("RGB", (W, H), (14, 54, 48))
    px = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        px.line([(0, y), (W, y)], fill=(int(10 + 20 * t), int(60 - 20 * t), int(60 - 25 * t)))
    line = (240, 244, 235)
    px.rectangle((140, 260, W - 140, H - 160), outline=line, width=6)
    px.line((140, 760, W - 140, 760), fill=line, width=6)
    px.line((W // 2, 460, W // 2, 1060), fill=line, width=6)
    px.rectangle((140, 460, W - 140, 1060), outline=line, width=6)
    px.ellipse((W // 2 - 70, 180, W // 2 + 70, 320), fill=_hex(accent))
    return img.filter(ImageFilter.GaussianBlur(2))


def _gradient_overlay(img: Image.Image, start: float, strength: int = 235) -> Image.Image:
    """아래쪽으로 갈수록 어두워지는 그라데이션(글자 가독성)."""
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    y0 = int(H * start)
    for y in range(y0, H):
        a = int(strength * ((y - y0) / (H - y0)) ** 1.1)
        d.line([(0, y), (W, y)], fill=(8, 12, 16, a))
    top = ImageDraw.Draw(overlay)
    for y in range(0, 220):
        top.line([(0, y), (W, y)], fill=(8, 12, 16, int(140 * (1 - y / 220))))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def _brand_bar(draw, cfg, accent, page: str = ""):
    f = _font("bold", 34)
    draw.ellipse((MARGIN, 66, MARGIN + 30, 96), fill=_hex(accent))
    draw.text((MARGIN + 46, 60), cfg["brand_name"], font=f, fill=(255, 255, 255))
    if page:
        w = draw.textlength(page, font=f)
        draw.text((W - MARGIN - w, 60), page, font=f, fill=(255, 255, 255))


def render_single(cfg, bg, headline: str, lines: list[str], source: str) -> Image.Image:
    accent = cfg["accent_color"]
    img = _gradient_overlay(cover_crop(bg), 0.35)
    d = ImageDraw.Draw(img)
    _brand_bar(d, cfg, accent)
    max_w = W - 2 * MARGIN
    # 아래에서부터 쌓는다: 출처 → 요약 → 제목
    foot = _font("regular", 30)
    d.text((MARGIN, H - 80), f"출처 {source}{AI_NOTE}", font=foot, fill=(200, 205, 210))
    body_font, body_lines, bs = _fit(d, "\n".join(f"• {l}" for l in lines), "regular", max_w, 230, 44, 32)
    body_h = len(body_lines) * int(bs * 1.3)
    head_font, head_lines, hs = _fit(d, headline, "bold", max_w, 330, 92, 56, 1.22)
    head_h = len(head_lines) * int(hs * 1.22)
    y_body = H - 130 - body_h
    y_head = y_body - 40 - head_h
    d.rectangle((MARGIN, y_head - 36, MARGIN + 110, y_head - 26), fill=_hex(accent))
    _draw_lines(d, head_lines, head_font, MARGIN, y_head, (255, 255, 255), hs, 1.22)
    _draw_lines(d, body_lines, body_font, MARGIN, y_body, (230, 234, 238), bs)
    return img


def render_cover(cfg, bg, headline: str, source: str, total: int) -> Image.Image:
    accent = cfg["accent_color"]
    img = _gradient_overlay(cover_crop(bg), 0.40)
    d = ImageDraw.Draw(img)
    _brand_bar(d, cfg, accent, f"1/{total}")
    max_w = W - 2 * MARGIN
    head_font, head_lines, hs = _fit(d, headline, "bold", max_w, 400, 104, 60, 1.2)
    y = H - 210 - len(head_lines) * int(hs * 1.2)
    d.rectangle((MARGIN, y - 36, MARGIN + 110, y - 26), fill=_hex(accent))
    _draw_lines(d, head_lines, head_font, MARGIN, y, (255, 255, 255), hs, 1.2)
    sub = _font("bold", 36)
    d.text((MARGIN, H - 130), "옆으로 넘겨서 확인  →", font=sub, fill=_hex(accent))
    d.text((MARGIN, H - 80), f"출처 {source}{AI_NOTE}", font=_font("regular", 28), fill=(200, 205, 210))
    return img


def _inner_bg(bg: Image.Image) -> Image.Image:
    img = cover_crop(bg).filter(ImageFilter.GaussianBlur(38))
    dark = Image.new("RGB", (W, H), (10, 16, 20))
    return Image.blend(img, dark, 0.78)


def render_inner(cfg, bg, title: str, body: str, idx: int, total: int) -> Image.Image:
    accent = cfg["accent_color"]
    img = _inner_bg(bg)
    d = ImageDraw.Draw(img)
    _brand_bar(d, cfg, accent, f"{idx}/{total}")
    max_w = W - 2 * MARGIN
    num = _font("bold", 150)
    d.text((MARGIN, 190), f"{idx - 1:02d}", font=num, fill=_hex(accent))
    tfont, tlines, ts = _fit(d, title, "bold", max_w, 220, 78, 54, 1.2)
    y = _draw_lines(d, tlines, tfont, MARGIN, 410, (255, 255, 255), ts, 1.2)
    d.rectangle((MARGIN, y + 14, MARGIN + 90, y + 22), fill=_hex(accent))
    bfont, blines, bs = _fit(d, body, "regular", max_w, 560, 64, 38, 1.5)
    _draw_lines(d, blines, bfont, MARGIN, y + 70, (232, 236, 240), bs, 1.5)
    return img


def _iga(word: str) -> str:
    """주격 조사: 받침이 있으면 '이', 없으면 '가'."""
    ch = word.strip()[-1:]
    if "가" <= ch <= "힣":
        return "이" if (ord(ch) - 0xAC00) % 28 else "가"
    return "이"


def render_outro(cfg, bg, source: str, total: int) -> Image.Image:
    accent = cfg["accent_color"]
    img = _inner_bg(bg)
    d = ImageDraw.Draw(img)
    _brand_bar(d, cfg, accent, f"{total}/{total}")
    big = _font("bold", 76)
    d.text((MARGIN, 470), "도움이 됐다면", font=big, fill=(255, 255, 255))
    d.text((MARGIN, 570), "저장 & 팔로우", font=big, fill=_hex(accent))
    d.text((MARGIN, 700), f"{cfg['brand_name']}{_iga(cfg['brand_name'])} 매일 ATP 소식을 요약해요", font=_font("regular", 38), fill=(220, 225, 230))
    d.text((MARGIN, H - 120), f"출처 {source} 기사를 요약·재구성했어요", font=_font("regular", 30), fill=(190, 196, 202))
    d.text((MARGIN, H - 76), AI_NOTE_LONG, font=_font("regular", 30), fill=(190, 196, 202))
    return img


def save_jpeg(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, "JPEG", quality=92, optimize=True)
