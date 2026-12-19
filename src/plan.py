"""하루 게시 계획: 아침 1회(고정) + 낮 시간대 불규칙 N회.

표준 라이브러리만 쓴다(워크플로가 30분마다 가볍게 '지금 올릴 차례인가?'만 확인하려고).
계획은 날짜를 씨앗으로 한 무작위라서 같은 날에는 언제 계산해도 같은 시각이 나온다(저장 불필요).

  python -m src.plan           GitHub Actions 용: due=true/false, slot=번호 를 출력
  python -m src.plan --show    오늘(또는 지정 날짜)의 게시 계획을 사람이 보기 좋게 출력
"""
import datetime as dt
import random
import sys

from . import state as st


def _hm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _fmt(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def day_plan(cfg: dict, date_str: str) -> list[dict]:
    s = cfg["schedule"]
    rnd = random.Random(f"plan-{date_str}")
    morning = _hm(s["morning_time"])
    lo, hi, gap = _hm(s["window_start"]), _hm(s["window_end"]), s["min_gap_minutes"]
    extras: list[int] = []
    for _ in range(2000):
        if len(extras) >= s["extra_posts"]:
            break
        t = rnd.randrange(lo, hi, 5)
        if all(abs(t - x) >= gap for x in [morning] + extras):
            extras.append(t)
    plan = [{"slot": 0, "minute": morning}]
    plan += [{"slot": i + 1, "minute": t} for i, t in enumerate(sorted(extras))]
    return plan


def next_due(cfg: dict, state: dict, now: dt.datetime) -> dict | None:
    s = cfg["schedule"]
    today = now.date().isoformat()
    posts = [p for p in state["posts"] if p["date"] == today]
    done = {p.get("slot", 0) for p in posts}  # slot 기록이 없는 예전 게시물 = 아침 게시물
    times = [dt.datetime.fromisoformat(p["posted_at"]) for p in posts if p.get("posted_at")]
    last = max(times) if times else None
    now_min = now.hour * 60 + now.minute
    for sl in day_plan(cfg, today):
        if sl["slot"] in done or now_min < sl["minute"]:
            continue
        if now_min > min(sl["minute"] + s["grace_minutes"], _hm(s["hard_stop"])):
            continue  # 너무 늦어진 슬롯은 건너뛴다
        if last and (now - last).total_seconds() < s["post_gap_minutes"] * 60:
            continue  # 방금 올렸으면 간격을 둔다
        return sl
    return None


def main() -> None:
    cfg = st.load_config()
    now = dt.datetime.now(st.KST)
    if "--show" in sys.argv:
        date = next((a for a in sys.argv[1:] if not a.startswith("--")), now.date().isoformat())
        for sl in day_plan(cfg, date):
            print(f"  슬롯 {sl['slot']}  {_fmt(sl['minute'])}  {'(아침·투어 이슈 고정)' if sl['slot'] == 0 else '(카테고리 무작위)'}")
        return
    sl = next_due(cfg, st.load(), now)
    if sl is None:
        print("due=false")
        print(f"[계획] 지금({now:%H:%M}) 올릴 차례가 아니에요.", file=sys.stderr)
    else:
        print("due=true")
        print(f"slot={sl['slot']}")
        print(f"[계획] 슬롯 {sl['slot']} ({_fmt(sl['minute'])} 예정)을 지금 올려요.", file=sys.stderr)


if __name__ == "__main__":
    main()
