# Tempera Console

Windows에서 Docker로 실행하는 Tempera Console 배포판입니다. 콘솔 코드는 [console](console/)에 모여 있으며, FastAPI 진입점은 [app.py](console/backend/app.py)입니다.

## 실행 흐름과 코드 위치

Proxmox에서는 Console이 Coordinator에 실행을 요청하고, Coordinator가 Attacker Controller를 통해 Agent Runtime을 시작합니다. Gateway는 Coordinator가 별도로 준비하는 관찰 컴포넌트입니다. 콘솔에서 결과를 볼 때는 Agent가 기록한 동작과 Gateway가 관찰한 증적을 같은 실행 ID로 대조합니다.

이 배포판에서 Coordinator와 통신하는 코드는 `console/backend/runs/coordinator_client.py`에 있습니다. 서비스 구현은 인접한 `Tempera_proxmox_server` 저장소의 `coordinator/`, `attacker-controller/`, `gateway/`에서 찾을 수 있고, Agent 소스는 `attacker/tempera_agent/`에 있습니다.

| 디렉터리 | 내용 |
| --- | --- |
| `console/backend/` | FastAPI 앱, 환경 저장소, 실행 이력, 증적 분석, RoE 평가, 보고서 생성 |
| `console/frontend/` | 제품이 브라우저에 제공하는 빌드된 웹 UI. 파일별 체크섬은 `console/frontend.sha256`에 기록 |
| `console/frontend-src/` | 웹 UI 소스와 독립 빌드 설정 |
| `console/contracts/` | API와 백엔드가 공유하는 Pydantic 요청·응답 모델 |
| `console/scenarios/` | 콘솔의 시나리오 목록을 채우는 웹 시나리오 카탈로그 |
| `attacker/` | `tempera_agent/`·`tempera_recon/` 소스와 Agent 실행 설정·결과·이벤트를 두는 위치 |
| `gateway/` | Gateway가 내보낸 관찰 기록과 무결성 확인용 manifest를 가져오는 위치 |
| `deployment/docker/` | Dockerfile, 설치본의 실행 설정, 소스 빌드·개발용 Compose 설정 |
| `deployment/windows/` | Windows 설치 프로그램의 C# 소스 |
| `tests/` | 콘솔 기능, Coordinator 클라이언트 계약, HTTP 연동 테스트 |
| `scripts/` | 개발 서버 실행과 Windows 설치 EXE 빌드 |
| `docs/` | 사용자 가이드, 실행 모드와 Coordinator 연동 문서 |

실행 기록은 `attacker/<run-id>/`와 `gateway/<run-id>/`에 둡니다. Windows 설치 파일은 빌드 후 `deployment/windows/installers/`에 생성됩니다. 로컬 검증 자료는 `tests/artifacts/`에 보관합니다. 이 세 종류의 산출물은 Git 추적 대상에서 제외합니다.

## 개발 및 검증

### 저장하면서 로컬에서 확인하기

Docker Desktop과 현재 릴리스 이미지, Node.js가 준비된 환경에서 프로젝트 루트의 PowerShell로 실행합니다. 처음에는 `npm ci --prefix console/frontend-src`로 의존성을 설치합니다.

```powershell
.\scripts\dev.ps1
```

브라우저에서 [로컬 개발 화면](http://127.0.0.1:5173/)을 엽니다. React 화면은 `console/frontend-src/src`에서 수정하면 저장 시 반영됩니다. 배포용 UI는 `npm run build --prefix console/frontend-src`로 `console/frontend/`에 빌드합니다. `console/` 아래 Python 코드를 수정하면 개발 API가 재시작됩니다.

개발 화면은 `8081`의 콘솔 API와 전용 데이터 볼륨을 사용합니다. 기본 실행 모드는 기존 기록을 조회하는 `archive`입니다. `8080`은 Windows 설치판의 기본 포트입니다. 개발창에서 Ctrl+C를 누르거나 다른 PowerShell에서 `.\scripts\dev.ps1 -Stop`을 실행하면 개발 서버가 종료됩니다. 다음 실행에서도 개발 데이터는 유지됩니다.

### 모델 선택

독립 실행 콘솔의 모델 선택창은 배포 시 확인한 Relay 모델 목록(`console/model-catalog.json`)과 로컬 Provider 설정을 표시합니다. 실시간 목록을 사용하려면 `TEMPERA_MODEL_CATALOG_BASE_URL`에 컨테이너에서 접근할 수 있는 콘솔 또는 Coordinator의 기본 주소를 설정하고 컨테이너를 다시 시작하세요. 목록 조회는 `GET /api/meta/models`를 사용합니다.



### Python 테스트

프로젝트 루트에서 실행합니다.

```powershell
python -m pip install -r console/requirements.txt
python -m unittest discover -s tests -v
```

## Docker 빌드 및 Windows 패키징

루트의 `compose.yaml`은 `deployment/docker/`의 실행 설정과 빌드 설정을 함께 읽습니다. 소스 실행의 기본 포트는 8787입니다. Windows 설치 프로그램에는 실행 설정과 릴리스 태그가 붙은 이미지를 담습니다.

```powershell
docker compose build
.\scripts\build-installer.ps1
```

설치와 데이터 보관 방법은 [사용자 가이드](docs/user-guide.md)에 정리했습니다. 실행 모드는 [실행 계약](docs/SAFE_EXECUTION.md)과 [Coordinator 연동 문서](docs/EXECUTION_PLANE.md)에서 확인할 수 있습니다.
