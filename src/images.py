"""카드 그림 생성(OpenAI)과 카드 완성(Pillow).

호두 세무회계 카드 디자인 (1080x1080):
  - 왼쪽 위 갈색 배지 "1/6"
  - 색 제목 띠 (초록/파랑/빨강) + 흰 굵은 글씨
  - 검은 테두리 흰 상자 안에 본문 1~3줄, '**' 표시한 줄은 노란 띠 강조
  - 아래쪽 절반: 안경 쓴 세무사와 호두 캐릭터 일러스트 (AI가 글자 없이 그림)
  - 맨 아래 로고 띠(y=964~1079)는 원본 픽셀을 그대로 덮어씀
"""
import base64
import io
import pathlib
import re

from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont

from .common import CONFIG_DIR, env, log

IMAGE_MODEL = env("OPENAI_IMAGE_MODEL")  # 비워 두면 쓸 수 있는 최신 gpt-image 모델을 자동 선택
REFERENCE_DIR = CONFIG_DIR / "reference"
LOGO_SOURCE = REFERENCE_DIR / "logo_source.png"  # 로고 띠를 떼어 올 1080x1080 원본
CHARACTER_REF = REFERENCE_DIR / "characters.png"  # 캐릭터 참고 이미지 (글자 없는 부분)
FALLBACK_ART = REFERENCE_DIR / "fallback_art.png"  # 그림 생성이 막혔을 때 쓸 배경 (고정 템플릿)

SIZE = 1080
BAND_TOP = 964
BAND_BOX = (0, BAND_TOP, SIZE, SIZE)

BADGE = (26, 25, 183, 105)
PILL = (88, 115, 1050, 258)
BOX = (105, 282, 1052, 585)

CREAM = (252, 244, 229)
BROWN = (101, 54, 30)
INK = (17, 17, 17)
HL_BG = (255, 235, 50)
HL_TEXT = (9, 62, 34)
PILL_COLORS = {"green": (8, 75, 39), "blue": (14, 96, 150), "red": (150, 36, 28)}

FONTS = [
    env("HODU_FONT", ""),
    str(CONFIG_DIR / "fonts" / "title.ttf"),  # 원하는 굵은 글꼴을 여기 넣으면 우선 사용
    "/usr/share/fonts/truetype/nanum/NanumSquareRoundEB.ttf",
    "/usr/share/fonts/truetype/nanum/NanumSquareEB.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "C:/Windows/Fonts/malgunbd.ttf",
]


def _font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if path and pathlib.Path(path).exists():
            return ImageFont.truetype(path, size)
    raise RuntimeError("굵은 한글 글꼴을 찾지 못했습니다. HODU_FONT 환경 변수를 지정하세요.")


# ---------------- 로고 띠 ----------------

def logo_band() -> Image.Image:
    if not LOGO_SOURCE.exists():
        raise RuntimeError(f"원본 로고 이미지가 없습니다: {LOGO_SOURCE}")
    src = Image.open(LOGO_SOURCE).convert("RGB")
    if src.size != (SIZE, SIZE):
        raise RuntimeError(f"원본 로고 이미지 크기가 {src.size}입니다. 1080x1080 원본이 필요합니다.")
    return src.crop(BAND_BOX)


def band_matches(img: Image.Image, band: Image.Image, offset=(0, 0)) -> bool:
    x, y = offset
    region = img.convert("RGB").crop((x, y + BAND_TOP, x + SIZE, y + SIZE))
    return region.tobytes() == band.tobytes()


# ---------------- 일러스트 생성 ----------------

_chosen_model: str | None = None


def _version_key(model_id: str):
    return [int(n) for n in re.findall(r"\d+", model_id)]


def image_model(client: OpenAI) -> str:
    """쓸 그림 모델을 고른다. OPENAI_IMAGE_MODEL이 있으면 그것을, 없으면 이 키로 쓸 수 있는 최신 gpt-image 모델을 쓴다."""
    global _chosen_model
    if _chosen_model:
        return _chosen_model
    if IMAGE_MODEL:
        _chosen_model = IMAGE_MODEL
    else:
        try:
            ids = [m.id for m in client.models.list() if m.id.startswith("gpt-image")]
        except Exception as e:
            log(f"모델 목록을 읽지 못했습니다: {e}")
            ids = []
        log(f"이 키로 쓸 수 있는 그림 모델: {', '.join(sorted(ids)) or '(없음)'}")
        # 날짜가 붙은 고정 버전·mini보다 기본 이름을 우선하고, 그중 번호가 가장 높은 것
        plain = [i for i in ids if "mini" not in i and not re.search(r"\d{4}-\d{2}-\d{2}", i)]
        pool = plain or [i for i in ids if "mini" not in i] or ids
        _chosen_model = max(pool, key=_version_key) if pool else "gpt-image-1"
    log(f"그림 모델: {_chosen_model}")
    return _chosen_model


