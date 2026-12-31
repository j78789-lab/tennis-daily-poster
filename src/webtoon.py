"""인스타툰(웹툰) 방식 캐러셀: 캐릭터·배경·말풍선을 코드로 그려서 모든 컷에 같은 인물이 나오게 한다.

AI 이미지는 쓰지 않는다(같은 인물을 AI로 계속 그리기는 어렵다). 글자도 모두 코드로 써서 한글이 깨지지 않는다.
주인공(lead)은 20~30대 여성 테린이, 조연은 이야기에 따라 코치(남)·친구(남/여)를 섞는다.

스토리 뼈대는 도널드 밀러 『무기가 되는 스토리』(스토리브랜드 7단계)를 따른다. docs/story_principles.md 참고.
  1 캐릭터(원하는 것 하나) → 2 난관(악당 1명 + 외적/내적/철학적 문제) → 3 가이드(공감+권위)
  → 4 계획(3단계 징검다리) → 5 행동 촉구 → 6 실패(걸린 것) → 7 성공(구체적 비포/애프터)

story 형식(render_storybrand):
  {"tag": "테린이 고민", "headline": "표지 제목", "want": "주인공이 원하는 것 한 문장",
   "villain": "악당 이름(하나)",
   "problem": {"external": "...", "internal": "...", "philosophical": "..."},
   "problem_bubble": "주인공 혼잣말",
   "guide": {"empathy": "코치 말풍선", "authority": "설명"},
   "steps": [{"title": "한 줄 제목", "caption": "설명", "bubble": "말풍선", "scene": "wall|group|court|room|sunset",
              "expr": "...", "pose": "...", "props": [...], "flip": false}, ... 3개],
   "stakes": "안 하면 걸린 것", "success": "하면 달라지는 구체적 모습",
   "cta": {"direct": "지금 할 행동 하나", "transitional": "저장/공유 유도"}}
"""
import math

from PIL import Image, ImageDraw

from . import render
from .render import H, W, _font, _hex

K = 2  # 2배로 그린 뒤 줄여서 선을 매끈하게
PW, PH = 960, 880  # 컷(패널) 크기
LINE = (58, 40, 44)  # 윤곽선(검정 대신 짙은 갈색: 부드러워 보임)
WHITE = (255, 255, 255)
LIME = (214, 242, 74)
INK = (34, 44, 62)

PEOPLE = {
    "lead": dict(female=True, skin=(255, 226, 202), hair=(96, 62, 52), hair_style="ponytail", top=(255, 255, 255), trim=LIME,
                 bottom=(40, 58, 104), visor=True),
    "friend_f": dict(female=True, skin=(250, 218, 192), hair=(40, 34, 44), hair_style="bob", top=(255, 205, 214), trim=WHITE,
                     bottom=(250, 250, 250)),
    "friend_m": dict(female=False, skin=(246, 214, 184), hair=(36, 32, 38), hair_style="short", top=(150, 202, 244), trim=WHITE,
                     bottom=(44, 60, 100), cap=True),
    "coach": dict(female=False, skin=(240, 206, 176), hair=(150, 150, 156), hair_style="short", top=(46, 108, 86), trim=WHITE,
                  bottom=(36, 40, 50), whistle=True, scale=1.04),
}


