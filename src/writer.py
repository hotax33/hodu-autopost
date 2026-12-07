"""GPT로 6컷 대본을 쓰고, 피드백을 받으면 고친다."""
import json

from openai import OpenAI

from .common import PANEL_COUNT, env

TEXT_MODEL = env("OPENAI_TEXT_MODEL", "gpt-5")

FORMAT_GUIDE = f"""
반드시 아래 JSON 형식 하나만 출력하세요. 다른 설명은 쓰지 마세요.
{{
  "topic": "오늘의 주제 (짧게)",
  "title": "게시물 제목",
  "panels": [
    {{
      "scene": "이 카드의 그림 묘사 (영어). 안경 쓴 세무사와 호두 캐릭터의 행동, 표정, 배경, 구도. 카드마다 구도를 다르게. 글자는 묘사하지 말 것.",
      "title": "카드 제목 (한국어, 12자 안팎, 짧고 강하게)",
      "accent": "제목 띠 색: green(기본), blue(질문·계산), red(주의·변경) 중 하나",
      "lines": ["본문 1~3줄 (한 줄 15자 안팎)", "가장 중요한 한 줄은 **양쪽을 별표 두 개로** 감싸면 노란 띠로 강조"]
    }}
  ],
  "instagram": "인스타그램 본문 (한국어 3~5문장)",
  "hashtags": ["#세금", "..."],
  "threads": "스레드 본문 (한국어 2~4문장, 해시태그 없이)",
  "sources": [{{"name": "출처 이름 (예: 국세청 연말정산 안내)", "url": "공식 출처 주소"}}],
  "caution": "주의사항 1~2문장, 150자 이내 (가장 중요한 예외 1~2개 + 개인 상황에 따라 다를 수 있음). 검수 의견으로 예외를 더하라고 해도 150자를 넘기지 말고 덜 중요한 것은 빼세요",
  "facts": ["카드에 쓴 숫자·기한·조건 같은 사실 하나하나와 그 근거(법령 조문, 국세청 안내 등)"]
}}
panels는 정확히 {PANEL_COUNT}개여야 합니다. hashtags는 10~20개.
"""


class Writer:
    def __init__(self, style: str):
        self.client = OpenAI()
        self.messages = [
            {
                "role": "system",
                "content": "당신은 세금 정보 6장 웹툰 카드뉴스 작가입니다. 아래 계정 설정을 따르세요.\n\n"
                + style
                + "\n\n"
                + FORMAT_GUIDE,
            }
        ]

    def _ask(self, content: str) -> dict:
        self.messages.append({"role": "user", "content": content})
        resp = self.client.chat.completions.create(
            model=TEXT_MODEL,
            messages=self.messages,
            response_format={"type": "json_object"},
        )
        text = resp.choices[0].message.content
        self.messages.append({"role": "assistant", "content": text})
        script = json.loads(text)
        if len(script.get("panels", [])) != PANEL_COUNT:
            raise ValueError(f"컷 수가 {PANEL_COUNT}개가 아닙니다: {len(script.get('panels', []))}개")
        return script

    def draft(self, today: str, recent_topics: list[str]) -> dict:
        recent = "\n".join(f"- {t}" for t in recent_topics) or "(없음)"
        return self._ask(
            f"오늘 날짜는 {today}입니다. 오늘 올릴 6장 카드뉴스 대본을 써 주세요.\n"
            f"이미 다룬 아래 주제와 겹치지 않는 새 주제로 해 주세요:\n{recent}\n"
            f"세법 기준은 {today[:4]}년 현재 시행 중인 내용으로 써 주세요."
        )

    def revise(self, feedback: str) -> dict:
        return self._ask(
            "세무 검수자가 아래 문제를 찾았습니다. 지적된 부분을 모두 고친 전체 대본을 같은 JSON 형식으로 다시 써 주세요.\n\n"
            + feedback
        )
