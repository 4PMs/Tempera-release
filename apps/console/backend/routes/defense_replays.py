import os
from uuid import UUID

from fastapi import APIRouter, HTTPException
import httpx

from console.contracts.defense_replay import ReplayInput

router = APIRouter(prefix="/api/product/defense-replays")


def gateway(method, path="", body=None):
    socket = os.getenv("TEMPERA_GATEWAY_SOCKET")
    if not socket:
        raise HTTPException(503, "오프라인 평가용 Gateway가 연결되지 않았습니다.")
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=socket), timeout=40) as client:
            response = client.request(method, "http://gateway/defense-replays" + path, json=body)
    except httpx.HTTPError:
        raise HTTPException(503, "Gateway의 실행 기록을 확인할 수 없습니다.") from None
    if response.is_error:
        detail = response.json().get("detail") if response.status_code < 500 else None
        raise HTTPException(response.status_code, detail if isinstance(detail, str) else "Gateway 요청 실패")
    return response.json()


@router.get("")
def history():
    return gateway("GET")


@router.get("/{run_id}")
def receipt(run_id: UUID):
    return gateway("GET", f"/{run_id}")


@router.put("/{run_id}")
def run(run_id: UUID, body: ReplayInput):
    return gateway("PUT", f"/{run_id}", body.model_dump())
