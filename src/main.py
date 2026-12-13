"""사용법:  python -m src.main <명령>
  generate [--format single|carousel] [--force]   기사 수집 → 요약 → 이미지 생성 → posts/ 에 저장
  publish                                          대기 중인 게시물을 인스타그램에 업로드
  insights                                         최근 게시물 성과 수집 + 리포트 출력
  check                                            인스타 토큰·계정 연결 확인 (게시 안 함)
환경변수 MOCK=1 이면 Gemini 호출 없이 샘플로 동작(오프라인 테스트).
"""
import argparse
import datetime as dt
import os
import shutil

from . import experiment, llm, render, sources, state as st


def load_dotenv() -> None:
    p = st.ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def build_caption(cfg: dict, content: dict, source: str, ai_used: bool = True) -> str:
    tags = " ".join(content.get("hashtags", [])[: cfg["hashtags_max"]])
    footer = f"출처: {source} 기사를 요약·재구성했어요" + (" · 이미지는 AI로 생성되었습니다." if ai_used else ".")
    return f"{content['caption'].strip()}\n\n{footer}\n\n{tags}".strip()[:2200]


def cmd_generate(cfg: dict, args) -> None:
    state = st.load()
    today = st.today_kst()
    if not args.force and any(p["date"] == today for p in state["posts"]):
        print(f"오늘({today}) 이미 게시했어요. 다시 만들려면 --force")
        return

    candidates = sources.collect(cfg, state["seen"])
    if not candidates:
        raise SystemExit("새 기사 후보가 없어요. (모든 피드가 실패했거나 새 기사가 없음)")
    article = candidates[llm.pick_article(cfg, candidates)]
    print(f"선택한 기사: [{article['source']}] {article['title']}")

    fmt = experiment.choose_format(cfg, state["posts"], args.format)
    hook = experiment.choose_hook(cfg, state["posts"])
    print(f"형식={fmt}  헤드라인 스타일={hook}")

    text = sources.fetch_article_text(article["link"], article["summary"]) or article["summary"]
    content = llm.compose(cfg, article, text, fmt, hook)

    bg = llm.generate_image(cfg, content["image_prompt"])
    ai_used = bg is not None
    if not ai_used:
        bg = render.fallback_background(cfg["accent_color"], today)
        render.AI_NOTE = render.AI_NOTE_LONG = ""

    src = article["source"]
    if fmt == "carousel":
        slides = content["slides"][: cfg["carousel"]["max_slides"] - 2]
        total = len(slides) + 2
        imgs = [render.render_cover(cfg, bg, content["headline"], src, total)]
        imgs += [render.render_inner(cfg, bg, s["title"], s["body"], i + 2, total) for i, s in enumerate(slides)]
        imgs.append(render.render_outro(cfg, bg, src, total))
    else:
        imgs = [render.render_single(cfg, bg, content["headline"], content["summary_lines"][:3], src)]

    out_dir = st.POSTS_DIR / today
    shutil.rmtree(out_dir, ignore_errors=True)  # --force 재생성 시 이전 슬라이드 찌꺼기 방지
    rels = []
    for i, img in enumerate(imgs, 1):
        path = out_dir / f"{i}.jpg"
        render.save_jpeg(img, path)
        rels.append(f"posts/{today}/{i}.jpg")

    state["pending"] = {
        "date": today,
        "format": fmt,
        "hook": hook,
        "title": article["title"],
        "source": src,
        "source_url": article["link"],
        "headline": content["headline"],
        "caption": build_caption(cfg, content, src, ai_used),
        "files": rels,
    }
    st.save(state)
    print(f"생성 완료: {len(rels)}장 → {out_dir}")
    print("---- 캡션 ----\n" + state["pending"]["caption"])


def cmd_publish(cfg: dict, args) -> None:
    from . import instagram as ig

    state = st.load()
    p = state.get("pending")
    if not p:
        print("대기 중인 게시물이 없어요.")
        return
    base = os.environ.get("MEDIA_BASE_URL")
    if not base:
        repo = os.environ.get("GITHUB_REPOSITORY")
        if not repo:
            raise SystemExit("MEDIA_BASE_URL (또는 GITHUB_REPOSITORY) 가 필요해요.")
        base = f"https://raw.githubusercontent.com/{repo}/{os.environ.get('GITHUB_REF_NAME', 'main')}"
    client = ig.Instagram()  # 토큰이 없으면 URL 대기 전에 바로 실패
    urls = [f"{base}/{rel}" for rel in p["files"]]
    for u in urls:
        ig.wait_for_url(u)

    if p["format"] == "carousel":
        media_id = client.publish_carousel(urls, p["caption"])
    else:
        media_id = client.publish_single(urls[0], p["caption"])

    state["posts"].append({
        "date": p["date"], "format": p["format"], "hook": p["hook"], "title": p["title"],
        "source": p["source"], "source_url": p["source_url"], "media_id": media_id,
        "permalink": client.permalink(media_id), "metrics": {},
    })
    state["seen"].append(p["source_url"])
    state["pending"] = None
    st.save(state)
    print(f"게시 완료: {media_id}  {state['posts'][-1]['permalink']}")


def cmd_insights(cfg: dict, args) -> None:
    state = st.load()
    todo = [p for p in state["posts"] if p.get("media_id")]
    now = dt.datetime.now(st.KST).date()
    if todo and os.environ.get("IG_ACCESS_TOKEN"):
        from . import instagram as ig

        client = ig.Instagram()
        for p in todo:
            age = (now - dt.date.fromisoformat(p["date"])).days
            if 1 <= age <= 8:  # 반응이 안정될 때까지 며칠간 계속 갱신
                p["metrics"] = client.metrics(p["media_id"]) or p.get("metrics", {})
        st.save(state)
    print(experiment.report(state["posts"]))


def cmd_check(cfg: dict, args) -> None:
    """토큰·계정 ID 연결 확인(게시는 하지 않음)."""
    from . import instagram as ig

    client = ig.Instagram()
    d = client._call("GET", client.uid, fields="username,media_count")
    print(f"연결 OK: @{d.get('username')} (게시물 {d.get('media_count')}개)")


def main() -> None:
    load_dotenv()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--format", choices=["single", "carousel"])
    g.add_argument("--force", action="store_true")
    sub.add_parser("publish")
    sub.add_parser("insights")
    sub.add_parser("check")
    args = ap.parse_args()
    cfg = st.load_config()
    {"generate": cmd_generate, "publish": cmd_publish, "insights": cmd_insights,
     "check": cmd_check}[args.cmd](cfg, args)


if __name__ == "__main__":
    main()
