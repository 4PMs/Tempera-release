"""Model Relay Client(프로젝트 지정 용어).

향후 LLM Planner가 DeepSeek API key를 직접 보유하지 않고, 조직이
운영하는 Model Relay endpoint에 system_prompt/user_prompt를 보내고
LLM response text를 받아올 수 있게 하는 독립 클라이언트다.

이 모듈은:
- 실제 DeepSeek API를 호출하지 않는다 — 오직 사용자가 지정한
  `relay_url`(이미 완성된 endpoint로 가정)에만 요청한다.
- Model Relay server 자체를 구현하지 않는다.
- PolicyGate이나 LLM Planner 실행 로직에 연결되지 않는다 —
  독립적으로 호출 가능한 클라이언트 모듈일 뿐이다.
- API key를 받지도, 저장하지도, `Authorization` header를 만들지도
  않는다. API key 관리는 Model Relay 서버 쪽의 책임이며, Agent는
  그 존재조차 알 필요가 없다는 것이 이 클라이언트의 핵심 경계다.
- LLM 응답(response text)을 신뢰하지 않는다 — 이 클라이언트는
  "text를 꺼내오는 것"까지만 하고, 그 text가 안전한 ActionProposal
  후보인지 검증하는 것은 `tempera.planner.llm_action_parser.
  parse_llm_action_proposals()`의 몫이다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import requests

DEFAULT_TIMEOUT_SECONDS = 30
MAX_ERROR_SNIPPET_LENGTH = 200


class ModelRelayError(Exception):
    """Model Relay 호출 중 발생한 모든 오류를 감싸는 예외.

    네트워크 예외, non-2xx status, JSON 파싱 실패, 응답 구조에서
    text를 찾지 못한 경우를 전부 이 예외 하나로 감싼다. 메시지에는
    system_prompt/user_prompt 전문이나 그 안에 있을 수 있는
    secret-like 문자열을 절대 포함하지 않는다 — 오직 상태
    코드/타입/짧은 응답 스니펫 정도만 담는다.
    """


@dataclass
class ModelRelayRequest:
    """Model Relay endpoint에 보낼 요청.

    이 dataclass 자체는 아무 것도 검증하지 않는다.
    system_prompt/user_prompt가 안전한지(oracle/secret 미포함 등)는
    이미 `tempera.planner.llm_prompt_builder.build_llm_planner_prompt()`
    가 보장한다고 가정한다 — 이 클래스는 그 문자열을 Relay가 기대하는
    payload 모양으로 옮겨 담을 뿐이다.
    """

    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        """Model Relay endpoint로 보낼 JSON payload를 만든다.

        API key나 Authorization 관련 필드는 이 payload에 절대
        포함되지 않는다 — Relay 서버가 자체적으로 그 부분을 처리한다고
        가정한다.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": self.user_prompt},
            ],
            "temperature": self.temperature,
            "metadata": dict(self.metadata),
        }
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        return payload


