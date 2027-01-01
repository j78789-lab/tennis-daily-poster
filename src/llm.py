"""Gemini REST 호출: 기사 선택, 게시물 문구 작성, 배경 이미지 생성.
MOCK=1 이면 API 를 호출하지 않고 샘플 내용을 돌려준다(오프라인 테스트용).
"""
import base64
import io
import json
import os
import re
import time

import requests
from PIL import Image

API = "https://generativelanguage.googleapis.com/v1beta/models"
MOCK = os.environ.get("MOCK") == "1"

IMAGE_GUARD = (
    " Stylized editorial illustration or cinematic photo-style scene of tennis. "
    "Do NOT depict any real, identifiable person or likeness; show anonymous silhouettes or "
    "players from behind/far away only. No text, letters, numbers, logos, watermarks or brand marks. "
    "Vertical 4:5 composition, dramatic lighting, empty space in the lower half for text overlay."
)


def _key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY 가 설정되지 않았어요.")
    return key


def _generate(model: str, body: dict, retries: int = 4) -> dict:
    url = f"{API}/{model}:generateContent"
    last = None
    for attempt in range(retries):
        try:
            r = requests.post(url, headers={"x-goog-api-key": _key()}, json=body, timeout=180)
        except requests.RequestException as e:
            last = type(e).__name__
        else:
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Gemini 호출 실패 ({model}): {last}")


_DISCOVERED: dict[str, list[str]] = {}


def _discover(kind: str) -> list[str]:
    """모델 목록 API 에서 generateContent 를 지원하는 모델을 찾는다 (kind: text | image)."""
    if kind in _DISCOVERED:
        return _DISCOVERED[kind]
    names: list[str] = []
    try:
        r = requests.get(f"{API}?pageSize=200", headers={"x-goog-api-key": _key()}, timeout=30)
        r.raise_for_status()
        for m in r.json().get("models", []):
            name = m["name"].split("/", 1)[-1]
            if "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            is_image = "image" in name
            if kind == "image" and is_image and "preview" not in name:
                names.append(name)
            elif kind == "text" and "flash" in name and not any(
                x in name for x in ("image", "tts", "live", "audio", "embedding", "robotics", "preview")
            ):
                names.append(name)
    except Exception as e:
        print(f"[경고] 모델 목록 조회 실패: {e}")
    names.sort(reverse=True)  # 버전 숫자가 큰 최신 모델 먼저
    _DISCOVERED[kind] = names
    return names


def _generate_any(kind: str, cfg: dict, body: dict, retries: int = 4) -> dict:
    """config 의 후보 모델을 차례로 시도하고, 전부 안 되면 모델 목록에서 자동 탐색."""
    configured = cfg["models"][kind]
    tried = [configured] if isinstance(configured, str) else list(configured)
    last = None
    for phase in (0, 1):
        for model in list(tried) if phase == 0 else [m for m in _discover(kind) if m not in tried]:
            try:
                resp = _generate(model, body, retries=retries)
                if phase == 1 or model != tried[0]:
                    print(f"[정보] {kind} 모델 사용: {model}")
                return resp
            except RuntimeError as e:
                last = e
                msg = str(e)
                # 모델이 없거나 접근 불가(404/403)면 다음 후보로, 그 외 오류(400 등)는 그대로 올린다
                if "HTTP 404" not in msg and "HTTP 403" not in msg:
                    raise
                if phase == 1:
                    tried.append(model)
    raise last or RuntimeError(f"사용할 수 있는 Gemini {kind} 모델이 없어요.")


def _text_of(resp: dict) -> str:
    parts = resp["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _json_call(cfg: dict, prompt: str) -> dict:
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8},
    }
    text = _text_of(_generate_any("text", cfg, body)).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    return json.loads(text)


