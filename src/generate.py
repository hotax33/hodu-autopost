"""매일 아침 1단계: 대본 작성 → Claude 검수 → (틀리면 GPT 수정) → 카드 6장 → 그림 검수 → 파일 저장.

실행: python -m src.generate
결과:
  out/YYMMDD/  HODU_YYMMDD_01~06.png, _COMBINED.png, _POSTS.md, _ALL.zip, 게시용 JPG 6장
  posts/YYYY-MM-DD/  post.json, HODU_YYMMDD_POSTS.md  (저장소에 기록)
"""
import json
import random
import re
import shutil
import sys
import zipfile

from PIL import Image

from .common import (
    CONFIG_DIR,
    HISTORY_FILE,
    OUT_DIR,
    PANEL_COUNT,
    env,
    log,
    post_dir,
    read_json,
    today_kst,
    write_json,
)
from .images import combine, compose_card, draw_full_card, fallback_art, finish_ai_card, logo_band, verify_all
from .reviewer import Reviewer
from .writer import Writer

MAX_SCRIPT_ROUNDS = 5  # 검수 → 수정을 최대 몇 번 할지
MAX_IMAGE_ROUNDS = 3  # 문제 있는 카드를 최대 몇 번 다시 그릴지
RECENT_CATEGORY_DAYS = 5  # 최근 며칠 동안 다룬 분야는 피함


def visual_style(style_md: str) -> str:
    match = re.search(r"##\s*그림체[^\n]*\n(.*?)(?=\n##\s|\Z)", style_md, re.DOTALL)
    return match.group(1).strip() if match else "Korean webtoon card-news illustration."


def format_feedback(result: dict) -> str:
    if not result.get("issues"):
        return "- [전체] 검수자가 통과시키지 않았습니다. 사실관계를 다시 확인하고 불확실한 숫자는 빼 주세요."
    return "\n".join(
        f"- [{'보완' if i.get('severity') == 'minor' else '오류'} / {i.get('where', '')}] 문제: {i.get('problem', '')}\n  올바른 내용: {i.get('correction', '')}"
        for i in result.get("issues", [])
    )


def pick_category(style_md: str, history: list) -> str:
    """style.md의 '주제 분야' 중 최근 며칠 다루지 않은 분야를 무작위로 고른다."""
    section = re.search(r"##\s*주제 분야[^\n]*\n(.*?)(?=\n##\s|\Z)", style_md, re.DOTALL)
    cats = re.findall(r"^-\s*([^:\n]+):\s*(.*)$", section.group(1), re.MULTILINE) if section else []
    if not cats:
        return ""
    recent = [h.get("category") for h in history[-RECENT_CATEGORY_DAYS:] if isinstance(h, dict)]
    pool = [c for c in cats if c[0].strip() not in recent] or cats
    name, desc = random.choice(pool)
    log(f"오늘의 분야: {name.strip()}")
    return f"{name.strip()} ({desc.strip()})"


def write_and_review(style: str, today: str, done_topics: list[str], category: str = "") -> dict:
    writer = Writer(style)
    reviewer = Reviewer()
    log("GPT가 대본을 쓰는 중...")
    script = writer.draft(today, done_topics, category)
    previous = None
    passed = None  # critical 문제 없이 통과한 가장 최근 대본
    polished = False  # 통과 후 minor 의견을 한 번 반영했는지
    for round_no in range(1, MAX_SCRIPT_ROUNDS + 1):
        log(f"Claude가 대본을 검수하는 중... ({round_no}/{MAX_SCRIPT_ROUNDS}) 주제: {script.get('topic')}")
        result = reviewer.review_script(script, today, previous)
        issues = result.get("issues") or []
        critical = [i for i in issues if i.get("severity") != "minor"]
        if result.get("verdict") == "fail" and not issues:
            critical = [{}]
        feedback = format_feedback(result)
        if not critical:
            script["review_rounds"] = round_no
            passed = script
            if issues and not polished and round_no < MAX_SCRIPT_ROUNDS:
                log("검수 통과(틀린 내용 없음). 보완 의견을 한 번 반영합니다:\n" + feedback)
                polished = True
                previous = feedback
                script = writer.revise(feedback + "\n\n위는 보완 의견입니다. 맞는 내용은 바꾸지 말고 의견만 반영하세요.")
                continue
            if issues:
                log("검수 통과. 남은 보완 의견(게시에는 지장 없음):\n" + feedback)
            else:
                log("대본 검수 통과")
            return script
        log("검수에서 틀린 내용 발견:\n" + feedback)
        if round_no == MAX_SCRIPT_ROUNDS:
            break
        log("GPT에게 수정을 요청하는 중...")
        previous = feedback
        script = writer.revise(feedback)
    if passed is not None:
        log("보완본에서 새 문제가 나와, 앞서 통과한 대본으로 게시합니다.")
        return passed
    sys.exit(f"[중단] {MAX_SCRIPT_ROUNDS}번 수정해도 검수를 통과하지 못해 오늘은 게시하지 않습니다.")


