"""'뭘 좋아하는지 모르니까 경험치를 쌓는' 실험 로직.

1) 워밍업 기간: 가장 적게 쓴 형식/문체를 우선 (single·carousel 을 번갈아).
2) 이후: 75%는 지금까지 반응이 가장 좋은 형식, 25%는 탐색.
반응 점수 = (좋아요+댓글+저장+공유) / 도달. 저장·공유에 더 큰 가중치.
"""
import random
from collections import defaultdict


def score(m: dict) -> float | None:
    if not m or "likes" not in m:
        return None
    reach = m.get("reach") or 1000  # 도달 수를 못 가져오면 같은 기준(1000)으로 환산해 비교만 가능하게 한다
    eng = m.get("likes", 0) + 2 * m.get("comments", 0) + 3 * m.get("saved", 0) + 3 * m.get("shares", 0)
    return eng / reach


def _least_used(options: list[str], used: list[str]) -> str:
    counts = {o: used.count(o) for o in options}
    low = min(counts.values())
    return random.choice([o for o, c in counts.items() if c == low])


def choose_format(cfg: dict, posts: list[dict], forced: str | None = None) -> str:
    exp = cfg["experiment"]
    if forced:
        return forced
    opts = exp["formats"]
    if len(posts) < exp["warmup_posts"]:
        return _least_used(opts, [p["format"] for p in posts])
    by = defaultdict(list)
    for p in posts:
        s = score(p.get("metrics", {}))
        if s is not None and p["format"] in opts:  # 지금 쓰지 않는 형식의 과거 성과는 제외
            by[p["format"]].append(s)
    if random.random() < exp["explore_rate"] or len(by) < len(opts):
        return random.choice(opts)
    return max(by, key=lambda f: sum(by[f]) / len(by[f]))


def choose_webtoon(cfg: dict, posts: list[dict], category: str, forced: str | None = None) -> bool:
    """이 게시물을 웹툰(인스타툰)으로 만들지. 기사 없는 고민 해결·팁·룩 카테고리에서만, 텍스트 카드와 A/B 비교한다.
    처음 min_trials번은 share 확률로 웹툰을 시도하고, 그 뒤엔 반응이 더 좋은 쪽(75%) + 탐색(25%)."""
    if forced:
        return forced == "webtoon"
    w = cfg["experiment"].get("webtoon")
    if not w or category not in w["categories"]:
        return False
    elig = [p for p in posts if p.get("category") in w["categories"]]
    n_w = sum(1 for p in elig if p.get("format") == "webtoon")
    if n_w < w.get("min_trials", 6):
        return random.random() < w.get("share", 0.5)
    by = {"webtoon": [], "carousel": []}
    for p in elig:
        sc = score(p.get("metrics", {}))
        if sc is not None and p.get("format") in by:
            by[p["format"]].append(sc)
    if random.random() < cfg["experiment"]["explore_rate"] or not by["webtoon"] or not by["carousel"]:
        return random.random() < 0.5
    return sum(by["webtoon"]) / len(by["webtoon"]) >= sum(by["carousel"]) / len(by["carousel"])


def choose_hook(cfg: dict, posts: list[dict]) -> str:
    return _least_used(cfg["experiment"]["hook_styles"], [p.get("hook", "") for p in posts])


def category_order(cfg: dict, posts: list[dict], date: str, forced: str | None = None) -> list[str]:
    """이번 게시물에 시도할 카테고리 순서(가중 무작위). 앞에서부터 시도하고 안 되면 다음으로 넘어간다.

    - 기본 가중치는 config(타깃 추정 기반). 성과가 쌓이면(카테고리당 3개 이상) 반응 좋은 쪽 가중치를 올린다.
    - 오늘 이미 올린 카테고리는 가중치를 크게 낮춰 하루 안에 다양하게 나오게 한다.
    """
    cats = cfg["categories"]
    w = {k: float(cats[k]["weight"]) for k in cats}
    by = defaultdict(list)
    for p in posts:
        sc = score(p.get("metrics", {}))
        if sc is not None and p.get("category") in w:
            by[p["category"]].append(sc)
    avg = {k: sum(v) / len(v) for k, v in by.items() if len(v) >= 3}
    if len(avg) >= 2 and sum(avg.values()) > 0:
        mean = sum(avg.values()) / len(avg)
        for k, v in avg.items():
            w[k] *= max(0.5, min(2.0, v / mean))
    for p in posts:
        if p["date"] == date and p.get("category") in w:
            w[p["category"]] *= 0.15
    order, pool = [], dict(w)
    if forced and forced in cats:
        order.append(forced)
        pool.pop(forced)
    while pool:
        keys = list(pool)
        k = random.choices(keys, weights=[pool[x] for x in keys])[0]
        order.append(k)
        pool.pop(k)
    return order


def pick_topic(cfg: dict, posts: list[dict], category: str = "tips") -> str:
    """기사가 필요 없는 카테고리(팁·고민 해결·테니스룩)의 주제: 아직 안 쓴 것 중 무작위(다 쓰면 처음부터)."""
    topics = cfg["categories"][category].get("topics") or cfg["tips_topics"]
    used = {p.get("title") for p in posts if p.get("category") == category}
    left = [t for t in topics if t not in used] or list(topics)
    return random.choice(left)


def report(posts: list[dict]) -> str:
    lines = []
    for key, label in (("format", "형식"), ("category", "카테고리"), ("hook", "헤드라인 스타일")):
        by = defaultdict(list)
        for p in posts:
            s = score(p.get("metrics", {}))
            if s is not None:
                by[p.get(key, "?")].append(s)
        lines.append(f"\n[{label}별 평균 반응 점수]")
        if not by:
            lines.append("  아직 집계된 성과가 없어요 (게시 후 1~2일 뒤부터 쌓여요).")
        for k, v in sorted(by.items(), key=lambda kv: -sum(kv[1]) / len(kv[1])):
            lines.append(f"  {k:<14} {sum(v)/len(v):.3f}  (게시물 {len(v)}개)")
    return "\n".join(lines)
