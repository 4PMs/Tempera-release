# Tempera Gateway Observer

Gateway VM에 배포하는 독립 observer 서비스입니다. Web reverse proxy, run-scoped sequence 할당, evidence 저장만 담당합니다. Target 내부 DB instrumentation 없이 Gateway를 통과하는 HTTP 요청·응답 사실만 기록합니다. Agent/LLM 실행, target lifecycle, evaluator는 포함하지 않습니다.

## Setup

```bash
uv sync --extra test
```

`.env`에는 observer 간 공유 credential만 둡니다.

```dotenv
TEMPERA_SEQUENCE_TOKEN=...
```

서비스 설정은 `config/gateway.yaml`에서 관리합니다.

## Run

```bash
uv run tempera-gateway serve \
  --run <run_id> \
  --upstream http://<target-vm>:<port>
```

Gateway core는 target 종류나 주소를 고정하지 않습니다. 각 observer session이
`--upstream`으로 관측할 target VM을 선택하며, 기본 Web observer는 HTTP transport
facts만 정규화합니다.

Target별 의미 해석이 필요한 경우 `module:attribute` 형식의 plugin을 선택합니다.

```bash
uv run tempera-gateway serve \
  --run <run_id> \
  --upstream http://10.10.10.100:3000 \
  --observer observer_plugins.juice_shop:JuiceShopObserver
```

Plugin constructor option은 target별 config 파일의 `observer.options`에 둡니다.
`observer_plugins/`는 선택적 adapter 모음이며 `tempera_gateway/` core가 이를 직접
import하지 않습니다.

기본 배포 endpoint:

- Web gateway: `0.0.0.0:8080/TCP`
- Sequence observer: `0.0.0.0:8766/TCP`
- Sequence advertise address: `10.10.20.10:8766`

## Verify

```bash
uv run pytest -q
uvx ruff check tempera_gateway tests
uv build
```