def make_cards(script: dict, style_md: str, out_dir, prefix: str, band) -> tuple[list, list, list]:
    style = visual_style(style_md)
    reviewer = Reviewer()
    panels = script["panels"]
    pngs = [out_dir / f"{prefix}_{i:02d}.png" for i in range(1, PANEL_COUNT + 1)]
    jpgs = [p.with_suffix(".jpg") for p in pngs]
    used_fallback = [False] * PANEL_COUNT
    problems = [""] * PANEL_COUNT
    todo = list(range(PANEL_COUNT))

    def save(idx, card):
        card.save(pngs[idx], "PNG")
        card.save(jpgs[idx], "JPEG", quality=95)

    def use_template(idx):
        # 글자를 프로그램이 넣는 고정 템플릿: 글자는 항상 정확하지만 그림은 반복
        save(idx, compose_card(fallback_art(), panels[idx], idx + 1, band))
        used_fallback[idx] = True

    for round_no in range(1, MAX_IMAGE_ROUNDS + 1):
        for idx in todo:
            log(f"{idx + 1}번 카드 그리는 중... ({round_no}회차)")
            try:
                art = draw_full_card(panels[idx], idx + 1, style, PANEL_COUNT, problems[idx])
                save(idx, finish_ai_card(art, band))
                used_fallback[idx] = False
            except Exception as e:  # 그림 생성이 막혀도 멈추지 않고 고정 템플릿으로 제작
                log(f"  그림 생성 실패, 고정 템플릿 사용: {e}")
                use_template(idx)
        log(f"Claude가 카드를 검수하는 중... ({round_no}/{MAX_IMAGE_ROUNDS})")
        results = reviewer.review_images(script, jpgs, used_fallback)
        failed = {r["panel"] - 1: r["problem"] for r in results if not r["ok"] and 1 <= r["panel"] <= PANEL_COUNT}
        for idx, prob in failed.items():
            log(f"  {idx + 1}번 카드 문제: {prob}")
            problems[idx] = prob
        # 템플릿 카드는 다시 그려도 같으므로, AI 카드만 다시 그린다
        todo = [i for i in failed if not used_fallback[i]]
        if not failed:
            log("카드 검수 통과")
            return pngs, jpgs, used_fallback
        if not todo:
            break
    # 끝까지 글자·그림 문제가 남은 카드는 글자가 정확한 고정 템플릿으로 바꾼다
    for idx in todo:
        log(f"{idx + 1}번 카드는 {MAX_IMAGE_ROUNDS}번 그려도 통과하지 못해 고정 템플릿으로 바꿉니다.")
        use_template(idx)
    log("Claude가 바꾼 카드를 다시 검수하는 중...")
    results = reviewer.review_images(script, jpgs, used_fallback)
    bad = [r for r in results if not r["ok"]]
    if bad:
        for r in bad:
            log(f"  {r['panel']}번 카드 문제: {r['problem']}")
        sys.exit("[중단] 카드 검수를 통과하지 못해 오늘은 게시하지 않습니다.")
    return pngs, jpgs, used_fallback


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("**", "").split())


def contact_block(style_md: str) -> tuple[str, str]:
    """style.md '## 상담 안내' 아래 '- ' 줄들을 (인스타용, 쓰레드용)으로 모은다.
    줄 앞에 [인스타] 또는 [쓰레드]를 붙이면 그 곳에만 들어간다."""
    section = re.search(r"##\s*상담 안내[^\n]*\n(.*?)(?=\n##\s|\Z)", style_md, re.DOTALL)
    if not section:
        return "", ""
    ig, th = [], []
    for line in re.findall(r"^-\s*(.+)$", section.group(1), re.MULTILINE):
        line = line.strip()
        if not line or "(여기에" in line:
            continue
        if line.startswith("[인스타]"):
            ig.append(line[len("[인스타]"):].strip())
        elif line.startswith("[쓰레드]"):
            th.append(line[len("[쓰레드]"):].strip())
        else:
            ig.append(line)
            th.append(line)
    return "\n".join(ig), "\n".join(th)


def captions(script: dict, contact: tuple[str, str] = ("", "")) -> tuple[str, str]:
    """짧은 블록을 빈 줄로 나눠 읽기 쉬운 게시글로 조립한다. contact는 프로그램이 그대로 붙이는 (인스타, 쓰레드) 연락처."""
    contact_ig, contact_th = contact
    post = script.get("post") or {}
    hook = _clean(post.get("hook"))
    summary = _clean(post.get("summary"))
    points = [_clean(p) for p in post.get("points", []) if _clean(p)][:3]
    closing = _clean(post.get("closing"))
    caution = f"※ {_clean(script['caution'])}" if script.get("caution") else ""
    tags = [t if t.startswith("#") else f"#{t}" for t in (_clean(t).replace(" ", "") for t in script.get("hashtags", [])) if t]
    hashtags = " ".join(tags[:8])

    if not (hook or points):  # 예전 형식 대본
        body_ig = [_clean(script.get("instagram"))]
        body_th = [_clean(script.get("threads"))]
    else:
        point_block = "\n".join(f"✔️ {p}" for p in points)
        body_ig = [hook, summary, point_block, closing]
        body_th = [hook, point_block, closing]

    instagram = "\n\n".join(x for x in (*body_ig, caution, contact_ig, hashtags) if x)[:2200]
    threads = "\n\n".join(x for x in (*body_th, caution, contact_th) if x)
    if len(threads) > 500:  # 쓰레드는 500자 제한: 주의 문구부터 빼고, 연락처는 지킨다
        threads = "\n\n".join(x for x in (*body_th, contact_th) if x)
    if len(threads) > 500:
        threads = "\n\n".join(x for x in body_th if x)[:500]
    return instagram, threads