def pick_article(cfg: dict, candidates: list[dict], category: str = "tour", recent: list[str] | None = None) -> int | None:
    """카테고리에 맞는 기사 번호. 적합한 기사가 없으면 None (allow_none 카테고리만)."""
    cat = cfg["categories"][category]
    if MOCK or (len(candidates) == 1 and not cat.get("allow_none")):
        return 0
    listing = "\n".join(
        f"{i}. [{c['source']}] {c['title']} — {c['summary'][:160]}" for i, c in enumerate(candidates)
    )
    recent_txt = "\n".join(f"- {t}" for t in (recent or [])[:12])
    none_rule = "적합한 기사가 하나도 없으면 index 를 -1 로 하세요." if cat.get("allow_none") else "반드시 1개를 고르세요."
    prompt = (
        f"다음은 테니스 기사 후보입니다(영어 또는 한국어). 인스타그램 계정 '{cfg['brand_name']}'의 "
        f"'{cat['label']}' 게시물로 쓸 기사 1개를 고르세요.\n\n"
        f"[타깃 독자]\n{cfg['audience']}\n\n[선택 기준]\n{cat['pick_guide']}\n"
        "공통: 도박/배당, 단순 라이브블로그, 광고성 글, 테니스와 무관한 글(다른 종목·일반 스포츠 회고)은 피하세요.\n"
        + (f"[최근 올린 게시물(같은 소재 반복 금지)]\n{recent_txt}\n" if recent_txt else "")
        + f"{none_rule}\n\n{listing}\n\n"
        'JSON 으로만 답하세요: {"index": 번호, "reason": "한 줄 이유"}'
    )
    res = _json_call(cfg, prompt)
    idx = int(res.get("index", 0))
    if idx == -1 and cat.get("allow_none"):
        print(f"[정보] '{cat['label']}'에 맞는 기사가 없어요: {res.get('reason', '')}")
        return None
    return idx if 0 <= idx < len(candidates) else 0


def _shape(cfg: dict, fmt: str) -> str:
    c = cfg["carousel"]
    if fmt == "carousel":
        return (
            f'"slides": [ {{"title": "소제목(14자 이내)", "body": "핵심 내용 1~2문장(70자 이내)"}} ] '
            f"(표지 다음 슬라이드 {c['min_slides']-1}~{c['max_slides']-1}개, 순서대로 이야기가 이어지게)"
        )
    return '"summary_lines": ["핵심 한 줄(30자 이내)", ...] (2~3줄)'


def _output_spec(cfg: dict, category: str, fmt: str) -> str:
    cat = cfg["categories"][category]
    return f"""[출력 JSON]
{{
  "headline": "표지용 짧고 강한 제목 (22자 이내, 줄바꿈 없이)",
  {_shape(cfg, fmt)},
  "caption": "게시물 본문. 첫 줄은 시선을 끄는 한 줄, 이어서 핵심 3~4줄 요약, 마지막에 저장·공유를 유도하는 한마디 1개(예: '코트 가기 전에 저장해 두세요', '같이 치는 친구에게 보내 보세요'). (해시태그·출처는 쓰지 마세요)",
  "hashtags": ["#태그", ...] (10개 이내, 한국어 위주+영어 소수, 예: {cat['hashtag_hint']}),
  "image_prompt": "영어로 쓴 배경 이미지 묘사 (주제 분위기에 맞는 장면, 실존 인물 얼굴 금지, 1~2문장)"
}}"""


def compose(cfg: dict, article: dict, text: str, fmt: str, hook: str, category: str = "tour") -> dict:
    if MOCK:
        return _mock_content(fmt)
    cat = cfg["categories"][category]
    prompt = f"""당신은 한국어 테니스 인스타그램 에디터입니다. 아래 기사(영어 또는 한국어)를 바탕으로 '{cat['label']}' 게시물을 만드세요.

[타깃 독자]
{cfg['audience']}

[카테고리 지침]
{cat['compose_guide']}

[규칙]
- 반드시 한국어. 선수 이름은 한국에서 통용되는 표기(예: 얀니크 신네르, 카를로스 알카라스)를 쓰고 모르면 영문 그대로.
- 기사에 없는 사실·숫자·날짜·장소·가격·인용을 절대 지어내지 마세요. 불확실하면 빼세요.
- 기사 문장을 그대로 옮기지 말고 완전히 새 문장으로 요약하세요. 직접 인용은 쓰지 마세요.
- 말투: 친근하지만 정확한 '~했어요/~입니다' 체. 과장·낚시 금지.
- 헤드라인 스타일: {hook}

[기사]
출처: {article['source']}
제목: {article['title']}
본문:
{text}

{_output_spec(cfg, category, fmt)}"""
    return _json_call(cfg, prompt)


_HEALTH_WORDS = ("엘보", "부상", "통증", "스트레칭", "근육", "어깨", "손목", "무릎", "풋워크")
HEALTH_NOTE = "※ 통증이 계속되면 운동을 멈추고 전문의와 상담하세요."


