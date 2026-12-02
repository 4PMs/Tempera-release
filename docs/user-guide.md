# Tempera Console Windows 배포판

Windows x64에서 배포 EXE를 실행한 뒤 환경에 웹 앱 IP 또는 URL을 등록하세요. **자산 식별 → 웹 앱(HTTP) → 주소 확인**을 누르면 고객 PC의 Docker 엔진이 해당 주소에 요청을 보냅니다. **Run 분석**에서 같은 환경의 웹 응답 확인 기록과 Word 보고서를 조회할 수 있습니다. 사내 서버와 Proxmox VM, AI 키는 필요하지 않습니다. 설치본은 에이전트를 로컬에서 실행하는 `local` 모드로 시작하고, Console은 운영자 비밀번호(사용자 `operator`, 설치할 때 만들어 `.env`에 저장)로 보호됩니다. 사용법은 [빠른 시작](quick-start.md)과 [사용자 설명서](user-manual.md)를 보세요.

## 설치와 데이터

개발 도구와 Python 설치는 필요하지 않습니다. Docker Desktop이 없는 PC에서는 사용자 확인 후 WSL 설치·업데이트를 진행하고 Docker 공식 설치 프로그램을 내려받아 Authenticode 서명과 발행자를 검증합니다. Docker 설치에는 인터넷 연결, 지원되는 Windows와 하드웨어 가상화가 필요합니다. 권한 상승, 라이선스 동의, 필요한 재부팅은 설치 화면에서 처리합니다. 재부팅이 필요한 경로에서는 동일 계정의 다음 로그인에 설치 프로그램을 다시 실행합니다. 배포 EXE 자체는 코드 서명되지 않았습니다. [Docker Desktop Windows 설치 요구사항](https://docs.docker.com/desktop/setup/install/windows-install/)

설치 작업 폴더는 `%LOCALAPPDATA%\Tempera\Console`입니다. Docker 명명 볼륨에 환경 DB와 보관본을 저장합니다. API Key는 별도 볼륨의 키로 암호화한 후 DB에 저장합니다. 두 볼륨 모두에 접근하는 호스트 관리자는 키를 복구할 수 있습니다. 백업에는 두 볼륨이 함께 필요합니다. 서비스는 루프백에만 공개되며 로컬 단일 사용자용입니다. 설치 프로그램을 다시 실행해도 볼륨은 유지됩니다.

## 콘솔과 원본

- React 원본은 인접한 `Tempera_proxmox_server/console/frontend`에 있습니다. 이 제품은 `apps/console/frontend/`에 담긴 HTML, 번들, 스타일, 이미지와 폰트를 그대로 제공하며, 파일별 SHA-256은 `apps/console/frontend.sha256`에서 확인할 수 있습니다.
- 같은 VM의 Python 패키지에서 환경 저장소와 스키마, RunLoader, Findings·대시보드 계산, RoE contract/compliance, 보고서 모델과 초안 프롬프트를 가져왔습니다. Word 출력 코드와 양식은 작업 저장소의 apps/console/backend/reporting 버전을 사용합니다. 증적 조립에는 저장소 Coordinator의 evidence_assembly.py를 사용합니다.
- 설치본의 웹 주소 확인과 보고서는 고객 PC에서 처리합니다. AI 요약 초안과 공개 위협 정보 갱신은 선택한 기능에서만 외부 연결을 사용합니다.

## 환경·AI 설정

1. 원본 콘솔의 환경 등록 화면에서 점검 권한이 있는 IP 또는 HTTP(S) 주소를 등록합니다. 주소를 저장한 뒤 환경 목록에서 확인할 수 있습니다.
2. 화면의 **배포 설정**에서 Provider, Model, Endpoint를 입력합니다. Endpoint는 OpenAI 호환 Chat Completions의 기본 주소입니다. 실행 시 그 주소에 `/chat/completions`를 붙입니다. API Key는 선택 사항이며 조회 응답에 원문을 반환하지 않습니다. Provider 또는 Endpoint를 변경하면 이전 키를 새 목적지에 재사용하지 않습니다.
3. **AI 요약 초안**을 누를 때만 해당 Endpoint에 무결성·RoE 집계값을 보냅니다. 응답은 작성자가 검토할 초안입니다. 내려받는 Word 보고서의 판정은 원본 증적과 결정적 RoE 평가 결과에서 생성합니다. 로컬 모델의 Endpoint는 Docker 컨테이너에서 도달할 수 있어야 합니다. Windows 호스트 서비스는 Docker Desktop의 host.docker.internal을 사용할 수 있습니다.

## 기존 실행 기록 가져오기

같은 실행 ID로 두 출처의 완료된 내보내기를 복사합니다. 파일이 모두 기록된 후 **배포 설정 → 가져오기**를 누릅니다. 실시간 네트워크 트래픽에 대한 관찰은 이 가져오기 절차의 범위 밖입니다.

```text
attacker/<run-id>/
  config.json             기존 Console Run의 설정
  result.json             실행 결과
  agent/events.jsonl      Agent 이벤트
  evidence_manifest.json  있는 경우 native file_hashes 및 bundle_hash 검증
gateway/<run-id>/
  manifest.json           Gateway 파일 목록, 바이트 수, SHA-256
  events.jsonl            독립 Gateway 이벤트
```

Windows 설치본에서는 설치 작업 폴더를 기준으로 위 경로를 사용합니다. 업그레이드 시 설치 프로그램은 새 폴더가 없으면 기존 `input/agent`와 `input/gateway`를 각각 새 위치로 옮깁니다. 소스에서 Docker Compose를 사용하는 경우 기존 반입 위치를 유지하려면 `.env`에 `TEMPERA_AGENT_EXPORTS=./input/agent`와 `TEMPERA_GATEWAY_EXPORTS=./input/gateway`를 지정할 수 있습니다.

개발 환경에서 실행 데이터를 저장소 밖에 두려면 `.env`에 `TEMPERA_DATA_DIR=<호스트 폴더>`를 지정합니다. 그 폴더 아래의 `attacker/`, `agent-runs/`, `gateway/`가 각각 컨테이너의 `/input/agent`, `/input/agent-runs`, `/input/gateway`에 연결됩니다. 지정하지 않으면 이전과 같은 위치(프로젝트 폴더)를 씁니다. 세 경로를 개별 변수로 지정하면 그 값이 우선합니다. 이 설정은 기존 데이터를 옮기거나 복사하지 않습니다.

- 실행마다 각 출처의 파일을 별도로 복사합니다. 동일 실행 ID의 재가져오기는 기존 보관본을 덮어쓰지 않습니다. 원본 파일의 SHA-256과 바이트 수를 보관하고, 보관 이후 무결성을 다시 검사할 수 있습니다. 로그 파일 복사는 64 KiB 단위입니다. 대용량 이벤트·분석 입력에는 대화형 조회 제한이 있으며 기록 파일 자체는 보관합니다.
- 독립 Gateway 이벤트는 Gateway manifest에 해당 이벤트 파일이 있고 검증을 통과했을 때만 판정에 사용합니다. 정책 스냅샷이 없으면 NOT_EVALUATED, 근거가 불충분하면 원본 판정기가 INCONCLUSIVE 등을 반환합니다. 해시 검증은 제출 파일의 일치 여부를 검사합니다. 운영 당시 수집이 완전했다는 증명은 별도의 원본 자료가 필요합니다.
- 실행 이력에서 원본 화면으로 들어가거나 배포 설정의 실행별 링크에서 파일·RoE·보고서를 확인합니다. 운영 서버의 고객 기록은 설치 파일에 동봉하지 않습니다.

## 소스에서 재현

프로젝트 루트에서 `docker compose build` 후 PowerShell로 `.\scripts\build-installer.ps1`을 실행하면 Windows .NET Framework 컴파일러가 이미지가 들어 있는 `deployment/windows/installers/TemperaSetup-<릴리스>.exe`를 생성합니다. `apps/console/requirements.txt`의 의존성을 설치한 뒤 `python -m unittest discover -s tests -v`를 실행하면 임시 상태 디렉터리에서 원본 UI 체크섬, 환경 등록, 증적, RoE, DOCX, 로컬 모의 AI Endpoint를 검증합니다.
