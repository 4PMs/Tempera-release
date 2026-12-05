# Tempera Console

Windows에서 Docker로 실행하는 Tempera Console 배포판입니다. 콘솔 코드는 [console](apps/console/)에 모여 있으며, FastAPI 진입점은 [app.py](apps/console/backend/app.py)입니다.

## 실행 흐름과 코드 위치

고객 배포판은 Windows Docker Desktop에서 Console과 container-local Gateway Controller를 함께 실행합니다. Agent Runtime은 Console 컨테이너 안에서 실행되고, Gateway Controller가 별도 관측 세션과 증적을 관리합니다. 고객이 등록한 승인 대상만 점검하며 Target VM, Proxmox, SSH, Jump Host 또는 별도 Gateway VM은 필요하지 않습니다.

Console은 실행 시 같은 Run ID로 Gateway 세션을 만들고, Action ID를 포함한 요청을 Gateway로 보냅니다. 실행이 끝나면 Controller 증적을 읽기 전용으로 봉인해 Verification Shadow 결과와 연결합니다. Proxmox 연동 코드는 호환 경로로 남아 있지만 기본 Docker 배포 경로에서는 사용하지 않습니다.

| 디렉터리 | 내용 |
| --- | --- |
| `apps/console/backend/` | FastAPI 앱, 환경 저장소, 실행 이력, 증적 분석, RoE 평가, 보고서 생성 |
| `apps/console/frontend/` | 제품이 브라우저에 제공하는 빌드된 웹 UI. 파일별 체크섬은 `apps/console/frontend.sha256`에 기록 |
| `apps/console/contracts/` | API와 백엔드가 공유하는 Pydantic 요청·응답 모델 |
| `apps/console/scenarios/` | 콘솔의 시나리오 목록을 채우는 웹 시나리오 카탈로그 |
| `packages/tempera-agent/` | `tempera` Agent 라이브러리와 CLI/Defense 패키지. `src` 레이아웃을 사용하고 기존 `tempera` import namespace를 유지 |
| `attacker/` | 현재 남아 있는 `tempera_recon/` 소스와 호환용/개발용 경로. Agent core 소스의 새 위치는 `packages/tempera-agent/` |
| `gateway/` | Gateway가 내보낸 관찰 기록과 무결성 확인용 manifest를 가져오는 위치 |
| `deployment/docker/` | Dockerfile, 설치본의 실행 설정, 소스 빌드·개발용 Compose 설정 |
| `deployment/windows/` | Windows 설치 프로그램의 C# 소스 |
| `tests/` | 콘솔 기능, Coordinator 클라이언트 계약, HTTP 연동 테스트 |
| `scripts/` | 개발 서버 실행과 Windows 설치 EXE 빌드 |
| `docs/` | 사용자 가이드, 실행 모드와 Coordinator 연동 문서 |

실행 기록은 개발 환경의 `agent-runs/<run-id>/`, Console 상태 볼륨, `gateway/<run-id>/`에 둡니다. Windows 설치 파일은 빌드 후 `deployment/windows/installers/`에 생성됩니다. 로컬 검증 자료는 `tests/artifacts/`에 보관합니다. 이 산출물들은 Git 추적 대상에서 제외합니다.

## 개발 및 검증

### 로컬 실행

프로젝트 루트에서 Docker 이미지를 빌드한 뒤 콘솔을 실행합니다. Node.js나 별도 프론트엔드 설치는 필요하지 않습니다.

```powershell
docker compose build console
.\scripts\dev.ps1
```

브라우저에서 [로컬 콘솔](http://127.0.0.1:5173/)을 엽니다. `dev.ps1`은 이미 빌드된 이미지의 웹 UI와 API를 함께 실행합니다. 다른 포트가 필요하면 `-Port 5183`을 지정할 수 있습니다. 종료할 때는 `.\scripts\dev.ps1 -Stop`을 실행합니다. 콘솔 데이터는 다음 실행에도 유지됩니다.

### 모델 선택

독립 실행 콘솔의 모델 선택창은 배포 시 확인한 Relay 모델 목록(`apps/console/model-catalog.json`)과 로컬 Provider 설정을 표시합니다. 실시간 목록을 사용하려면 `TEMPERA_MODEL_CATALOG_BASE_URL`에 컨테이너에서 접근할 수 있는 콘솔 또는 Coordinator의 기본 주소를 설정하고 컨테이너를 다시 시작하세요. 목록 조회는 `GET /api/meta/models`를 사용합니다.



### Python 테스트

프로젝트 루트에서 실행합니다.

```powershell
python -m pip install -r apps/console/requirements.txt
python -m unittest discover -s tests -v
```

## Docker 빌드 및 Windows 패키징

루트의 `compose.yaml`은 `deployment/docker/`의 실행 설정과 빌드 설정을 함께 읽습니다. 소스 실행의 기본 포트는 `127.0.0.1:8080`입니다. Windows 설치 프로그램에는 실행 설정과 릴리스 태그가 붙은 이미지, 시작·중지·진단 스크립트가 포함됩니다.

```powershell
docker compose build
.\scripts\build-installer.ps1
```

설치와 데이터 보관 방법은 [사용자 가이드](docs/guides/user-guide.md)에 정리했습니다. 실행 모드는 [실행 계약](docs/architecture/SAFE_EXECUTION.md)과 [Coordinator 연동 문서](docs/architecture/EXECUTION_PLANE.md)에서 확인할 수 있습니다.