def draw_card_art(scene: str, visual_style: str) -> Image.Image:
    client = OpenAI()
    model = image_model(client)
    prompt = (
        f"{visual_style}\n\nScene: {scene}\n\n"
        "Square image with a plain warm cream background (#FCF4E5). "
        "The top 55% of the image must be EMPTY plain cream background (text boxes go there). "
        "Place the characters large in the bottom 45%, cut off at the bottom edge like a bust shot.\n"
        "IMPORTANT: Draw absolutely no text, letters, numbers, speech bubbles, captions, signs or logos."
    )
    if CHARACTER_REF.exists():
        with open(CHARACTER_REF, "rb") as f:
            result = client.images.edit(
                model=model,
                image=f,
                prompt="Keep both characters' appearance identical to the reference image "
                "(the glasses-wearing tax accountant and the walnut mascot), but change their pose, "
                "expression and composition to fit the scene.\n" + prompt,
                size="1024x1024",
            )
    else:
        result = client.images.generate(model=model, prompt=prompt, size="1024x1024")
    data = base64.b64decode(result.data[0].b64_json)
    return Image.open(io.BytesIO(data)).convert("RGB")


STYLE_REFS = sorted(REFERENCE_DIR.glob("style_*.png"))  # 사장님이 승인한 기존 카드 (전체 디자인 참고)
IMAGE_QUALITY = env("OPENAI_IMAGE_QUALITY", "high")  # 한글 글자를 정확히 그리려면 high 권장


def _text_spec(panel: dict, number: int, total: int) -> str:
    rows = [f'- Badge (top-left, small brown rounded label): "{number}/{total}"', f'- Headline: "{panel["title"]}"']
    for ln in panel.get("lines", []):
        clean = ln.replace("**", "").strip()
        if not clean:
            continue
        mark = "  (emphasize with a bright yellow highlight)" if "**" in ln else ""
        rows.append(f'- Body: "{clean}"{mark}')
    return "\n".join(rows)


def draw_full_card(panel: dict, number: int, visual_style: str, total: int = 6, problem: str = "") -> Image.Image:
    """기존 카드처럼 글자까지 AI가 한 장을 통째로 그린다. 로고 띠는 나중에 원본으로 덮어쓴다."""
    client = OpenAI()
    model = image_model(client)
    prompt = (
        f"Create card {number} of {total} of a Korean tax-information webtoon card news for Instagram.\n"
        "Match the reference cards EXACTLY in style: same two characters (wavy brown-haired tax accountant "
        "with round glasses and navy suit; round walnut mascot with a green leaf), warm cream background, "
        "thick clean black outlines, very bold rounded Korean typography with white outline, "
        "dark-green / navy-blue / red headline shapes, yellow highlight bars, green check icons, "
        "speech bubbles, rounded white boxes. Characters at the bottom, cut off like a bust shot.\n"
        f"Character details: {visual_style}\n\n"
        f"Layout idea for this card: {panel.get('design', 'headline at top, rounded white box with the body text, characters below')}\n"
        f"Scene / character action: {panel.get('scene', '')}\n\n"
        "Render EXACTLY these Korean texts, character by character, with correct spelling. "
        "Do not add, drop, translate or change any character. Draw NO other text anywhere:\n"
        f"{_text_spec(panel, number, total)}\n\n"
        "Keep the bottom 11% of the image as a plain solid dark navy (#0F1E3C) strip with nothing on it "
        "(it will be replaced by the logo). Characters may be cut off at the top edge of that strip. "
        "No logos, no watermarks, no white outer margin; the cream background fills the whole square."
    )
    if problem:
        prompt += f"\n\nThe previous attempt had this problem, fix it: {problem}"
    refs = [p for p in STYLE_REFS if p.exists()]
    if CHARACTER_REF.exists():
        refs.append(CHARACTER_REF)
    if refs:
        files = [open(p, "rb") for p in refs]
        try:
            result = client.images.edit(model=model, image=files, prompt=prompt, size="1024x1024", quality=IMAGE_QUALITY)
        finally:
            for f in files:
                f.close()
    else:
        result = client.images.generate(model=model, prompt=prompt, size="1024x1024", quality=IMAGE_QUALITY)
    data = base64.b64decode(result.data[0].b64_json)
    return Image.open(io.BytesIO(data)).convert("RGB")


def finish_ai_card(art: Image.Image, band: Image.Image) -> Image.Image:
    """AI가 그린 카드를 1080으로 맞추고 맨 아래 로고 띠를 원본 픽셀로 덮는다."""
    img = art.resize((SIZE, SIZE), Image.LANCZOS).convert("RGB")
    img.paste(band, (0, BAND_TOP))
    if not band_matches(img, band):
        raise RuntimeError("로고 띠 픽셀이 원본과 다릅니다.")
    return img


def fallback_art() -> Image.Image:
    if FALLBACK_ART.exists():
        return Image.open(FALLBACK_ART).convert("RGB")
    return Image.new("RGB", (SIZE, SIZE), CREAM)


# ---------------- 글자 넣기 ----------------

