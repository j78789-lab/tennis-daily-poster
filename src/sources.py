"""공개 RSS 피드에서 최신 테니스 기사를 모으고, 선택된 기사의 본문을 가져온다.

atptour.com 은 Cloudflare 봇 차단(403) 때문에 사용하지 않는다. 차단을 우회하지 않는다.
"""
import datetime as dt
import email.utils
import html
import re
import xml.etree.ElementTree as ET

import requests

UA = "Mozilla/5.0 (compatible; TennisDigestBot/1.0)"


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _norm_link(link: str) -> str:
    return link.split("?")[0].split("#")[0].strip()


def fetch_feed(name: str, url: str) -> list[dict]:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError:
        head = r.content[:80].decode("utf-8", "replace").replace(chr(10), " ")
        raise ValueError(f"XML 아님 (HTTP {r.status_code}, {r.headers.get('content-type')}): {head}")
    items = []
    for it in root.iter("item"):
        title = _clean(it.findtext("title"))
        link = _norm_link(it.findtext("link") or "")
        if not title or not link:
            continue
        published = None
        pub = it.findtext("pubDate")
        if pub:
            try:
                published = email.utils.parsedate_to_datetime(pub)
                if published.tzinfo is None:
                    published = published.replace(tzinfo=dt.timezone.utc)
            except (TypeError, ValueError):
                pass
        items.append({
            "source": name,
            "title": title,
            "link": link,
            "summary": _clean(it.findtext("description")),
            "published": published.isoformat() if published else None,
        })
    return items


def collect(cfg: dict, seen: list[str]) -> list[dict]:
    """최근 기사 후보 목록(이미 쓴 기사 제외, 최신순)."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=cfg["lookback_hours"])
    seen_set = set(seen)
    out, titles = [], set()
    for feed in cfg["feeds"]:
        try:
            items = fetch_feed(feed["name"], feed["url"])
        except Exception as e:  # 한 피드가 실패해도 계속
            print(f"[경고] 피드 실패 {feed['name']}: {type(e).__name__}: {e}")
            continue
        for it in items:
            if it["link"] in seen_set:
                continue
            key = re.sub(r"\W+", "", it["title"].lower())
            if key in titles:
                continue
            if it["published"] and dt.datetime.fromisoformat(it["published"]) < cutoff:
                continue
            titles.add(key)
            out.append(it)
    out.sort(key=lambda x: x["published"] or "", reverse=True)
    return out[: cfg["max_candidates"]]


def fetch_article_text(url: str, fallback: str = "") -> str:
    """본문 추출. 실패하면 RSS 요약문으로 대체. 요약용 입력으로만 쓴다."""
    try:
        import trafilatura

        r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
        r.raise_for_status()
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False)
        if text and len(text) > 300:
            return text[:6000]
    except Exception as e:
        print(f"[경고] 본문 추출 실패({type(e).__name__}), RSS 요약으로 대체")
    return fallback
