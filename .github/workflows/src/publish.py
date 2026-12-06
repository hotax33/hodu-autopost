"""매일 아침 2단계: 오전 8시까지 기다렸다가 인스타그램과 쓰레드에 캐러셀로 게시.

실행: python -m src.publish
이미지는 저장소의 media 브랜치(매일 덮어씀)에 올라간 공개 주소(raw.githubusercontent.com)로 전달한다.
인스타그램 API는 JPEG만 받기 때문에 게시에는 JPG를 쓰고, 원본 PNG는 Actions 결과물로 보관한다.
"""
import sys
import time

import requests

from .common import env, log, now_kst, post_dir, read_json, today_kst, write_json

GRAPH_VERSION = env("GRAPH_API_VERSION", "v24.0")
POST_TIME = env("POST_TIME", "08:00")  # 한국 시간


def call(method: str, url: str, **params) -> dict:
    resp = requests.request(method, url, params=params if method == "GET" else None,
                            data=params if method == "POST" else None, timeout=60)
    try:
        body = resp.json()
    except ValueError:
        body = {"raw": resp.text}
    if resp.status_code >= 400 or "error" in body:
        # 토큰이 로그에 남지 않도록 오류 내용만 출력
        raise RuntimeError(f"API 오류 ({resp.status_code}): {body.get('error', body)}")
    return body


def wait_until_post_time() -> None:
    if env("SKIP_WAIT") == "true":
        return
    hh, mm = map(int, POST_TIME.split(":"))
    target = now_kst().replace(hour=hh, minute=mm, second=0, microsecond=0)
    seconds = (target - now_kst()).total_seconds()
    if 0 < seconds < 3 * 3600:
        log(f"{POST_TIME}까지 {int(seconds // 60)}분 기다립니다.")
        time.sleep(seconds)


def image_urls(post: dict) -> list[str]:
    repo = env("GITHUB_REPOSITORY", required=True)
    base = f"https://raw.githubusercontent.com/{repo}/media"
    urls = [f"{base}/{name}" for name in post["images"]]
    for url in urls:  # 방금 올린 이미지가 공개 주소로 열리는지 확인
        for _ in range(10):
            r = requests.head(url, timeout=30)
            if r.status_code == 200:
                break
            time.sleep(6)
        else:
            raise RuntimeError(f"이미지 주소를 열 수 없습니다: {url} (저장소가 공개(public)인지 확인하세요)")
    return urls


# ---------------- 인스타그램 ----------------

def post_instagram(urls: list[str], caption: str) -> str:
    token = env("IG_ACCESS_TOKEN", required=True)
    user_id = env("IG_USER_ID", required=True)
    # Instagram 로그인 토큰(IG...)은 graph.instagram.com, 비즈니스 로그인 토큰(EAA...)은 graph.facebook.com
    host = "https://graph.instagram.com" if token.startswith("IG") else "https://graph.facebook.com"
    base = f"{host}/{GRAPH_VERSION}"

    def wait_ready(container_id: str) -> None:
        for _ in range(60):
            status = call("GET", f"{base}/{container_id}", fields="status_code", access_token=token).get("status_code")
            if status == "FINISHED":
                return
            if status in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"인스타그램 컨테이너 처리 실패: {status}")
            time.sleep(5)
        raise RuntimeError("인스타그램 컨테이너 처리 시간 초과")

    children = []
    for url in urls:
        r = call("POST", f"{base}/{user_id}/media", image_url=url, is_carousel_item="true", access_token=token)
        children.append(r["id"])
    for c in children:
        wait_ready(c)
    carousel = call("POST", f"{base}/{user_id}/media", media_type="CAROUSEL",
                    children=",".join(children), caption=caption, access_token=token)
    wait_ready(carousel["id"])
    published = call("POST", f"{base}/{user_id}/media_publish", creation_id=carousel["id"], access_token=token)
    return published["id"]


# ---------------- 쓰레드 ----------------

def post_threads(urls: list[str], text: str) -> str:
    token = env("THREADS_ACCESS_TOKEN", required=True)
    base = "https://graph.threads.net/v1.0"

    def wait_ready(container_id: str) -> None:
        for _ in range(60):
            status = call("GET", f"{base}/{container_id}", fields="status", access_token=token).get("status")
            if status == "FINISHED":
                return
            if status in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"쓰레드 컨테이너 처리 실패: {status}")
            time.sleep(5)
        raise RuntimeError("쓰레드 컨테이너 처리 시간 초과")

    children = []
    for url in urls:
        r = call("POST", f"{base}/me/threads", media_type="IMAGE", image_url=url,
                 is_carousel_item="true", access_token=token)
        children.append(r["id"])
    for c in children:
        wait_ready(c)
    carousel = call("POST", f"{base}/me/threads", media_type="CAROUSEL",
                    children=",".join(children), text=text, access_token=token)
    wait_ready(carousel["id"])
    published = call("POST", f"{base}/me/threads_publish", creation_id=carousel["id"], access_token=token)
    return published["id"]


def main() -> None:
    out_dir = post_dir(today_kst())
    post = read_json(out_dir / "post.json", None)
    if not post:
        sys.exit("[중단] 오늘 만들어진 게시물이 없습니다.")
    state_file = out_dir / "published.json"
    state = read_json(state_file, {})

    urls = image_urls(post)
    wait_until_post_time()

    failed = False
    for name, func, text in (
        ("instagram", post_instagram, post["instagram_caption"]),
        ("threads", post_threads, post["threads_text"]),
    ):
        if state.get(name):  # 이미 올린 곳은 다시 올리지 않음
            log(f"{name}: 이미 게시됨, 건너뜀")
            continue
        try:
            log(f"{name}에 게시하는 중...")
            state[name] = {"id": func(urls, text), "at": now_kst().isoformat()}
            log(f"{name}: 게시 완료")
        except Exception as e:  # 한쪽이 실패해도 다른 쪽은 진행
            failed = True
            log(f"{name}: 게시 실패 - {e}")
        write_json(state_file, state)

    if failed:
        sys.exit("[실패] 일부 게시에 실패했습니다. 위 로그를 확인하세요.")


if __name__ == "__main__":
    main()
