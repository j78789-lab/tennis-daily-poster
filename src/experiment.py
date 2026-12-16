"""'뭘 좋아하는지 모르니까 경험치를 쌓는' 실험 로직.

1) 워밍업 기간: 가장 적게 쓴 형식/문체를 우선 (single·carousel 을 번갈아).
2) 이후: 75%는 지금까지 반응이 가장 좋은 형식, 25%는 탐색.
반응 점수 = (좋아요+댓글+저장+공유) / 도달. 저장·공유에 더 큰 가중치.
"""
import random
from collections import defaultdict


def score(m: dict) -> float | None:
    reach = m.get("reach")
    if not reach:
        return None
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


def choose_hook(cfg: dict, posts: list[dict]) -> str:
    return _least_used(cfg["experiment"]["hook_styles"], [p.get("hook", "") for p in posts])


def report(posts: list[dict]) -> str:
    lines = []
    for key, label in (("format", "형식"), ("hook", "헤드라인 스타일")):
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