class Cv:
    """1배 좌표로 그리면 K배로 변환해 주는 작은 도우미."""

    def __init__(self, w: int, h: int, bg=(0, 0, 0, 0)):
        self.img = Image.new("RGBA", (w * K, h * K), bg)
        self.d = ImageDraw.Draw(self.img)

    def ell(self, cx, cy, rx, ry=None, fill=None, outline=LINE, w=4):
        ry = rx if ry is None else ry
        self.d.ellipse(((cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K), fill=fill, outline=outline, width=int(w * K) if outline else 0)

    def rr(self, x0, y0, x1, y1, r=16, fill=None, outline=LINE, w=4):
        self.d.rounded_rectangle((x0 * K, y0 * K, x1 * K, y1 * K), r * K, fill=fill, outline=outline, width=int(w * K) if outline else 0)

    def poly(self, pts, fill=None, outline=LINE, w=4):
        p = [(x * K, y * K) for x, y in pts]
        self.d.polygon(p, fill=fill)
        if outline:
            self.d.line(p + [p[0]], fill=outline, width=int(w * K), joint="curve")

    def line(self, pts, fill=LINE, w=5):
        p = [(x * K, y * K) for x, y in pts]
        self.d.line(p, fill=fill, width=int(w * K), joint="curve")
        for x, y in (p[0], p[-1]):  # 둥근 끝
            self.d.ellipse((x - w * K / 2, y - w * K / 2, x + w * K / 2, y + w * K / 2), fill=fill)

    def arc(self, cx, cy, rx, ry, a0, a1, fill=LINE, w=5):
        self.d.arc(((cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K), a0, a1, fill=fill, width=int(w * K))

    def pie(self, cx, cy, rx, ry, a0, a1, fill, outline=LINE, w=4):
        self.d.pieslice(((cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K), a0, a1, fill=fill, outline=outline, width=int(w * K))

    def text(self, x, y, s, size, fill=INK, kind="bold"):
        self.d.text((x * K, y * K), s, font=_font(kind, int(size * K)), fill=fill)

    def textlen(self, s, size, kind="bold") -> float:
        return self.d.textlength(s, font=_font(kind, int(size * K))) / K

    def soft(self, fn):
        """반투명 그림(그림자·볼터치)을 위해 따로 그린 층을 합친다."""
        layer = Cv(self.img.size[0] // K, self.img.size[1] // K)
        fn(layer)
        self.img.alpha_composite(layer.img)

    def done(self) -> Image.Image:
        w, h = self.img.size
        return self.img.resize((w // K, h // K), Image.LANCZOS)


# ───────────── 소품 ─────────────
def _rot_ellipse(cx, cy, rx, ry, ang, n=48):
    c, s = math.cos(ang), math.sin(ang)
    return [(cx + rx * math.cos(t) * c - ry * math.sin(t) * s, cy + rx * math.cos(t) * s + ry * math.sin(t) * c)
            for t in [2 * math.pi * i / n for i in range(n)]]


def racket(cv: Cv, hx, hy, ang_deg, s=1.0):
    a = math.radians(ang_deg)
    ux, uy = math.cos(a), math.sin(a)
    px, py = -uy, ux
    hl = 92 * s
    cv.line([(hx, hy), (hx + ux * hl, hy + uy * hl)], fill=LINE, w=13 * s)
    cv.line([(hx, hy), (hx + ux * hl, hy + uy * hl)], fill=(70, 80, 100), w=8 * s)
    cx, cy = hx + ux * (hl + 56 * s), hy + uy * (hl + 56 * s)
    cv.poly(_rot_ellipse(cx, cy, 58 * s, 42 * s, a), fill=(255, 255, 255, 70), outline=(214, 90, 80), w=10 * s)
    for k in (-0.6, -0.3, 0, 0.3, 0.6):
        o = k * 36 * s
        cv.line([(cx - ux * 46 * s + px * o, cy - uy * 46 * s + py * o), (cx + ux * 46 * s + px * o, cy + uy * 46 * s + py * o)], fill=(150, 160, 180), w=1.6)
    for k in (-0.7, -0.35, 0, 0.35, 0.7):
        o = k * 46 * s
        cv.line([(cx + ux * o - px * 32 * s, cy + uy * o - py * 32 * s), (cx + ux * o + px * 32 * s, cy + uy * o + py * 32 * s)], fill=(150, 160, 180), w=1.6)


def ball(cv: Cv, x, y, r=22):
    cv.soft(lambda c: c.ell(x + 6, y + r + 6, r * 1.1, r * 0.35, fill=(0, 0, 0, 50), outline=None))
    cv.ell(x, y, r, fill=LIME, outline=LINE, w=4)
    cv.arc(x, y, r * 0.78, r * 0.78, 205, 335, fill=WHITE, w=3)
    cv.arc(x, y, r * 0.78, r * 0.78, 25, 155, fill=WHITE, w=3)


def phone(cv: Cv, x, y, w=260, h=450, lines=()):
    cv.soft(lambda c: c.rr(x + 10, y + 14, x + w + 10, y + h + 14, 34, fill=(0, 0, 0, 50), outline=None))
    cv.rr(x, y, x + w, y + h, 34, fill=(44, 50, 70), w=5)
    cv.rr(x + 14, y + 44, x + w - 14, y + h - 24, 18, fill=(238, 246, 252), outline=None)
    cv.rr(x + w / 2 - 36, y + 14, x + w / 2 + 36, y + 28, 7, fill=(20, 24, 36), outline=None)
    yy = y + 66
    for who, t in lines:
        tw = cv.textlen(t, 24) + 30
        if who == "me":
            cv.rr(x + w - 26 - tw, yy, x + w - 26, yy + 48, 20, fill=LIME, outline=LINE, w=2)
            cv.text(x + w - 26 - tw + 15, yy + 9, t, 24)
        else:
            cv.rr(x + 28, yy, x + 28 + tw, yy + 48, 20, fill=WHITE, outline=(170, 182, 196), w=2)
            cv.text(x + 43, yy + 9, t, 24, fill=(110, 118, 134))
        yy += 66


def calendar(cv: Cv, x, y, w=300, h=330):
    cv.soft(lambda c: c.rr(x + 10, y + 12, x + w + 10, y + h + 12, 24, fill=(0, 0, 0, 45), outline=None))
    cv.rr(x, y, x + w, y + h, 24, fill=WHITE, w=5)
    cv.rr(x, y, x + w, y + 72, 24, fill=(226, 96, 86), w=5)
    cv.rr(x + 4, y + 40, x + w - 4, y + 72, 0, fill=(226, 96, 86), outline=None)
    cv.text(x + 26, y + 15, "예약 마감", 36, fill=WHITE)
    for r in range(4):
        for c in range(5):
            full = (r * 5 + c) % 3 != 1
            cv.rr(x + 20 + c * 54, y + 92 + r * 56, x + 64 + c * 54, y + 134 + r * 56, 9, fill=(244, 154, 144) if full else (196, 232, 200), outline=None)


def bag(cv: Cv, x, y):
    cv.soft(lambda c: c.ell(x + 90, y + 150, 120, 22, fill=(0, 0, 0, 50), outline=None))
    cv.rr(x, y + 30, x + 190, y + 150, 36, fill=(52, 110, 92), w=5)
    cv.rr(x + 40, y + 6, x + 150, y + 60, 22, fill=None, w=6)
    cv.line([(x + 14, y + 92), (x + 176, y + 92)], fill=LIME, w=8)
    cv.line([(x + 40, y + 30), (x + 6, y - 130)], fill=LINE, w=12)
    cv.ell(x - 4, y - 176, 42, 54, fill=(255, 255, 255, 60), outline=(214, 90, 80), w=8)


def sparkle(cv: Cv, x, y, r=20, color=(255, 236, 120)):
    cv.poly([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y), (x + r * 0.28, y + r * 0.28), (x, y + r),
             (x - r * 0.28, y + r * 0.28), (x - r, y), (x - r * 0.28, y - r * 0.28)], fill=color, outline=LINE, w=2.5)


def badge(cv: Cv, text, x, y, fg=LIME, bg=(24, 34, 44), size=32, anchor="right"):
    w = cv.textlen(text, size) + 44
    x0 = x - w if anchor == "right" else x
    cv.soft(lambda c: c.rr(x0 + 4, y + 6, x0 + w + 4, y + size + 36, 30, fill=(0, 0, 0, 50), outline=None))
    cv.rr(x0, y, x0 + w, y + size + 28, 30, fill=bg, outline=None)
    cv.text(x0 + 22, y + 10, text, size, fill=fg)


def sfx(cv: Cv, text, x, y, size=90, rot=-8, color=LIME):
    """만화 효과음(탁!, 휙! …). 테두리를 두껍게 그린 뒤 기울여 붙인다."""
    f = _font("bold", size * K)
    tmp = Image.new("RGBA", (int(size * K * (len(text) + 1.2)), int(size * K * 1.6)), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    td.text((size * K * 0.3, size * K * 0.2), text, font=f, fill=color, stroke_width=int(size * K * 0.1), stroke_fill=LINE)
    tmp = tmp.rotate(rot, expand=True, resample=Image.BICUBIC)
    cv.img.alpha_composite(tmp, (int(x * K - tmp.size[0] / 2), int(y * K - tmp.size[1] / 2)))


# ───────────── 인물 ─────────────
def person(cv: Cv, who: str, cx, by, s=1.25, expr="normal", pose="down"):
    """발바닥 중앙 (cx, by). 머리 중심·반지름·윗점을 돌려준다."""
    P = PEOPLE[who]
    s *= P.get("scale", 1.0)
    fem = P["female"]
    skin, hair = P["skin"], P["hair"]
    hx, hy, r = cx, by - 350 * s, 100 * s
    cv.soft(lambda c: c.ell(cx, by + 4 * s, 95 * s, 15 * s, fill=(0, 0, 0, 55), outline=None))  # 바닥 그림자

    # 뒤머리
    if P["hair_style"] == "ponytail":
        cv.ell(hx + r * 1.02, hy - r * 0.05, r * 0.3, r * 0.52, fill=hair, w=4)
        cv.poly(_rot_ellipse(hx + r * 1.16, hy + r * 0.55, r * 0.17, r * 0.62, math.radians(-14)), fill=hair, w=4)
        cv.ell(hx + r * 0.98, hy - r * 0.36, r * 0.1, r * 0.1, fill=LIME, w=3)  # 머리끈
    if P["hair_style"] in ("bob", "ponytail"):
        cv.ell(hx, hy - r * 0.02, r * 1.07, r * 1.0, fill=hair, w=4)
    elif not P.get("cap"):
        cv.ell(hx, hy - r * 0.08, r * 1.05, r * 1.0, fill=hair, w=4)
    # 다리·양말·신발
    for dx in (-30, 30):
        x = cx + dx * s
        cv.rr(x - 15 * s, by - 112 * s, x + 15 * s, by - 44 * s, int(9 * s), fill=skin, w=4)
        cv.rr(x - 16 * s, by - 62 * s, x + 16 * s, by - 32 * s, int(6 * s), fill=WHITE, w=4)  # 양말
        cv.rr(x - 27 * s, by - 36 * s, x + 25 * s, by, int(14 * s), fill=WHITE, w=4)
        cv.rr(x - 27 * s, by - 14 * s, x + 25 * s, by, int(8 * s), fill=LIME, outline=None)
        cv.ell(x - 4 * s, by - 24 * s, 5 * s, 3 * s, fill=(190, 198, 210), outline=None)
    # 하의
    if fem:
        cv.poly([(cx - 54 * s, by - 172 * s), (cx + 54 * s, by - 172 * s), (cx + 78 * s, by - 96 * s), (cx - 78 * s, by - 96 * s)], fill=P["bottom"], w=4)
        for i in range(-3, 4):
            cv.line([(cx + i * 14 * s, by - 170 * s), (cx + i * 21 * s, by - 100 * s)], fill=tuple(max(0, c - 40) for c in P["bottom"]), w=2)
    else:
        for dx in (-34, 34):
            cv.rr(cx + dx * s - 38 * s, by - 176 * s, cx + dx * s + 38 * s, by - 90 * s, int(14 * s), fill=P["bottom"], w=4)
    # 팔 (몸 뒤쪽)
    shoulders = ((cx - 54 * s, by - 250 * s), (cx + 54 * s, by - 250 * s))
    hands = {
        "down": [(-80, -150), (80, -150)],
        "racket": [(-80, -150), (118, -226)],
        "swing": [(-80, -150), (150, -208)],
        "wave": [(-80, -150), (100, -338)],
        "cheer": [(-104, -344), (104, -344)],
        "phone": [(-40, -214), (40, -214)],
        "point": [(-80, -150), (178, -262)],
    }[pose]
    for (sx, sy), (px_, py_) in zip(shoulders, hands):
        hx_, hy_ = cx + px_ * s, by + py_ * s
        cv.line([(sx, sy), (hx_, hy_)], fill=LINE, w=27 * s)
        cv.line([(sx, sy), (hx_, hy_)], fill=skin, w=19 * s)
        mx, my = sx + (hx_ - sx) * 0.38, sy + (hy_ - sy) * 0.38
        cv.line([(sx, sy), (mx, my)], fill=LINE, w=33 * s)
        cv.line([(sx, sy), (mx, my)], fill=P["top"], w=25 * s)
        cv.ell(hx_, hy_, 15 * s, fill=skin, w=4)
    if pose == "racket":
        racket(cv, cx + 118 * s, by - 226 * s, -64, s * 0.85)
    if pose == "swing":
        racket(cv, cx + 150 * s, by - 208 * s, -16, s * 0.85)
    # 상의
    cv.rr(cx - 58 * s, by - 268 * s, cx + 58 * s, by - 150 * s, int(26 * s), fill=P["top"], w=4)
    cv.rr(cx - 58 * s, by - 208 * s, cx + 58 * s, by - 190 * s, 0, fill=P["trim"], outline=None)
    cv.poly([(cx - 20 * s, by - 268 * s), (cx + 20 * s, by - 268 * s), (cx, by - 238 * s)], fill=skin, w=3)  # 브이넥
    cv.rr(cx - 58 * s, by - 268 * s, cx + 58 * s, by - 150 * s, int(26 * s), fill=None, w=4)
    if P.get("whistle"):
        cv.line([(cx - 10 * s, by - 262 * s), (cx + 6 * s, by - 214 * s)], fill=LINE, w=3)
        cv.rr(cx - 2 * s, by - 216 * s, cx + 24 * s, by - 200 * s, 6, fill=(240, 200, 80), w=3)
    if pose == "phone":
        cv.rr(cx - 34 * s, by - 250 * s, cx + 34 * s, by - 176 * s, 8, fill=(44, 50, 70), w=3)
        cv.rr(cx - 28 * s, by - 244 * s, cx + 28 * s, by - 182 * s, 5, fill=(180, 220, 255), outline=None)
        for dx in (-40, 40):
            cv.ell(cx + dx * s, by - 214 * s, 15 * s, fill=skin, w=4)
    # 목·머리
    cv.rr(cx - 14 * s, hy + r * 0.8, cx + 14 * s, by - 262 * s, 4, fill=skin, w=3)
    for sx in (-1, 1):
        cv.ell(hx + sx * r * 0.97, hy + r * 0.12, r * 0.13, r * 0.17, fill=skin, w=3)  # 귀
    cv.ell(hx, hy, r * 0.99, r * 0.95, fill=skin, w=4)
    _hair_front(cv, P, hx, hy, r, s)
    _face(cv, P, hx, hy, r, expr)
    return hx, hy, r, hy - r * 1.05


def _hair_front(cv, P, hx, hy, r, s):
    hair = P["hair"]
    if P["hair_style"] == "short":
        cv.pie(hx, hy, r * 1.02, r * 0.99, 188, 352, fill=hair, w=4)
        if not P.get("cap"):
          cv.poly([(hx - r * 0.98, hy - r * 0.2), (hx - r * 0.7, hy - r * 0.55), (hx - r * 0.2, hy - r * 0.32), (hx + r * 0.3, hy - r * 0.62),
                 (hx + r * 0.75, hy - r * 0.36), (hx + r * 0.98, hy - r * 0.2), (hx + r * 0.98, hy - r * 0.6), (hx - r * 0.98, hy - r * 0.6)], fill=hair, w=3)
        if P.get("cap"):
            cv.pie(hx, hy, r * 1.04, r * 1.0, 190, 350, fill=(60, 120, 200), w=4)
            cv.ell(hx - r * 0.05, hy - r * 0.3, r * 0.98, r * 0.16, fill=(60, 120, 200), w=4)
            cv.rr(hx - r * 0.55, hy - r * 0.42, hx + r * 0.62, hy - r * 0.22, int(8 * s), fill=(48, 100, 176), w=4)
    else:
        cv.pie(hx, hy, r * 1.03, r * 0.99, 186, 354, fill=hair, w=4)
        cv.poly([(hx - r * 1.0, hy - r * 0.08), (hx - r * 0.86, hy - r * 0.5), (hx - r * 0.45, hy - r * 0.62), (hx - r * 0.02, hy - r * 0.5),
                 (hx - r * 0.22, hy - r * 0.18), (hx - r * 0.6, hy - r * 0.04)], fill=hair, w=3)
        cv.poly([(hx + r * 1.0, hy - r * 0.08), (hx + r * 0.86, hy - r * 0.5), (hx + r * 0.45, hy - r * 0.62), (hx - r * 0.02, hy - r * 0.5),
                 (hx + r * 0.3, hy - r * 0.16), (hx + r * 0.66, hy - r * 0.02)], fill=hair, w=3)
        cv.arc(hx - r * 0.45, hy - r * 0.72, r * 0.3, r * 0.12, 190, 330, fill=tuple(min(255, c + 60) for c in hair), w=3)  # 윤기
        for sx in (-1, 1):  # 옆머리(얼굴선을 따라 내려오는 가닥)
            cv.poly([(hx + sx * r * 0.98, hy - r * 0.2), (hx + sx * r * 0.74, hy - r * 0.1), (hx + sx * r * 0.8, hy + r * 0.36),
                     (hx + sx * r * 0.9, hy + r * 0.5), (hx + sx * r * 1.0, hy + r * 0.3)], fill=hair, w=3)
    if P.get("visor"):
        cv.ell(hx, hy - r * 0.5, r * 1.1, r * 0.15, fill=LIME, w=4)
        cv.rr(hx - r * 0.97, hy - r * 0.72, hx + r * 0.97, hy - r * 0.5, int(8 * s), fill=LIME, w=4)


def _face(cv, P, hx, hy, r, expr):
    fem = P["female"]
    ex, ey = r * 0.4, hy + r * 0.12
    brow = (60, 44, 48)
    cv.soft(lambda c: [c.ell(hx + sx * r * 0.66, hy + r * 0.44, r * 0.17, r * 0.1, fill=(255, 150, 150, 120), outline=None) for sx in (-1, 1)])

    def eye_open(sx, big=1.0, look=0.0):
        cx_ = hx + sx * ex + look * r * 0.05
        cv.ell(cx_, ey, r * 0.15 * big, r * 0.21 * big, fill=(50, 36, 40), w=2.5)
        cv.ell(cx_ - r * 0.045, ey - r * 0.07, r * 0.055 * big, r * 0.055 * big, fill=WHITE, outline=None)
        cv.ell(cx_ + r * 0.05, ey + r * 0.07, r * 0.028 * big, r * 0.028 * big, fill=WHITE, outline=None)
        if fem:  # 속눈썹
            cv.line([(cx_ + sx * r * 0.13, ey - r * 0.12), (cx_ + sx * r * 0.24, ey - r * 0.2)], w=3)

    def mouth_smile():
        cv.arc(hx, hy + r * 0.5, r * 0.2, r * 0.13, 20, 160, w=3.5)

    def mouth_open():
        cv.pie(hx, hy + r * 0.5, r * 0.22, r * 0.26, 0, 180, fill=(196, 64, 74), w=3.5)
        cv.pie(hx, hy + r * 0.54, r * 0.12, r * 0.1, 0, 180, fill=(250, 140, 150), outline=None)

    def nose():
        cv.arc(hx + r * 0.02, hy + r * 0.34, r * 0.05, r * 0.04, 20, 160, fill=(190, 140, 120), w=2.5)

    if expr in ("happy", "cheer"):
        for sx in (-1, 1):
            cv.arc(hx + sx * ex, ey + r * 0.04, r * 0.15, r * 0.14, 200, 340, w=4)
            cv.line([(hx + sx * (ex - r * 0.2), hy - r * 0.17), (hx + sx * (ex + r * 0.2), hy - r * 0.2)], fill=brow, w=3.5)
        nose()
        (mouth_open if expr == "cheer" else mouth_smile)()
        if expr == "cheer":
            for sx, sy in ((-1.5, -0.8), (1.5, -1.0), (1.7, 0.2)):
                sparkle(cv, hx + sx * r, hy + sy * r, r * 0.17)
    elif expr == "surprised":
        for sx in (-1, 1):
            eye_open(sx, 1.15)
            cv.line([(hx + sx * (ex - r * 0.18), hy - r * 0.26), (hx + sx * (ex + r * 0.18), hy - r * 0.3)], fill=brow, w=3.5)
        nose()
        cv.ell(hx, hy + r * 0.56, r * 0.09, r * 0.13, fill=(196, 64, 74), w=3)
    elif expr in ("worry", "sad"):
        for sx in (-1, 1):
            eye_open(sx)
            cv.line([(hx + sx * (ex + r * 0.2), hy - r * 0.2), (hx + sx * (ex - r * 0.16), hy - r * 0.32)], fill=brow, w=3.5)
        nose()
        if expr == "sad":
            cv.arc(hx, hy + r * 0.64, r * 0.18, r * 0.11, 200, 340, w=3.5)
            cv.ell(hx + ex, ey + r * 0.34, r * 0.04, r * 0.07, fill=(150, 205, 250), w=1.5)
        else:
            cv.line([(hx - r * 0.15, hy + r * 0.56), (hx - r * 0.05, hy + r * 0.52), (hx + r * 0.05, hy + r * 0.58), (hx + r * 0.15, hy + r * 0.54)], w=3.5)
            dx, dy = hx + r * 1.0, hy - r * 0.55
            cv.poly([(dx, dy - r * 0.26), (dx - r * 0.12, dy), (dx + r * 0.12, dy)], fill=(140, 200, 245), w=2.5)
            cv.ell(dx, dy + r * 0.02, r * 0.12, fill=(140, 200, 245), w=2.5)
    elif expr == "think":
        for sx in (-1, 1):
            eye_open(sx, 1.0, look=1.2)
        cv.line([(hx + ex - r * 0.18, hy - r * 0.3), (hx + ex + r * 0.18, hy - r * 0.2)], fill=brow, w=3.5)
        cv.line([(hx - ex - r * 0.18, hy - r * 0.18), (hx - ex + r * 0.18, hy - r * 0.2)], fill=brow, w=3.5)
        nose()
        cv.line([(hx - r * 0.1, hy + r * 0.55), (hx + r * 0.14, hy + r * 0.5)], w=3.5)
    else:
        for sx in (-1, 1):
            eye_open(sx)
            cv.line([(hx + sx * (ex - r * 0.18), hy - r * 0.2), (hx + sx * (ex + r * 0.18), hy - r * 0.2)], fill=brow, w=3.5)
        nose()
        mouth_smile()


# ───────────── 배경 장면 ─────────────
def _grad(cv: Cv, y0, y1, c0, c1):
    for y in range(int(y0), int(y1)):
        t = (y - y0) / max(1, y1 - y0)
        cv.d.line((0, y * K, PW * K, y * K), fill=tuple(int(c0[i] * (1 - t) + c1[i] * t) for i in range(3)), width=K)


def _cloud(cv, x, y, s=1.0, a=235):
    for dx, dy, rr_ in ((0, 0, 46), (52, -16, 58), (110, 0, 46), (56, 14, 50)):
        cv.ell(x + dx * s, y + dy * s, rr_ * s, rr_ * 0.7 * s, fill=(255, 255, 255, a), outline=None)


def scene(cv: Cv, kind: str):
    if kind == "room":
        _grad(cv, 0, PH, (252, 240, 222), (246, 226, 200))
        cv.rr(-20, 600, PW + 20, PH + 20, 0, fill=(214, 176, 138), outline=None)
        cv.rr(-20, 590, PW + 20, 612, 0, fill=(190, 150, 112), outline=None)
        cv.rr(580, 90, 900, 420, 14, fill=(190, 226, 250), w=6)
        cv.line([(740, 90), (740, 420)], w=6)
        cv.line([(580, 255), (900, 255)], w=6)
        _cloud(cv, 620, 170, 0.5, 230)
        cv.rr(40, 130, 220, 260, 10, fill=(255, 250, 240), w=5)  # 액자(라켓)
        racket(cv, 80, 232, -50, 0.3)
        return
    sky = {"sunset": ((255, 178, 138), (255, 226, 186))}.get(kind, ((150, 206, 244), (222, 242, 252)))
    _grad(cv, 0, 520, sky[0], sky[1])
    if kind == "sunset":
        cv.ell(700, 300, 80, fill=(255, 238, 190), outline=None)
    else:
        _cloud(cv, 90, 120, 0.8)
        _cloud(cv, 600, 80, 1.0)
    tree = (86, 150, 108) if kind != "sunset" else (170, 112, 96)
    for x in range(-40, PW + 80, 110):  # 멀리 나무
        cv.ell(x, 400, 74, 90, fill=tree, outline=None)
    cv.rr(-20, 330, PW + 20, 350, 0, fill=(96, 118, 142), outline=None)  # 펜스
    for x in range(-40, PW + 60, 26):
        cv.line([(x, 350), (x + 26, 470)], fill=(130, 150, 172), w=1.6)
        cv.line([(x + 26, 350), (x, 470)], fill=(130, 150, 172), w=1.6)
    cv.rr(-20, 466, PW + 20, 480, 0, fill=(96, 118, 142), outline=None)
    floor = ((86, 168, 120), (74, 150, 106)) if kind != "sunset" else ((214, 148, 108), (196, 128, 92))
    _grad(cv, 480, PH, floor[0], floor[1])  # 코트
    lc = (252, 252, 246)
    cv.line([(-20, 580), (PW + 20, 580)], fill=lc, w=7)
    cv.line([(150, 480), (-60, PH)], fill=lc, w=7)
    cv.line([(PW - 150, 480), (PW + 60, PH)], fill=lc, w=7)
    cv.line([(PW // 2, 580), (PW // 2, PH)], fill=lc, w=7)
    if kind == "wall":
        cv.soft(lambda c: c.rr(54, 200, 590, 560, 8, fill=(0, 0, 0, 50), outline=None))
        cv.rr(40, 170, 580, 520, 8, fill=(156, 172, 190), w=5)
        for i in range(8):
            cv.line([(40 + i * 67.5, 172), (40 + i * 67.5, 518)], fill=(142, 158, 178), w=2)
        cv.line([(42, 360), (578, 360)], fill=WHITE, w=7)
        cv.rr(40, 500, 580, 520, 0, fill=(130, 146, 164), outline=None)
    elif kind == "group":
        for bx in (50, 700):
            cv.rr(bx, 540, bx + 210, 590, 10, fill=(190, 142, 98), w=4)
            cv.line([(bx + 20, 590), (bx + 16, 650)], w=6)
            cv.line([(bx + 190, 590), (bx + 194, 650)], w=6)
    else:  # 네트
        cv.rr(330, 468, 640, 560, 0, fill=(255, 255, 255, 50), outline=None)
        for x in range(330, 641, 22):
            cv.line([(x, 470), (x, 556)], fill=(230, 236, 240), w=1.6)
        for y in range(470, 557, 22):
            cv.line([(330, y), (640, y)], fill=(230, 236, 240), w=1.6)
        cv.rr(326, 464, 644, 476, 3, fill=WHITE, w=3)


# ───────────── 말풍선·자막 ─────────────
def _words(cv: Cv, text: str, size: int, max_w: float) -> list[str]:
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = f"{cur} {word}".strip()
            if cur and cv.textlen(trial, size) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    return lines


def bubble(cv: Cv, text, head, kind="say", x=None, y=None, max_w=560):
    hx, hy, r, top = head
    for size in (46, 42, 38, 34):
        lines = _words(cv, text, size, max_w - 56)
        if len(lines) <= 2:
            break
    tw = max(cv.textlen(t, size) for t in lines)
    w, h = tw + 56, len(lines) * (size * 1.3) + 36
    y = max(24, top - h - 48) if y is None else y
    bx = min(max(hx - w / 2, 20), PW - w - 20) if x is None else x
    cv.soft(lambda c: c.rr(bx + 6, y + 8, bx + w + 6, y + h + 8, 34, fill=(0, 0, 0, 40), outline=None))
    if kind == "think":
        cv.ell(hx - 20, y + h + 24, 15, fill=WHITE, w=3.5)
        cv.ell(hx - 14, y + h + 50, 8, fill=WHITE, w=3.5)
        cv.rr(bx, y, bx + w, y + h, 44, fill=WHITE, w=4)
    else:
        tx = min(max(hx, bx + 50), bx + w - 50)
        cv.poly([(tx - 18, y + h - 8), (tx + 18, y + h - 8), (hx, min(top + 6, y + h + 56))], fill=WHITE, w=4)
        cv.rr(bx, y, bx + w, y + h, 34, fill=WHITE, w=4)
        cv.rr(tx - 16, y + h - 9, tx + 16, y + h + 1, 0, fill=WHITE, outline=None)
    for i, t in enumerate(lines):
        cv.text(bx + 28, y + 18 + i * size * 1.3, t, size)
    return bx, y, w, h


def _frame(cfg, idx: int, total: int, panel: Image.Image, label: str, caption: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (14, 30, 28))
    d = ImageDraw.Draw(img)
    render._brand_bar(d, cfg, cfg["accent_color"], f"{idx}/{total}")
    mask = Image.new("L", panel.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, panel.size[0], panel.size[1]), 36, fill=255)
    img.paste(panel.convert("RGB"), (60, 130), mask)
    d.rounded_rectangle((60, 130, 60 + PW, 130 + PH), 36, outline=(244, 246, 240), width=6)
    lab = _font("bold", 32)
    lw = d.textlength(label, font=lab)
    d.rounded_rectangle((70, 1036, 70 + lw + 40, 1088), 26, fill=_hex(cfg["accent_color"]))
    d.text((90, 1042), label, font=lab, fill=(20, 30, 28))
    for size, maxl in ((44, 3), (40, 3), (36, 4), (32, 4)):  # 글이 길면 한 단계씩 줄인다
        f = _font("bold", size)
        lines = render._wrap(d, caption, f, W - 140)
        if len(lines) <= maxl:
            break
    y = 1110
    for t in lines[:4]:
        d.text((70, y), t, font=f, fill=(255, 255, 255))
        y += int(size * 1.42)
    return img


# ───────────── 컷·슬라이드 ─────────────
def _positions(n: int, has_prop: bool) -> tuple[list[int], float]:
    if n == 1:
        return ([670] if has_prop else [520]), 1.22
    if n == 2:
        return ([300, 690] if not has_prop else [470, 780]), 1.1
    return [190, 480, 770][:n], 0.98


def _panel(p: dict) -> Image.Image:
    cv = Cv(PW, PH)
    scene(cv, p.get("scene", "court"))
    props = p.get("props", [])
    if "phone" in props:
        phone(cv, 60, 300, lines=[tuple(c) for c in p.get("chat", [["me", "같이 칠 사람?"], ["you", "…"]])])
    if "calendar" in props:
        calendar(cv, 50, 320)
    if "bag" in props:
        bag(cv, 90, 600)
    cast = p.get("cast") or [{"who": "lead"}]
    xs, sc = _positions(len(cast), any(k in props for k in ("phone", "calendar")) or p.get("scene") == "wall")
    heads = []
    for c, x in zip(cast, xs):
        args = (c.get("who", "lead"),)
        kw = (sc, c.get("expr", "normal"), c.get("pose", "down"))
        if c.get("flip", False):
            tmp = Cv(PW, PH)
            hx, hy, r, top = person(tmp, args[0], PW - x, 840, *kw)
            cv.img.alpha_composite(tmp.img.transpose(Image.FLIP_LEFT_RIGHT))
            hx = PW - hx
        else:
            hx, hy, r, top = person(cv, args[0], x, 840, *kw)
        heads.append((hx, hy, r, top))
    if "ball" in props:
        ball(cv, xs[0] + (-250 if cast[0].get("flip", False) else 250), 740)
    for s_ in p.get("sfx", []):
        sfx(cv, s_["text"], s_["x"], s_["y"], s_.get("size", 90), s_.get("rot", -8))
    if p.get("badge"):
        badge(cv, p["badge"], PW - 24, 24) if p.get("badge_at", "right") == "right" else badge(cv, p["badge"], 24, 24, anchor="left")
    bs = p.get("bubbles", [])
    for i, b in enumerate(bs):
        who = min(b.get("who", 0), len(heads) - 1)
        place = {}
        if len(bs) > 1:  # 두 말풍선이 겹치지 않게 나눠 놓는다
            place = dict(x=24 if i == 0 else None, y=24 if i == 0 else 170, max_w=470)
        elif p.get("badge"):
            place = dict(y=96)
        bubble(cv, b["text"], heads[who], b.get("type", "say"), **place)
    return cv.done()


def _before_after(left: str, right: str) -> Image.Image:
    """왼쪽: 그대로 두면(흐리게) / 오른쪽: 해보면(밝게). 한 컷 안에서 비포·애프터."""
    cv = Cv(PW, PH)
    scene(cv, "court")
    cv.rr(0, 0, PW // 2, PH, 0, fill=(70, 78, 92, 150), outline=None)  # 왼쪽을 흐리게
    cv.line([(PW // 2, 0), (PW // 2, PH)], fill=WHITE, w=8)
    person(cv, "lead", 250, 840, 0.98, "sad", "down")
    bag(cv, 100, 700)
    person(cv, "lead", 710, 840, 0.98, "cheer", "cheer")
    ball(cv, 860, 700)
    badge(cv, left, 24, 24, fg=(255, 200, 190), bg=(60, 34, 36), anchor="left", size=34)
    badge(cv, right, PW - 24, 24, size=34)
    return cv.done()


def render_storybrand(cfg: dict, s: dict) -> list[Image.Image]:
    """스토리브랜드 7단계에 맞춘 8장 캐러셀(표지·문제·가이드·계획 3·비포/애프터·행동 촉구)."""
    steps = s["steps"][:3]
    total = 5 + len(steps)
    out = []
    # 1. 캐릭터가 원하는 것 + 스토리 갭(질문) — 표지
    cv = Cv(PW, PH)
    scene(cv, "court")
    person(cv, "lead", 520, 850, 1.3, "worry", "racket")
    cv.soft(lambda c: c.rr(30, 30, PW - 30, 262, 34, fill=(0, 0, 0, 40), outline=None))
    cv.rr(30, 26, PW - 30, 256, 34, fill=(255, 255, 255), w=4)
    img = _frame(cfg, 1, total, cv.done(), s.get("tag", "테린이 고민"), "끝까지 넘기면 방법이 보여요 →")
    d = ImageDraw.Draw(img)
    for size in (72, 64, 58, 52):
        f = _font("bold", size)
        lines = [ln for para in s["headline"].split("\n") for ln in render._wrap(d, para, f, PW - 130)]
        if len(lines) <= 2:
            break
    lines = lines[:2]  # 너무 긴 제목은 두 줄까지만(박스 밖으로 넘치지 않게)
    lh = int(size * 1.25)
    y = 130 + 26 + (230 - len(lines) * lh) // 2
    for t in lines:
        d.text((60 + 42, y), t, font=f, fill=INK)
        y += lh
    out.append(img)
    # 2. 난관: 악당 1명 + 외적·내적 문제
    pr = s["problem"]
    p2 = {"scene": "room", "props": ["phone"], "chat": s.get("chat", [["me", "같이 칠 사람?"], ["you", "…"], ["you", "다음에!"]]),
          "cast": [{"who": "lead", "expr": "sad", "pose": "down"}], "badge": f"오늘의 악당 · {s['villain']}",
          "bubbles": [{"who": 0, "text": s.get("problem_bubble", pr["internal"]), "type": "think"}]}
    out.append(_frame(cfg, 2, total, _panel(p2), "문제", f"{pr['external']} {pr['internal']}"))
    # 3. 가이드: 공감 + 권위
    g = s["guide"]
    p3 = {"scene": "court", "cast": [{"who": "lead", "expr": "surprised", "pose": "down"}, {"who": "coach", "expr": "happy", "pose": "point", "flip": True}],
          "bubbles": [{"who": 1, "text": g["empathy"]}]}
    out.append(_frame(cfg, 3, total, _panel(p3), "가이드", g["authority"]))
    # 4~. 계획: 징검다리 3단계
    # 단계마다 장면을 고를 수 있다(없으면 코트). wall은 벽치기, group은 여럿이 모이는 장면일 때만 쓴다.
    defaults = [dict(scene="court", expr="think", pose="racket", props=["ball"]),
                dict(scene="court", expr="happy", pose="wave"),
                dict(scene="court", expr="happy", pose="racket", props=["ball"])]
    for i, st in enumerate(steps):
        d_ = {**defaults[min(i, 2)], **{k: v for k, v in st.items() if k in ("scene", "expr", "pose", "flip", "props")}}
        if d_["scene"] not in ("court", "wall", "group", "room", "sunset"):
            d_["scene"] = "court"
        if d_["pose"] not in ("down", "racket", "swing", "wave", "cheer", "point"):
            d_["pose"] = "racket"
        if d_["expr"] not in ("normal", "worry", "happy", "surprised", "sad", "think", "cheer"):
            d_["expr"] = "happy"
        if d_["scene"] == "wall":
            d_.setdefault("flip", True)
        cast = [{"who": "lead", "expr": d_["expr"], "pose": d_["pose"], "flip": d_.get("flip", False)}]
        if d_["scene"] == "group":
            cast = [{"who": "friend_f", "expr": "happy", "pose": "wave"}, {"who": "lead", "expr": d_["expr"], "pose": d_["pose"]}, {"who": "friend_m", "expr": "happy", "pose": "down"}]
        panel = {"scene": d_["scene"], "props": d_.get("props", []), "cast": cast, "badge": f"STEP {i + 1}",
                 "bubbles": [{"who": 1 if d_["scene"] == "group" else 0, "text": st["bubble"]}]}
        out.append(_frame(cfg, 4 + i, total, _panel(panel), f"STEP {i + 1}/{len(steps)}", f"{st['title']} — {st['caption']}"))
    # 비포/애프터: 걸린 것 + 성공의 구체적 모습
    ba = _before_after("그냥 두면", "해보면")
    out.append(_frame(cfg, total - 1, total, ba, "걸려 있는 것", f"{s['stakes']} 반대로 {s['success']}"))
    # 행동 촉구
    cv = Cv(PW, PH)
    scene(cv, "sunset")
    person(cv, "friend_f", 200, 830, 1.0, "happy", "wave")
    person(cv, "friend_m", 820, 830, 1.0, "happy", "down")
    person(cv, "lead", 510, 850, 1.28, "cheer", "cheer")
    c = s["cta"]
    badge(cv, "지금 해보세요", 24, 24, anchor="left", size=32)
    out.append(_frame(cfg, total, total, cv.done(), "지금 해보기", f"① {c['direct']}\n② {c['transitional']}"))
    return out