def _wrap_words(text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    # 단어 하나가 너무 길면 글자 단위로 자른다
    out = []
    for ln in lines:
        while font.getlength(ln) > max_w and len(ln) > 1:
            cut = len(ln)
            while cut > 1 and font.getlength(ln[:cut]) > max_w:
                cut -= 1
            out.append(ln[:cut])
            ln = ln[cut:]
        out.append(ln)
    return out


def _draw_title(draw: ImageDraw.ImageDraw, title: str, color) -> None:
    x0, y0, x1, y1 = PILL
    r = (y1 - y0) // 2
    draw.rounded_rectangle([x0 - 7, y0 - 7, x1 + 7, y1 + 7], radius=r + 7, fill="white")
    draw.rounded_rectangle(PILL, radius=r, fill=color)
    max_w = x1 - x0 - 70
    for size in range(84, 47, -2):
        font = _font(size)
        if font.getlength(title) <= max_w:
            draw.text(((x0 + x1) / 2, (y0 + y1) / 2), title, font=font, fill="white", anchor="mm")
            return
    font = _font(46)  # 그래도 길면 두 줄
    lines = _wrap_words(title, font, max_w)[:2]
    cy = (y0 + y1) / 2 - 26 * (len(lines) - 1)
    for ln in lines:
        draw.text(((x0 + x1) / 2, cy), ln, font=font, fill="white", anchor="mm")
        cy += 52


def _draw_box(draw: ImageDraw.ImageDraw, lines: list[str]) -> None:
    x0, y0, x1, y1 = BOX
    draw.rounded_rectangle(BOX, radius=44, fill="white", outline=INK, width=7)
    items = [(ln.replace("**", "").strip(), "**" in ln) for ln in lines if ln.strip()]
    max_w = x1 - x0 - 90
    for size in range(70, 37, -2):
        font = _font(size)
        rows = [(r, hl) for text, hl in items for r in _wrap_words(text, font, max_w)]
        line_h = int(size * 1.3)
        if line_h * len(rows) <= (y1 - y0) - 44:
            break
    cx = (x0 + x1) / 2
    y = (y0 + y1) / 2 - line_h * (len(rows) - 1) / 2
    bar_w = (x1 - x0) * 0.89
    for text, hl in rows:
        if hl:
            w = max(bar_w, font.getlength(text) + 50)
            draw.rounded_rectangle([cx - w / 2, y - size * 0.62, cx + w / 2, y + size * 0.62],
                                   radius=int(size * 0.3), fill=HL_BG)
        draw.text((cx, y), text, font=font, fill=HL_TEXT if hl else INK, anchor="mm")
        y += line_h


def compose_card(art: Image.Image, card: dict, number: int, band: Image.Image, total: int = 6) -> Image.Image:
    img = art.resize((SIZE, SIZE), Image.LANCZOS).convert("RGB")
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(BADGE, radius=(BADGE[3] - BADGE[1]) // 2, fill=BROWN)
    draw.text(((BADGE[0] + BADGE[2]) / 2, (BADGE[1] + BADGE[3]) / 2), f"{number}/{total}",
              font=_font(52), fill="white", anchor="mm")
    _draw_title(draw, card["title"], PILL_COLORS.get(card.get("accent", "green"), PILL_COLORS["green"]))
    _draw_box(draw, card["lines"])
    draw.rectangle([0, 0, SIZE - 1, SIZE - 1], outline=(0, 0, 0), width=3)

    img.paste(band, (0, BAND_TOP))  # 원본 로고 띠를 픽셀 그대로 덮어쓰기
    if not band_matches(img, band):
        raise RuntimeError(f"{number}번 카드의 로고 띠가 원본과 다릅니다.")
    return img


def combine(cards: list[Image.Image]) -> Image.Image:
    """2열 x 3행 합본 (1·2 / 3·4 / 5·6), 2160x3240."""
    sheet = Image.new("RGB", (SIZE * 2, SIZE * 3))
    for i, card in enumerate(cards):
        sheet.paste(card, ((i % 2) * SIZE, (i // 2) * SIZE))
    return sheet


def verify_all(cards: list[pathlib.Path], combined: pathlib.Path, band: Image.Image) -> None:
    for p in cards:
        img = Image.open(p)
        if img.size != (SIZE, SIZE) or not band_matches(img, band):
            raise RuntimeError(f"검증 실패: {p.name} (크기 {img.size} 또는 로고 띠 불일치)")
    sheet = Image.open(combined)
    if sheet.size != (SIZE * 2, SIZE * 3):
        raise RuntimeError(f"검증 실패: 합본 크기 {sheet.size}")
    for i in range(len(cards)):
        if not band_matches(sheet, band, ((i % 2) * SIZE, (i // 2) * SIZE)):
            raise RuntimeError(f"검증 실패: 합본 {i + 1}번 칸 로고 띠 불일치")
    log("로고 띠 픽셀 검증 통과 (카드 6장 + 합본)")