@dataclass
class ModelRelayResponse:
    """Model Relay endpoint로부터 받은 응답을 정리한 결과.

    `text`만이 이후 파이프라인(LLM ActionProposal Parser)이 실제로
    사용하는 값이다. 이 클래스는 그 `text`가 안전한지 검증하지
    않는다 — LLM 응답은 신뢰할 수 없는 외부 입력으로 취급되어야
    하며, `parse_llm_action_proposals()`가 그 검증을 담당한다.
    """

    text: str
    raw: dict[str, Any] | None = None
    model: str | None = None
    request_id: str | None = None
    usage: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Report/디버그 출력을 위한 dict 변환."""
        return {
            "text": self.text,
            "model": self.model,
            "request_id": self.request_id,
            "usage": self.usage,
        }


def _short_snippet(text: str, max_length: int = MAX_ERROR_SNIPPET_LENGTH) -> str:
    """에러 메시지에 넣을 짧은 응답 스니펫을 만든다. 전문을 복사하지 않는다."""
    if text is None:
        return ""
    text = str(text)
    if len(text) <= max_length:
        return text
    return text[:max_length].rstrip() + "..."


def _extract_text(data: dict[str, Any]) -> str | None:
    """응답 body(dict)에서 LLM response text를 유연하게 찾아낸다.

    Relay 서버 구현이 아직 확정되지 않았으므로 다음 형식을 순서대로
    시도한다.

    1. {"text": "..."}
    2. {"content": "..."}
    3. {"message": {"content": "..."}}
    4. OpenAI/DeepSeek-style: {"choices": [{"message": {"content": "..."}}]}

    어느 형식에도 맞지 않으면 None을 반환한다(호출자가 ModelRelayError
    를 낸다).
    """
    if not isinstance(data, dict):
        return None

    if isinstance(data.get("text"), str):
        return data["text"]

    if isinstance(data.get("content"), str):
        return data["content"]

    message = data.get("message")
    if isinstance(message, dict) and isinstance(message.get("content"), str):
        return message["content"]

    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first_choice = choices[0]
        if isinstance(first_choice, dict):
            choice_message = first_choice.get("message")
            if isinstance(choice_message, dict) and isinstance(
                choice_message.get("content"), str
            ):
                return choice_message["content"]
            if isinstance(first_choice.get("text"), str):
                return first_choice["text"]

    return None


class ModelRelayClient:
    """Model Relay endpoint에 요청을 보내고 응답 text를 받아오는 클라이언트.

    이 클래스는 API key를 받지 않는다(`__init__` 시그니처에 그런
    파라미터 자체가 없다). `relay_url`만으로 요청을 보내며,
    `Authorization` header를 직접 만들지 않는다 — 인증이 필요하다면
    그것은 Relay 서버와 network 레벨(예: 사설망, mTLS)에서 해결되어야
    할 문제이지 이 클라이언트의 책임이 아니다.
    """

    def __init__(self, relay_url: str, *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS):
        if not relay_url:
            raise ValueError("relay_url은 비어 있으면 안 됩니다.")
        # trailing slash가 있어도 그대로 사용한다 — endpoint를 자동으로
        # 조립하거나 /complete 같은 경로를 덧붙이지 않는다. relay_url이
        # 이미 완성된 endpoint라고 가정한다.
        self.relay_url = relay_url
        self.timeout_seconds = timeout_seconds

    def complete(self, request: ModelRelayRequest) -> ModelRelayResponse:
        """system_prompt/user_prompt를 Relay endpoint로 보내고 응답을 받는다.

        이 메서드는 `request.system_prompt`/`request.user_prompt`가
        안전한지 검증하지 않는다(Prompt Builder가 이미 그렇게
        만들었다고 가정한다). 반환된 `ModelRelayResponse.text`도
        신뢰하지 않는다 — 호출자는 반드시 이후
        `parse_llm_action_proposals()`로 그 text를 검증해야 한다.
        """
        payload = request.to_payload()

        try:
            http_response = requests.post(
                self.relay_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise ModelRelayError(
                f"Model Relay 호출 중 네트워크 오류가 발생했습니다: {type(exc).__name__}"
            ) from exc

        if not (200 <= http_response.status_code < 300):
            raise ModelRelayError(
                "Model Relay가 실패 status를 반환했습니다: "
                f"status_code={http_response.status_code}, "
                f"body_snippet={_short_snippet(http_response.text)!r}"
            )

        try:
            data = http_response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ModelRelayError(
                f"Model Relay 응답 JSON 파싱에 실패했습니다: {type(exc).__name__}"
            ) from exc

        text = _extract_text(data if isinstance(data, dict) else {})
        if text is None:
            raise ModelRelayError(
                "Model Relay 응답에서 text를 찾을 수 없습니다. "
                f"body_snippet={_short_snippet(json.dumps(data) if isinstance(data, (dict, list)) else data)!r}"
            )

        model = data.get("model") if isinstance(data, dict) else None
        request_id = data.get("request_id") if isinstance(data, dict) else None
        if request_id is None and isinstance(data, dict):
            request_id = data.get("id")
        usage = data.get("usage") if isinstance(data, dict) else None

        return ModelRelayResponse(
            text=text,
            raw=data if isinstance(data, dict) else None,
            model=model,
            request_id=request_id,
            usage=usage,
        )
