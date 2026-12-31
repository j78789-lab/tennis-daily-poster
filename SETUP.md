# 설정 가이드

현재 상태와 남은 일을 정리한 문서예요. Meta 화면 문구는 자주 바뀌어서 메뉴 이름이 조금 다를 수 있어요.

## 이미 끝난 것 (Meta 쪽)

- Meta 개발자 계정 등록 (전화번호는 "제한된 사용"이 아닌 **일반 번호**로 등록해야 인증이 통과돼요)
- 앱 **Tennis Daily Poster** 생성 (이용 사례: Instagram에서 메시지 및 콘텐츠 관리)
- 비즈니스 포트폴리오 **보통사람을 위한 테니스채널** 생성, 앱 연결
- Instagram API 구성(통합 로그인) 생성
- `ordinary_tennis` 를 Instagram 테스터로 초대·수락
- 액세스 토큰 발급 (**시스템 사용자 토큰: 만료되지 않아요**)
- 인스타 계정 ID `17841459594501205` → `config.json` 의 `ig_user_id` (비밀 값이 아니에요)

> 새 Meta 앱은 예전 "Instagram 로그인" 방식이 아니라 통합 로그인 + `graph.facebook.com` 을 써요. 코드도 그렇게 맞춰져 있어요.

## 남은 일

### 1. Gemini API 키

<https://aistudio.google.com/apikey> → **Create API key**.
이미지 생성 모델은 결제(Billing) 등록이 필요할 수 있어요. 하루 1~6장이라 비용은 작아요.
모델 이름은 `config.json` 의 `models` 에서 바꿀 수 있어요.

### 2. GitHub 저장소 + Secrets

PC가 꺼져 있어도 돌아가도록 **GitHub Actions** 가 매일 실행해요 (무료).

1. GitHub 에서 새 저장소 생성 — **Public**. (인스타가 이미지를 가져가려면 공개 URL 이 필요해서, 생성한 이미지를 저장소의 `raw.githubusercontent.com` 주소로 써요.)
2. 이 폴더 올리기:

```powershell
cd "E:\클로드코드\인스타그램"
git add .
git commit -m "인스타그램 자동 게시 파이프라인"
git remote add origin https://github.com/<내계정>/<저장소이름>.git
git push -u origin main
```

3. 저장소 → **Settings → Secrets and variables → Actions → New repository secret**:

| 이름 | 값 |
|---|---|
| `GEMINI_API_KEY` | Gemini 키 |
| `IG_ACCESS_TOKEN` | 인스타 액세스 토큰 |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | (선택) 무료 AI 이미지(Cloudflare Workers AI, FLUX schnell). Gemini 이미지가 한도 초과일 때 자동으로 대신 써요. 토큰은 'Workers AI' 권한만 주세요 |

4. **Actions 탭 → daily-instagram-post → Run workflow** 에서 먼저 `dry_run` 을 켜고 실행해 보세요. 이미지는 저장소 `posts/날짜/` 에 올라와요. 괜찮으면 `dry_run` 을 끄고 한 번 더 실행해 실제로 올려 보세요.
5. 이후엔 **하루 3번** 자동으로 올라가요: 아침 7시 이후 1번(투어 이슈 고정) + 06~20시 사이 불규칙 2번(카테고리 무작위). 워크플로는 30분마다 깨어나 '지금 올릴 차례인가?'만 확인하고, 시각은 `config.json` 의 `schedule` 에서 바꿔요. 오늘·내일 계획은 `python -m src.plan --show [날짜]` 로 볼 수 있어요.

### 3. 로컬 테스트 (선택)

```powershell
cd "E:\클로드코드\인스타그램"
pip install -r requirements.txt
copy .env.example .env      # .env 를 열어 GEMINI_API_KEY, IG_ACCESS_TOKEN 입력
python -m src.main check    # 인스타 토큰·계정 연결 확인 (게시 안 함)
python -m src.main generate # 기사 수집 → 요약 → 이미지 생성 (업로드 안 함)
```

API 키 없이 레이아웃만 보려면 `MOCK=1` 로 실행하세요.

### 4. 계정 보안 복구

전화번호를 다시 등록하는 과정에서 Facebook **2단계 인증이 꺼졌어요.** Facebook → 설정 → 계정 센터 → 비밀번호 및 보안 → 2단계 인증 에서 다시 켜세요.

## 운영 메모

