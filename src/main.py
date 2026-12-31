"""사용법:  python -m src.main <명령>
  generate [--category auto|tour|gear|tips|local|worry|look] [--slot N]   카테고리 선택 → 기사 수집·요약(또는 팁 작성) → 이미지 생성 → posts/ 에 저장
  publish                                          대기 중인 게시물을 인스타그램에 업로드
  insights                                         최근 게시물 성과 수집 + 리포트 출력
  check                                            인스타 토큰·계정 연결 확인 (게시 안 함)
  demographics                                     팔로워 연령·성별 분포 조회 (팔로워 100명 이상일 때만 제공됨)
환경변수 MOCK=1 이면 Gemini 호출 없이 샘플로 동작(오프라인 테스트).
"""
import argparse
import datetime as dt
import os
import shutil

from . import experiment, llm, render, sources, state as st, webtoon


def load_dotenv() -> None:
    p = st.ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def build_caption(cfg: dict, content: dict, footer_core: str, ai_used: bool = True) -> str:
    tags = " ".join(content.get("hashtags", [])[: cfg["hashtags_max"]])
    footer = footer_core + (" · 이미지는 AI로 생성되었습니다." if ai_used else ".")
    return f"{content['caption'].strip()}\n\n{footer}\n\n{tags}".strip()[:2200]


def _choose_source(cfg: dict, state: dict, order: list[str]):
    """카테고리 순서대로 시도해, 쓸 수 있는 (카테고리, 기사)를 찾는다. 기사가 필요 없는 카테고리는 기사=None."""
    for cat in order:
        cc = cfg["categories"][cat]
        if not cc["needs_source"]:
            return cat, None
        cands = sources.collect(cfg, state["seen"], cc["feeds"], cc.get("lookback_hours"))
        if not cands:
            print(f"[정보] '{cc['label']}' 후보 기사가 없어요. 다음 카테고리로 넘어가요.")
            continue
        idx = llm.pick_article(cfg, cands, cat, recent=[p["title"] for p in state["posts"][-14:] if p.get("source_url")])
        if idx is None:
            continue
        return cat, cands[idx]
    raise SystemExit("올릴 수 있는 카테고리가 없어요.")


