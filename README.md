# Tempera Console

Windows에서 Docker로 실행하는 Tempera Console 배포판입니다. 콘솔 코드는 [console](console/)에 모여 있으며, FastAPI 진입점은 [app.py](console/backend/app.py)입니다.

| 디렉터리 | 내용 |
| --- | --- |
| `console/backend/` | FastAPI 앱, 환경 저장소, 실행 이력, 증적 분석, RoE 평가, 보고서 생성 |
| `console/frontend/` | 제품이 브라우저에 제공하는 빌드된 웹 UI. 파일별 체크섬은 `console/frontend.sha256`에 기록 |
| `console/contracts/` | API와 백엔드가 공유하는 Pydantic 요청·응답 모델 |
| `console/scenarios/` | 콘솔의 시나리오 목록을 채우는 웹 시나리오 카탈로그 |
| `runtime/` | 로컬 모의 실행기. 실제 Attacker와 Gateway는 외부 Coordinator가 관리합니다. |
| `deployment/docker/` | Dockerfile, 설치본의 실행 설정, 소스 빌드·개발용 Compose 설정 |
| `deployment/windows/` | Windows 설치 프로그램의 C# 소스 |
| `tests/` | 콘솔 기능, Coordinator 클라이언트 계약, HTTP 연동 테스트 |
| `scripts/` | 개발 서버 실행과 Windows 설치 EXE 빌드 |
| `docs/` | 사용자 가이드, 실행 모드와 Coordinator 연동 문서 |

루트의 `input/agent/`와 `input/gateway/`에는 가져올 실행 기록을 두고, `dist/`에서는 설치 파일과 릴리스 검증 기록을 찾을 수 있습니다.

## 개발 및 검증

### 저장하면서 로컬에서 확인하기

Docker Desktop과 현재 릴리스 이미지, Node.js, 인접한 `../Tempera_proxmox_server/console/frontend`의 npm 의존성이 준비된 환경에서 프로젝트 루트의 PowerShell로 실행합니다.

```powershell
.\scripts\dev.ps1
```

브라우저에서 [로컬 개발 화면](http://127.0.0.1:5173/)을 엽니다. React 화면은 `../Tempera_proxmox_server/console/frontend/src`에서 수정하면 저장 시 반영됩니다. 이 저장소의 `console/`과 `runtime/` 아래 Python 코드를 수정하면 개발 API가 재시작됩니다.

개발 화면은 `8081`의 모의 실행 API와 전용 데이터 볼륨을 사용합니다. `8080`은 기존 설치판과 기존 데이터 확인용입니다. 개발창에서 Ctrl+C를 누르거나 다른 PowerShell에서 `.\scripts\dev.ps1 -Stop`을 실행하면 개발 서버가 종료됩니다. 다음 실행에서도 개발 데이터는 유지됩니다.

### 모델 선택

독립 실행 콘솔의 모델 선택창은 배포 시 확인한 Relay 모델 목록(`console/simulation-models.json`)과 로컬 Provider 설정을 표시합니다. 실시간 목록을 사용하려면 `TEMPERA_MODEL_CATALOG_BASE_URL`에 컨테이너에서 접근할 수 있는 콘솔 또는 Coordinator의 기본 주소를 설정하고 컨테이너를 다시 시작하세요. 목록 조회는 `GET /api/meta/models`를 사용합니다.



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
