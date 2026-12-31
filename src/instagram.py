"""Instagram API (통합 로그인 + 시스템 사용자 토큰, graph.facebook.com) 게시·성과 조회.
시스템 사용자 토큰은 만료되지 않아서 토큰 갱신 로직은 필요 없다."""
import os
import time

import requests

from . import state

VERSION = os.environ.get("IG_API_VERSION", "v23.0")
HOST = os.environ.get("IG_GRAPH_HOST", "https://graph.facebook.com")
BASE = f"{HOST}/{VERSION}"


METRIC_ERRORS: list[str] = []  # 지표 수집 실패 이유(워크플로 로그를 안 봐도 data/insights_last.txt 로 확인)


class IGError(RuntimeError):
    pass


class Instagram:
    def __init__(self):
        self.token = os.environ.get("IG_ACCESS_TOKEN")
        if not self.token:
            raise IGError("IG_ACCESS_TOKEN 이 설정되지 않았어요.")
        # 계정 ID 는 비밀이 아니라서 config.json 에 둔다 (환경변수가 우선)
        self.uid = os.environ.get("IG_USER_ID") or state.load_config().get("ig_user_id")
        if not self.uid:
            raise IGError("IG_USER_ID (또는 config.json 의 ig_user_id)가 필요해요.")

    # 토큰이 에러 메시지에 섞이지 않도록 requests 예외 대신 직접 만든 예외를 던진다
    def _call(self, method: str, path: str, **params) -> dict:
        params["access_token"] = self.token
        try:
            if method == "GET":
                r = requests.get(f"{BASE}/{path}", params=params, timeout=60)
            else:
                r = requests.post(f"{BASE}/{path}", data=params, timeout=60)
        except requests.RequestException as e:
            raise IGError(f"네트워크 오류: {type(e).__name__}") from None
        if r.status_code >= 400:
            raise IGError(f"{method} {path} → HTTP {r.status_code}: {r.text[:500]}")
        return r.json()

    def _wait_container(self, cid: str, timeout: int = 180) -> None:
        end = time.time() + timeout
        while time.time() < end:
            st = self._call("GET", cid, fields="status_code").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise IGError(f"컨테이너 {cid} 처리 실패: {st}")
            time.sleep(4)
        raise IGError(f"컨테이너 {cid} 처리 시간 초과")

    def publish_single(self, image_url: str, caption: str) -> str:
        c = self._call("POST", f"{self.uid}/media", image_url=image_url, caption=caption)["id"]
        self._wait_container(c)
        return self._call("POST", f"{self.uid}/media_publish", creation_id=c)["id"]

    def publish_carousel(self, image_urls: list[str], caption: str) -> str:
        kids = []
        for u in image_urls:
            kid = self._call("POST", f"{self.uid}/media", image_url=u, is_carousel_item="true")["id"]
            kids.append(kid)
        for kid in kids:
            self._wait_container(kid)
        parent = self._call(
            "POST", f"{self.uid}/media", media_type="CAROUSEL", children=",".join(kids), caption=caption
        )["id"]
        self._wait_container(parent)
        return self._call("POST", f"{self.uid}/media_publish", creation_id=parent)["id"]

    def permalink(self, media_id: str) -> str | None:
        try:
            return self._call("GET", media_id, fields="permalink").get("permalink")
        except IGError:
            return None

    def metrics(self, media_id: str) -> dict:
        out = {}
        try:
            d = self._call("GET", media_id, fields="like_count,comments_count")
            out["likes"] = d.get("like_count", 0)
            out["comments"] = d.get("comments_count", 0)
        except IGError as e:
            print(f"[경고] 기본 지표 실패 {media_id}: {e}")
        for metric in ("reach", "saved", "shares", "views"):  # 하나가 지원되지 않아도 나머지는 가져온다
            try:
                d = self._call("GET", f"{media_id}/insights", metric=metric)
                v = d["data"][0]
                out[metric] = (v.get("values") or [{}])[0].get("value", v.get("total_value", {}).get("value", 0))
            except (IGError, KeyError, IndexError) as e:
                msg = f"지표 '{metric}' 수집 실패 {media_id}: {str(e)[:260]}"
                print(f"[경고] {msg}")
                METRIC_ERRORS.append(msg)
        return out


def wait_for_url(url: str, tries: int = 12, delay: int = 10) -> None:
    """push 직후에는 raw URL 이 잠깐 404 일 수 있어 공개될 때까지 기다린다."""
    for _ in range(tries):
        try:
            r = requests.head(url, allow_redirects=True, timeout=20)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                return
        except requests.RequestException:
            pass
        time.sleep(delay)
    raise IGError(f"이미지 URL 이 공개되지 않았어요: {url}")