def compose_evergreen(cfg: dict, topic: str, fmt: str, hook: str, category: str = "tips") -> dict:
    """기사 없이 '일반 테니스 상식' 주제로 쓰는 팁·룰·에티켓 게시물."""
    if MOCK:
        content = _mock_content(fmt)
    else:
        cat = cfg["categories"][category]
        prompt = f"""당신은 한국어 테니스 인스타그램 에디터입니다. 아래 주제로 '{cat['label']}' 게시물을 만드세요.

[주제]
{topic}

[타깃 독자]
{cfg['audience']}

[카테고리 지침]
{cat['compose_guide']}

[규칙]
- 반드시 한국어, 친근하지만 정확한 '~했어요/~입니다' 체. 과장·낚시 금지.
- 널리 알려진 일반 지식만 쓰세요. 특정 대회·단체·브랜드의 최신 규정, 정확한 수치, 통계, 연구 결과, 선수 일화는 확실하지 않으면 쓰지 마세요.
- 규정이 대회·단체·코트마다 다를 수 있으면 그 점을 한 줄로 밝히세요.
- 의학적 진단·치료 조언은 하지 말고 일반적인 예방 습관 수준으로만 쓰세요.
- 헤드라인 스타일: {hook}

{_output_spec(cfg, category, fmt)}"""
        content = _json_call(cfg, prompt)
    if any(w in topic for w in _HEALTH_WORDS):
        content["caption"] = content["caption"].rstrip() + "\n\n" + HEALTH_NOTE
    return content


def _gemini_image(cfg: dict, prompt: str) -> Image.Image | None:
    body = {
        "contents": [{"parts": [{"text": prompt + IMAGE_GUARD}]}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "4:5"},
        },
    }
    try:
        try:
            resp = _generate_any("image", cfg, body, retries=2)
        except RuntimeError as e:
            if "HTTP 400" not in str(e):
                raise
            body["generationConfig"].pop("imageConfig", None)  # 비율 옵션 미지원 시 재시도
            resp = _generate_any("image", cfg, body, retries=2)
        for p in resp["candidates"][0]["content"]["parts"]:
            data = (p.get("inlineData") or p.get("inline_data") or {}).get("data")
            if data:
                return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
    except Exception as e:
        print(f"[경고] Gemini 이미지 생성 실패: {e}")
    return None


CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"


def _cloudflare_image(cfg: dict, prompt: str) -> Image.Image | None:
    """Cloudflare Workers AI(FLUX.1 schnell) 무료 한도로 만든 이미지. 키가 없으면 건너뛴다."""
    account = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip().lower()  # 계정 ID는 소문자 16진수 32자리
    token = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not (account and token):
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{CF_MODEL}"
    for attempt in range(2):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                              json={"prompt": (prompt + IMAGE_GUARD)[:2000], "steps": 6}, timeout=120)
            if r.status_code == 200:
                data = (r.json().get("result") or {}).get("image")
                if data:
                    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
                print("[경고] Cloudflare 응답에 이미지가 없어요.")
                return None
            print(f"[경고] Cloudflare 이미지 생성 실패: HTTP {r.status_code} {r.text[:200]}")
            if r.status_code not in (429, 500, 502, 503, 504):
                return None
        except Exception as e:
            print(f"[경고] Cloudflare 이미지 생성 오류: {type(e).__name__}")
        time.sleep(5)
    return None


def generate_image(cfg: dict, prompt: str) -> Image.Image | None:
    """AI 배경 이미지: Gemini → Cloudflare 순으로 시도. 둘 다 안 되면 None (렌더러가 대체 배경을 만든다)."""
    if MOCK:
        return None
    for name, fn in (("Gemini", _gemini_image), ("Cloudflare", _cloudflare_image)):
        img = fn(cfg, prompt)
        if img is not None:
            print(f"[정보] AI 이미지 생성: {name}")
            return img
    print("[경고] AI 이미지를 만들지 못해 대체 배경을 써요.")
    return None


def _mock_content(fmt: str) -> dict:
    base = {
        "headline": "신네르, 결승 진출 확정",
        "caption": "이번 주 가장 뜨거운 소식이에요.\n준결승에서 안정적인 경기를 펼쳤고 결승 무대에 올랐어요.\n\n여러분은 누가 우승할 것 같나요?",
        "hashtags": ["#테니스", "#ATP", "#tennis", "#테니스뉴스"],
        "image_prompt": "A silhouette of a tennis player serving under stadium lights at dusk",
    }
    if fmt == "carousel":
        base["slides"] = [
            {"title": "경기 결과", "body": "준결승에서 두 세트 연속으로 승리하며 결승에 올랐어요."},
            {"title": "승부처", "body": "2세트 중반 연속 브레이크로 흐름을 완전히 가져왔어요."},
            {"title": "결승 상대", "body": "반대편 준결승 승자와 우승을 다툽니다."},
            {"title": "관전 포인트", "body": "서브 안정감과 랠리 싸움이 결승의 열쇠가 될 거예요."},
        ]
    else:
        base["summary_lines"] = ["준결승을 두 세트로 마무리", "연속 브레이크로 흐름 장악", "결승 상대는 곧 결정"]
    return base