- **실험 로직**: 모든 게시물은 캐러셀이에요(2026-12-16 결정). 헤드라인 스타일 4종을 돌려가며 반응을 기록해요. 단일 이미지도 다시 섞으려면 `config.json` 의 `experiment.formats` 에 "single" 을 추가하세요. `python -m src.main insights` 로 스타일별 평균 반응 점수를 볼 수 있어요.
- **카테고리 4종**(`config.json` 의 `categories`): 투어 이슈·비하인드(BBC·Guardian·테니스피플), 장비·신상·테니스룩(Tennis Nerd·Racquet), 실전 팁·룰·에티켓(기사 없이 일반 상식 주제 목록 `tips_topics` 에서), 국내 코트·대회(테니스피플). 기사가 필요한 카테고리에 맞는 기사가 없으면 다른 카테고리로 넘어가고, 그날 이미 올린 카테고리는 덜 나오게 해요. 반응 데이터가 카테고리당 3개 이상 쌓이면 반응 좋은 카테고리 비중이 올라가요.
- **타깃 추정**: `config.json` 의 `audience` 는 통계가 아니라 추정이에요. 팔로워 100명 이상이면 `python -m src.main demographics` 로 실제 연령·성별을 보고 고치세요(이 명령은 아직 실계정으로 검증 안 됨).
- **기사 출처**: `atptour.com` 은 봇 차단(Cloudflare)이라 쓸 수 없어요. ESPN 피드도 GitHub 서버에서는 봇 확인 페이지가 와서 뺐어요. 우회하지 않아요. 피드는 `config.json` 의 `feeds` 에서 바꿀 수 있어요.
- **팁 카테고리 주의**: 기사 출처가 없어서 AI 가 일반 상식으로 써요. 규정·수치를 지어내지 않게 지시하고, 부상 관련 주제에는 '전문의 상담' 문구를 자동으로 붙여요. 그래도 가끔 훑어보세요.
- **저작권/안전**: 기사 문장을 그대로 옮기지 않고 새로 요약하며, 캡션에 출처와 'AI 생성 이미지'를 밝혀요. AI 이미지는 실존 인물 얼굴을 그리지 않게 지시해요. 기사 사진은 쓰지 않아요.
- **한도**: 인스타 API 는 24시간에 50개까지 게시 가능해요(하루 3개면 여유 있어요).
- **수동 실행**: Actions → Run workflow 는 계획과 별개로 지정한 카테고리 1개를 바로 올려요(`dry_run` 으로 시험 가능).
- **실패 알림**: Actions 가 실패하면 GitHub 가 이메일로 알려줘요.
- **앱 모드**: 이 앱은 개발 모드라 본인(역할이 있는 계정)에게만 동작해요. 본인 계정에 올리는 용도로는 앱 검수가 필요 없어요.

## 2026-12-31 개선 반영 (성과 분석 기반)
- 투어 카테고리가 테니스가 아닌 기사(가디언의 스포츠 회고 등)를 고르지 않게 했고, 맞는 기사가 없으면 -1 → 팁·장비로 넘어가요. 최근 14개 게시물과 같은 소재도 피해요.
- 추가 게시 시간대를 12:00~22:00로 옮겼어요(팔로워는 저녁에 가장 활발, 오전 9~12시 게시물 반응이 가장 낮았어요). 워크플로 cron 은 한국시간 22:37 까지.
- 팁 가중치 3→4. 마지막 장에 "같이 치는 친구에게도 보내 주세요", 캡션 끝에 저장·공유 유도 문구.
- 성과 수집: 도달·저장·공유·조회 지표 수집 실패 시 이유를 로그에 남겨요. 도달 수를 못 가져와도 좋아요 기준으로 점수를 매겨요.
- (2026-12-31) 새 카테고리 2개: `worry`(테린이 고민 해결: 레슨비·코트 예약·혼자 시작·긴장 등 20개 주제)와 `look`(테니스룩·코디: 16개 주제). 둘 다 기사 없이 주제 목록에서 고르고(`config.json` 의 각 카테고리 `topics`), 팁 가중치는 3, 고민 3, 룩 2. 수동 실행의 카테고리 선택지에도 추가.

## 웹툰(인스타툰) 형식 실험 (2026-12-31)
- 고민 해결·팁·테니스룩 카테고리에서 가끔 만화 형식(`format: webtoon`, 8장)으로 올라가요. 그림·글자는 코드로 직접 그려서 AI 이미지를 쓰지 않아요.
- 처음 6번은 50% 확률로 시도하고, 그 뒤엔 텍스트 카드와 반응(좋아요·댓글·저장·공유)을 비교해 더 좋은 쪽을 늘려요(탐색 25%). 설정은 `config.json`의 `experiment.webtoon`.
- 스토리 작성이 실패하면 자동으로 기존 텍스트 카드로 넘어가요. 강제로 만들려면 `python -m src.main generate --category worry --format webtoon`.
- 스토리 원칙(스토리브랜드 7단계)은 `docs/story_principles.md`, 그림은 `src/webtoon.py`.