def posts_markdown(script: dict, prefix: str, instagram: str, threads: str, used_fallback: list[bool]) -> str:
    sources = "\n".join(f"- {s.get('name', '')}: {s.get('url', '')}" for s in script.get("sources", []))
    note = ""
    if any(used_fallback):
        nums = ", ".join(str(i + 1) for i, f in enumerate(used_fallback) if f)
        note = f"\n- 고정 템플릿 대체 제작: 그림 생성 실패 또는 글자 오류로 {nums}번 카드는 기존 승인 일러스트와 프로그램 글자로 만들었습니다."
    return (
        f"# {prefix} 게시글\n\n"
        f"**주제:** {script['topic']}\n\n"
        f"## 인스타그램\n\n{instagram}\n\n"
        f"## 스레드\n\n{threads}\n\n"
        f"## 공식 출처\n\n{sources}\n\n"
        f"## 주의사항\n\n{script.get('caution', '')}\n\n"
        f"## 제작 정보\n\n- 대본 검수 {script.get('review_rounds', '?')}회 만에 통과 (Claude, 공식 자료 웹 검색)\n"
        f"- 카드 6장 개별 생성, 로고 띠는 원본 픽셀 그대로 합성 (6장·합본·ZIP 픽셀 일치 검증 통과){note}\n"
    )


def build_zip(zip_path, files) -> None:
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, f.name)
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad or len(zf.namelist()) != len(files):
            raise RuntimeError(f"ZIP 검증 실패: {bad or zf.namelist()}")
        for name in zf.namelist():
            if name.endswith(".png"):
                with zf.open(name) as fp:
                    size = Image.open(fp).size
                expected = (2160, 3240) if "COMBINED" in name else (1080, 1080)
                if size != expected:
                    raise RuntimeError(f"ZIP 안 {name} 크기 {size} (기대값 {expected})")
    log(f"ZIP 검증 통과 ({len(files)}개 파일)")


def main() -> None:
    date = today_kst()
    prefix = f"HODU_{date:%y%m%d}"
    record_dir = post_dir(date)
    if (record_dir / "post.json").exists():
        if env("GITHUB_EVENT_NAME") != "workflow_dispatch":
            log(f"{date} 게시물이 이미 만들어져 있어 건너뜁니다.")
            return
        log(f"{date} 게시물이 이미 있지만 직접 실행이라 새로 만듭니다.")

    band = logo_band()  # 원본 로고가 없으면 여기서 바로 중단
    out_dir = OUT_DIR / f"{date:%y%m%d}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    style_md = (CONFIG_DIR / "style.md").read_text(encoding="utf-8")
    history = read_json(HISTORY_FILE, [])
    category = pick_category(style_md, history)
    script = write_and_review(style_md, date.isoformat(), [h["topic"] for h in history], category)
    pngs, jpgs, used_fallback = make_cards(script, style_md, out_dir, prefix, band)

    combined = out_dir / f"{prefix}_COMBINED.png"
    combine([Image.open(p) for p in pngs]).save(combined, "PNG")
    verify_all(pngs, combined, band)

    instagram, threads = captions(script, contact_block(style_md))
    md_path = out_dir / f"{prefix}_POSTS.md"
    md_path.write_text(posts_markdown(script, prefix, instagram, threads, used_fallback), encoding="utf-8")
    build_zip(out_dir / f"{prefix}_ALL.zip", pngs + [combined, md_path])

    post = {
        "date": date.isoformat(),
        "prefix": prefix,
        "topic": script["topic"],
        "images": [p.name for p in jpgs],
        "instagram_caption": instagram,
        "threads_text": threads,
        "fallback_cards": [i + 1 for i, f in enumerate(used_fallback) if f],
        "script": script,
    }
    write_json(record_dir / "post.json", post)
    shutil.copy(md_path, record_dir / md_path.name)
    history = [h for h in history if not (isinstance(h, dict) and h.get("date") == date.isoformat())]
    history.append({"date": date.isoformat(), "category": category.split(" (")[0], "topic": script["topic"]})
    write_json(HISTORY_FILE, history)
    log(f"완료: {out_dir}")
    print(json.dumps({"topic": post["topic"], "prefix": prefix}, ensure_ascii=False))


if __name__ == "__main__":
    main()
