"""Claude로 대본의 세법 사실관계와 완성된 그림을 검수한다."""
import base64
import json
import pathlib
import re

import anthropic

from .common import env, log

CLAUDE_MODEL = env("CLAUDE_MODEL", "claude-opus-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SCRIPT_REVIEW_SYSTEM = """당신은 한국 세법에 정통한 세무 검수자입니다.
SNS에 올라갈 세금 정보 웹툰 대본을 게시 전에 검수합니다. 세무 전문가 이름으로 나가는 글이라 틀린 정보는 신뢰에 큰 타격이 됩니다.

검수 기준:
1. 세율, 공제 한도, 금액 기준, 신고·납부 기한, 적용 대상 같은 사실이 오늘 날짜 기준 현행 세법과 맞는지
2. 개정 전 기준이나 이미 끝난 특례를 현재처럼 쓰지 않았는지
3. 예외가 중요한데 빠져서 오해를 부를 표현이 없는지
4. 탈세를 부추기거나 특정 집단을 비하하는 표현이 없는지
5. 사례 계산이 있다면 계산 결과가 맞는지 직접 다시 계산
6. 출처(sources)가 실제 공식 기관 자료인지, 주의사항(caution)에 중요한 예외가 담겼는지
7. 카드 본문(lines)이 한 줄 25자 안팎으로 짧은지

확실하지 않은 숫자나 기한은 웹 검색으로 국세청(nts.go.kr), 국가법령정보센터(law.go.kr), 기획재정부 등 공식 자료를 확인하세요.
사소한 문체 취향은 지적하지 마세요. 사실 오류와 오해 소지만 지적하세요.

검수가 끝나면 마지막에 아래 형식의 JSON을 ```json 코드 블록 하나로 출력하세요.
{"verdict": "pass" 또는 "fail", "issues": [{"where": "카드 번호 또는 instagram/threads/sources/caution","problem": "무엇이 틀렸는지", "correction": "올바른 내용과 근거"}]}
문제가 하나도 없을 때만 pass입니다."""

IMAGE_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "panels": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "panel": {"type": "integer"},
                    "ok": {"type": "boolean"},
                    "problem": {"type": "string"},
                },
                "required": ["panel", "ok", "problem"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["panels"],
    "additionalProperties": False,
}


class Reviewer:
    def __init__(self):
        self.client = anthropic.Anthropic()

    def _text_of(self, response) -> str:
        return "".join(b.text for b in response.content if b.type == "text")

    def review_script(self, script: dict, today: str) -> dict:
        messages = [
            {
                "role": "user",
                "content": f"오늘 날짜: {today}\n\n아래 대본을 검수해 주세요.\n\n"
                + json.dumps(script, ensure_ascii=False, indent=2),
            }
        ]
        response = None
        for _ in range(6):
            with self.client.beta.messages.stream(
                model=CLAUDE_MODEL,
                max_tokens=32000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": "high"},
                system=SCRIPT_REVIEW_SYSTEM,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 10}],
                messages=messages,
            ) as stream:
                response = stream.get_final_message()
            if response.stop_reason == "pause_turn":
                # 서버 쪽 웹 검색이 길어져 잠시 멈춘 경우: 그대로 이어서 진행
                messages.append({"role": "assistant", "content": response.content})
                continue
            break

        if response.stop_reason == "refusal":
            return {"verdict": "fail", "issues": [{"where": "전체", "problem": "검수 모델이 응답을 거부했습니다.", "correction": "주제를 바꿔 다시 작성"}]}

        text = self._text_of(response)
        match = re.search(r"```json\s*(\{.*\})\s*```", text, re.DOTALL)
        if not match:
            raise RuntimeError("검수 결과에서 JSON을 찾지 못했습니다:\n" + text[-2000:])
        return json.loads(match.group(1))

    def review_images(self, script: dict, image_paths: list[pathlib.Path], fallback: list[bool] | None = None) -> list[dict]:
        content = []
        if fallback and any(fallback):
            nums = ", ".join(str(i + 1) for i, f in enumerate(fallback) if f)
            content.append({"type": "text", "text": f"참고: {nums}번 카드는 그림 생성 실패로 고정 템플릿 배경(같은 캐릭터 구도 반복)을 썼습니다. "
                            "이 카드들은 장면 일치·캐릭터 구도 항목은 검사하지 말고 글자와 가림 여부만 확인하세요."})
        for i, path in enumerate(image_paths, start=1):
            content.append({"type": "text", "text": f"{i}컷:"})
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": base64.standard_b64encode(path.read_bytes()).decode("utf-8"),
                    },
                }
            )
        content.append(
            {
                "type": "text",
                "text": "위 6장은 아래 대본으로 만든 세금 웹툰 카드뉴스입니다. 배경 일러스트는 AI가 그렸고, "
                "위쪽 갈색 배지·색 제목 띠·흰 상자의 글자와 맨 아래 남색 로고 띠는 프로그램이 넣었습니다.\n"
                "각 카드에서 다음 문제가 있으면 ok=false로 표시하고 problem에 이유를 쓰세요.\n"
                "- 일러스트 안에 깨진 글자, 의미 없는 글자, 숫자, 가짜 로고가 그려져 있음 (배지·제목 띠·흰 상자·로고 띠 밖에서)\n"
                "- 등장인물(안경 쓴 세무사, 호두 캐릭터)의 얼굴이 흰 상자에 가려 알아볼 수 없음\n"
                "- 손가락·얼굴 등이 심하게 일그러짐\n"
                "- 장면이 대본 묘사와 전혀 다름\n"
                "- 등장인물 모습이 다른 카드와 너무 달라서 같은 캐릭터로 보이지 않음\n"
                "- 제목·본문 글자가 대본과 다르거나 상자 밖으로 잘려 있음\n"
                "- 카드 바깥쪽에 흰 여백 테두리가 있음\n"
                "- SNS에 올리기 부적절한 표현\n"
                "사소한 그림체 차이는 문제 삼지 마세요.\n\n"
                + json.dumps(script["panels"], ensure_ascii=False, indent=2),
            }
        )
        response = self.client.beta.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": IMAGE_REVIEW_SCHEMA},
            },
            messages=[{"role": "user", "content": content}],
        )
        if response.stop_reason == "refusal":
            log("그림 검수가 거부되어 모든 컷을 다시 그리도록 표시합니다.")
            return [{"panel": i, "ok": False, "problem": "검수 거부"} for i in range(1, len(image_paths) + 1)]
        return json.loads(self._text_of(response))["panels"]
