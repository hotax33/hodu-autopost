"""공통 설정과 도우미 함수."""
import datetime
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
POSTS_DIR = ROOT / "posts"
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "out"  # 그날 만든 PNG·합본·ZIP (저장소에는 올리지 않고 Actions 결과물로 보관)
HISTORY_FILE = DATA_DIR / "history.json"

KST = datetime.timezone(datetime.timedelta(hours=9))

PANEL_COUNT = 6


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.environ.get(name, "").strip() or default
    if required and not value:
        sys.exit(f"[오류] 환경 변수 {name} 가 설정되지 않았습니다. GitHub Secrets를 확인하세요.")
    return value


def now_kst() -> datetime.datetime:
    return datetime.datetime.now(KST)


def today_kst() -> datetime.date:
    return now_kst().date()


def post_dir(date: datetime.date) -> pathlib.Path:
    return POSTS_DIR / date.isoformat()


def read_json(path: pathlib.Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: pathlib.Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def log(msg: str) -> None:
    print(f"[{now_kst():%H:%M:%S}] {msg}", flush=True)
