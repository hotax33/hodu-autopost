"""GPT로 6컷 대본을 쓰고, 피드백을 받으면 고친다."""
import json
import re

from openai import NotFoundError, OpenAI

from .common import PANEL_COUNT, env, log

TEXT_MODEL = env("OPENAI_TEXT_MODEL")  # 비워 두면 쓸 수 있는 최신 GPT 모델을 자동 선택
_PLAIN_GPT = re.compile(r"^gpt-(\d+)(?:\.(\d+))?$")  # gpt-5, gpt-5.2 같은 기본 모델 (mini·nano·날짜 붙은 것 제외)


def latest_text_model(client: OpenAI, exclude: str = "") -> str:
    """이 키로 쓸 수 있는 가장 새 기본 GPT 모델 이름."""
    found = []
    for m in client.models.list():
        hit = _PLAIN_GPT.match(m.id)
        if hit and m.id != exclude:
            found.append(((int(hit.group(1)), int(hit.group(2) or 0)), m.id))
    if not found:
        raise RuntimeError("쓸 수 있는 GPT 글쓰기 모델을 찾지 못했습니다.")
    return max(found)[1]

FORMAT_GUIDE = f"""
반드시 아래 JSON 형식 하나만 출력하세요. 다른 설명은 쓰지 마세요.
{{
  "topic": "오늘의 주제 (짧게)",
  "title": "게시물 제목",
  "panels": [
    {{
      "design": "이 카드의 디자인 구성 (영어). 예: 'headline inside a big cloud-shaped thought bubble', 'two-column table: green label pills on the left, yellow value pills on the right', 'checklist with green check icons', 'red explosion-burst headline with a yellow warning box', 'speech bubble from the accountant'. 6장이 서로 다른 구성이 되게.",
      "scene": "이 카드의 그림 묘사 (영어). 안경 쓴 세무사와 호두 캐릭터의 행동, 표정, 소품(세금 주제와 관련된 물건). 카드마다 다르게.",
      "title": "카드 제목 (한국어, 12자 안팎, 짧고 강하게)",
      "accent": "제목 색: green(기본), blue(질문·계산), red(주의·변경) 중 하나",
      "lines": ["본문 1~4줄 (한 줄 14자 안팎, 표라면 '공제율: 15%'처럼)", "가장 중요한 한 줄은 **양쪽을 별표 두 개로** 감싸면 노란 띠로 강조"]
    }}
  ],
  "post": {{
    "hook": "게시글 첫 줄. 스크롤을 멈추게 하는 질문이나 한마디 (25자 이내, 이모지 1개까지)",
    "summary": "한 문장 요약 (40자 이내)",
    "points": ["핵심 포인트 3개. 각 25자 이내의 짧은 구절, 숫자는 꼭 넣기", "...", "..."],
    "closing": "상담으로 이어지는 마무리 한 문장 (35자 이내). 오늘 주제와 연결해 '우리 사업장·우리 집 상황에 맞는지 헷갈리면 편하게 문의하세요'처럼 부드럽게. 연락처·전화번호는 쓰지 말 것(프로그램이 붙임). '무조건 절세', '100% 환급', '최저 수수료' 같은 과장·보장 표현 금지"
  }},
  "hashtags": ["#세금", "... 6~8개"],
  "sources": [{{"name": "출처 이름 (예: 국세청 연말정산 안내)", "url": "공식 출처 주소"}}],
  "caution": "주의사항 한 문장, 80자 이내 (가장 중요한 예외 하나 + 개인 상황에 따라 다를 수 있음). 검수 의견으로 예외를 더하라고 해도 80자를 넘기지 말고 덜 중요한 것은 빼세요",
  "facts": ["카드에 쓴 숫자·기한·조건 같은 사실 하나하나와 그 근거(법령 조문, 국세청 안내 등)"]
}}
panels는 정확히 {PANEL_COUNT}개여야 합니다. hashtags는 6~8개.
게시글(post)은 프로그램이 줄을 나눠 짧고 깔끔하게 조립합니다. 각 항목은 위 글자 수를 꼭 지키고,
'근거:', 법령 조문, ※, 해시태그, 줄바꿈 기호는 post 안에 넣지 마세요. 카드 내용을 다시 길게 풀어 쓰지 마세요.
카드 글자는 그림 AI가 그대로 그리므로, 카드 한 장의 글자(제목+본문)는 모두 합쳐 50자 안팎으로 짧게 쓰세요.
1번은 주제를 던지는 질문형 표지, 마지막 장은 체크리스트 정리처럼 흐름이 있게 구성하세요.
"""


class Writer:
    def __init__(self, style: str):
        self.client = OpenAI()
        self.model = TEXT_MODEL or latest_text_model(self.client)
        log(f"글쓰기 모델: {self.model}")
        self.messages = [
            {
                "role": "system",
                "content": "당신은 세금 정보 6장 웹툰 카드뉴스 작가입니다. 아래 계정 설정을 따르세요.\n\n"
                + style
                + "\n\n"
                + FORMAT_GUIDE,
            }
        ]

    def _complete(self):
        return self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            response_format={"type": "json_object"},
        )

    def _ask(self, content: str) -> dict:
        self.messages.append({"role": "user", "content": content})
        try:
            resp = self._complete()
        except NotFoundError:  # 모델이 없어졌으면 최신 모델로 바꿔 한 번 더
            old = self.model
            self.model = latest_text_model(self.client, exclude=old)
            log(f"{old} 모델을 쓸 수 없어 {self.model}(으)로 바꿉니다.")
            resp = self._complete()
        text = resp.choices[0].message.content
        self.messages.append({"role": "assistant", "content": text})
        script = json.loads(text)
        if len(script.get("panels", [])) != PANEL_COUNT:
            raise ValueError(f"컷 수가 {PANEL_COUNT}개가 아닙니다: {len(script.get('panels', []))}개")
        return script

    def draft(self, today: str, recent_topics: list[str], category: str = "") -> dict:
        recent = "\n".join(f"- {t}" for t in recent_topics) or "(없음)"
        field = (
            f"오늘의 분야는 '{category}'입니다. 반드시 이 분야 안에서, 지금 시기에 독자에게 쓸모 있는 구체적인 주제 하나를 고르세요.\n"
            if category
            else ""
        )
        return self._ask(
            f"오늘 날짜는 {today}입니다. 오늘 올릴 6장 카드뉴스 대본을 써 주세요.\n" + field +
            f"이미 다룬 아래 주제와 겹치지 않는 새 주제로 해 주세요:\n{recent}\n"
            f"세법 기준은 {today[:4]}년 현재 시행 중인 내용으로 써 주세요."
        )

    def revise(self, feedback: str) -> dict:
        return self._ask(
            "세무 검수자가 아래 문제를 찾았습니다. 지적된 부분을 모두 고친 전체 대본을 같은 JSON 형식으로 다시 써 주세요.\n\n"
            + feedback
        )
