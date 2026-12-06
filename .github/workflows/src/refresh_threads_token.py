"""쓰레드 토큰(60일 만료)을 연장해 파일에 쓴다. 워크플로가 이 값을 GitHub Secret에 다시 저장한다.

실행: python -m src.refresh_threads_token new_token.txt
"""
import sys

import requests

from .common import env, log


def main() -> None:
    out_path = sys.argv[1]
    token = env("THREADS_ACCESS_TOKEN", required=True)
    resp = requests.get(
        "https://graph.threads.net/refresh_access_token",
        params={"grant_type": "th_refresh_token", "access_token": token},
        timeout=60,
    )
    body = resp.json()
    if resp.status_code >= 400 or "access_token" not in body:
        sys.exit(f"[실패] 쓰레드 토큰 연장 실패: {body.get('error', body)}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(body["access_token"])
    days = int(body.get("expires_in", 0)) // 86400
    log(f"쓰레드 토큰 연장 완료 (앞으로 약 {days}일 유효)")


if __name__ == "__main__":
    main()