def cmd_generate(cfg: dict, args) -> None:
    state = st.load()
    today = st.today_kst()
    slot = args.slot if args.slot is not None else "manual"
    forced = "tour" if slot == "0" else (None if args.category in (None, "auto") else args.category)
    order = experiment.category_order(cfg, state["posts"], today, forced)
    category, article = _choose_source(cfg, state, order)
    cc = cfg["categories"][category]

    webtoon_story = None
    if article is None and experiment.choose_webtoon(cfg, state["posts"], category, args.format):
        topic = experiment.pick_topic(cfg, state["posts"], category)
        print(f"웹툰(인스타툰) 형식 시도 · 주제: {topic}")
        try:
            webtoon_story = llm.compose_storybrand(cfg, topic, category)
        except Exception as e:  # 스토리 작성이 실패하면 기존 텍스트 카드로 넘어간다
            print(f"[경고] 웹툰 스토리 작성 실패, 텍스트 카드로 대체: {e}")
    fmt = "webtoon" if webtoon_story else experiment.choose_format(cfg, state["posts"], None if args.format == "webtoon" else args.format)
    hook = experiment.choose_hook(cfg, state["posts"])
    print(f"슬롯={slot}  카테고리={cc['label']}  형식={fmt}  헤드라인 스타일={hook}")

    if webtoon_story:
        content = webtoon_story
        content["headline"] = webtoon_story["headline"].replace("\n", " ")
        src = "테니스 일반 상식"
        footer_core = "일반적인 테니스 상식을 AI가 정리해 만화로 그렸어요. 규정은 대회·단체마다 다를 수 있어요"
        outro_note = None
        title, link = topic, ""
    elif article:
        print(f"선택한 기사: [{article['source']}] {article['title']}")
        text = sources.fetch_article_text(article["link"], article["summary"]) or article["summary"]
        content = llm.compose(cfg, article, text, fmt, hook, category)
        src = article["source"]
        footer_core = f"출처: {src} 기사를 요약·재구성했어요"
        outro_note = None
        title, link = article["title"], article["link"]
    else:
        topic = experiment.pick_topic(cfg, state["posts"], category)
        print(f"선택한 주제: {topic}")
        content = llm.compose_evergreen(cfg, topic, fmt, hook, category)
        src = "테니스 일반 상식"
        footer_core = "일반적인 테니스 상식을 AI가 정리했어요. 규정은 대회·단체마다 다를 수 있어요"
        outro_note = "일반 상식을 정리한 내용이에요. 규정은 달라질 수 있어요"
        title, link = topic, ""

    if webtoon_story:  # 그림은 코드로 직접 그리므로 AI 이미지 생성이 필요 없다
        bg, ai_used = None, False
    else:
        bg = llm.generate_image(cfg, content["image_prompt"])
        ai_used = bg is not None
        if not ai_used:
            variant = int(slot) if slot.isdigit() else 3
            bg = render.fallback_background(cfg["accent_color"], today, variant)
            render.AI_NOTE = render.AI_NOTE_LONG = ""

    if fmt == "webtoon":
        imgs = webtoon.render_storybrand(cfg, webtoon_story)
    elif fmt == "carousel":
        slides = content["slides"][: cfg["carousel"]["max_slides"] - 2]
        total = len(slides) + 2
        imgs = [render.render_cover(cfg, bg, content["headline"], src, total, cc["tag"])]
        imgs += [render.render_inner(cfg, bg, sl["title"], sl["body"], i + 2, total) for i, sl in enumerate(slides)]
        imgs.append(render.render_outro(cfg, bg, src, total, outro_note))
    else:
        imgs = [render.render_single(cfg, bg, content["headline"], content["summary_lines"][:3], src)]

    sub = f"s{slot}" if slot.isdigit() else f"m{dt.datetime.now(st.KST):%H%M}"
    out_dir = st.POSTS_DIR / today / sub
    shutil.rmtree(out_dir, ignore_errors=True)  # 재생성 시 이전 슬라이드 찌꺼기 방지
    rels = []
    for i, img in enumerate(imgs, 1):
        path = out_dir / f"{i}.jpg"
        render.save_jpeg(img, path)
        rels.append(f"posts/{today}/{sub}/{i}.jpg")

    state["pending"] = {
        "date": today,
        "slot": int(slot) if slot.isdigit() else "manual",
        "category": category,
        "format": fmt,
        "hook": hook,
        "title": title,
        "source": src,
        "source_url": link,
        "headline": content["headline"],
        "caption": build_caption(cfg, content, footer_core, ai_used),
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

    if p["format"] in ("carousel", "webtoon"):
        media_id = client.publish_carousel(urls, p["caption"])
    else:
        media_id = client.publish_single(urls[0], p["caption"])

    state["posts"].append({
        "date": p["date"], "slot": p.get("slot", 0), "category": p.get("category", "tour"),
        "posted_at": dt.datetime.now(st.KST).isoformat(timespec="seconds"),
        "format": p["format"], "hook": p["hook"], "title": p["title"],
        "source": p["source"], "source_url": p["source_url"], "media_id": media_id,
        "permalink": client.permalink(media_id), "metrics": {},
    })
    if p["source_url"]:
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
        import pathlib

        errs = sorted(set(ig.METRIC_ERRORS))
        pathlib.Path("data/insights_last.txt").write_text(
            (f"{dt.datetime.now(st.KST):%F %H:%M} KST\n" + ("\n".join(errs) if errs else "지표 수집 오류 없음")) + "\n", encoding="utf-8")
    print(experiment.report(state["posts"]))


def cmd_check(cfg: dict, args) -> None:
    """토큰·계정 ID 연결 확인(게시는 하지 않음)."""
    from . import instagram as ig

    client = ig.Instagram()
    d = client._call("GET", client.uid, fields="username,media_count")
    print(f"연결 OK: @{d.get('username')} (게시물 {d.get('media_count')}개)")


def cmd_demographics(cfg: dict, args) -> None:
    """팔로워 연령·성별 분포(인스타가 팔로워 100명 이상일 때만 제공). audience 추정을 고칠 때 참고."""
    from . import instagram as ig

    client = ig.Instagram()
    for breakdown, label in (("age", "연령대"), ("gender", "성별")):
        try:
            d = client._call("GET", f"{client.uid}/insights", metric="follower_demographics",
                             period="lifetime", metric_type="total_value", breakdown=breakdown)
            rows = d["data"][0]["total_value"]["breakdowns"][0]["results"]
            tot = sum(r["value"] for r in rows) or 1
            print(f"[{label}]")
            for r in sorted(rows, key=lambda r: -r["value"]):
                print(f"  {'/'.join(r['dimension_values']):<8} {r['value']:>5}명 ({r['value'] / tot:.0%})")
        except Exception as e:
            print(f"[{label}] 조회 실패 (팔로워 100명 미만이거나 권한 문제일 수 있어요): {e}")


def main() -> None:
    load_dotenv()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--format", choices=["single", "carousel", "webtoon"])
    g.add_argument("--category", choices=["auto", "tour", "gear", "tips", "local", "worry", "look"], default="auto")
    g.add_argument("--slot", help="계획된 슬롯 번호(0=아침). 비우면 수동 게시")
    g.add_argument("--force", action="store_true", help="(예전 옵션, 이제 무시돼요)")
    sub.add_parser("publish")
    sub.add_parser("insights")
    sub.add_parser("check")
    sub.add_parser("demographics")
    args = ap.parse_args()
    cfg = st.load_config()
    {"generate": cmd_generate, "publish": cmd_publish, "insights": cmd_insights,
     "check": cmd_check, "demographics": cmd_demographics}[args.cmd](cfg, args)


if __name__ == "__main__":
    main()
