"""상태 저장(data/state.json): 이미 쓴 기사, 게시 기록, 성과 지표, 대기 중인 게시물."""
import datetime as dt
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
POSTS_DIR = Path(os.environ.get("POSTS_DIR", ROOT / "posts"))
KST = dt.timezone(dt.timedelta(hours=9))


def today_kst() -> str:
    return dt.datetime.now(KST).date().isoformat()


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def _path() -> Path:
    return DATA_DIR / "state.json"


def load() -> dict:
    p = _path()
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"seen": [], "posts": [], "pending": None}


def save(state: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state["seen"] = state["seen"][-500:]
    _path().write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
