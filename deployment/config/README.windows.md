# Windows Gateway 세션 캡처

저장소 루트에서 프로젝트 가상환경을 사용한다. 이 설정은 Windows 호스트의 Wireshark 4.6과 Npcap 루프백 인터페이스를 사용한다.

```powershell
$env:PYTHONPATH = 'apps/gateway/controller;apps;packages/tempera-agent/src'
.\.venv\Scripts\python.exe -m tempera_gateway_controller.main --config deployment/config/controller.windows.yaml
```

Controller는 `127.0.0.1:18080`에서 실행된다. 기본 캡처 범위는 Windows 호스트의 `127.0.0.1:3000` TCP 트래픽이다. 로컬 서비스가 다른 포트를 사용하면 시작 전에 설정의 `dumpcap.bpf`를 해당 포트로 변경한다. 이 필터는 같은 포트의 다른 연결도 포함한다.

기존 세션 API로 세션을 생성하면 Controller가 Observer와 캡처를 시작한다. `finalize`와 `abort`는 모두 캡처를 닫고 `.gateway-local/runs/<run_id>/traffic.pcapng`와 `manifest.json`을 남긴다. 이 설정에서 수집하는 자료는 Gateway 이벤트와 패킷이다.

설치된 Npcap으로 세션 생성, 루프백 HTTP 요청, 종료, 파일 해시 검증을 실행하려면 다음 명령을 사용한다. 테스트 파일은 `tests/artifacts/gateway/` 아래에 남는다.

```powershell
$env:TEMPERA_TEST_NPCAP = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_gateway_windows_capture.py -v
```
