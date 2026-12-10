# 장시간 안정성 검증 (soak)

`scripts/soak/long_run_stability.py`는 실제 `TaskCoordinator`/`TaskStore`를 모델·네트워크 없이
반복 실행해, 오래 도는 Run에서만 드러나는 문제(행, 중복 실행, 스레드/메모리 증가, DB 비대화,
SQLite 손상)를 찾는다. 모델 품질이나 탐지 성능을 재는 도구가 아니다.

ARTEX의 `scripts/verify.sh --full`(엔진 루프에 Go race detector 적용)에 대응하는 Python 실행
검증이며, ARTEX 엔진의 timeout/pause/drain/heartbeat 경로를 같은 이름의 시나리오로 반복한다.

## 실행

```bash
# 빠른 확인 (약 30초)
python scripts/soak/long_run_stability.py --cycles 8 --warmup 2

# 야간 검증: 8시간 동안 계속
python scripts/soak/long_run_stability.py --minutes 480

# 부하를 키운 경우
python scripts/soak/long_run_stability.py --minutes 120 --workers 4 --intents 40
```

리포트는 `artifacts/soak/<UTC timestamp>/report.json`에 남는다(`--report-dir`로 변경).
게이트가 모두 통과하면 종료 코드 0, 실패는 1, 행(hang)은 3이다. 행이 감지되면 watchdog이
전체 스레드 트레이스백과 그때까지의 리포트를 남기고 프로세스를 종료한다.

## 시나리오

| 시나리오 | 실행 경로 |
| --- | --- |
| `throughput` | 여러 Worker가 intent를 계속 계획·선점·정산 |
| `heartbeat` | 긴 action이 도는 동안 상주 Planner가 heartbeat로 계속 재계획 |
| `stop_churn` | Run 도중 운영자가 실행 중 intent 하나를 중지 |
| `pause_resume` | Run 도중 일시정지 후 재개·완료 |
| `timeout` | wall-clock deadline 도달 시 작업 정산 후 `timeout` 보고 |
| `restart` | 프로세스가 running으로 남긴 intent를 재시작 후 한 번만 재개 |
| `stall` | 아무것도 만들지 못하는 Planner/Worker가 무한 루프 없이 종료 |

## 게이트

| 게이트 | 기본 임계 | 의미 |
| --- | --- | --- |
| `cycles_terminated` | 위반 0 | 모든 주기가 기대한 종료 사유로 끝남 |
| `no_duplicate_work` | 위반 0 | 같은 intent가 두 번 실행되지 않음 |
| `threads_bounded` | warmup + 8 | 스레드 수가 주기마다 누적되지 않음 |
| `memory_retained_per_cycle` | 192 KiB/cycle | tracemalloc 기준 주기당 잔존 증가 기울기 |
| `rss_growth_bounded` | 128 MiB | warmup 이후 RSS 증가량 |
| `database_growth_stable` | 3.0배 | 후반부 intent당 DB 증가가 전반부 대비 폭증하지 않음 |
| `sqlite_integrity` | `ok` | 종료 시 `PRAGMA quick_check` |

야간 검증처럼 길게 돌릴수록 `--max-rss-growth-mb 64`처럼 임계를 조일 수 있다. 첫 10개
주기(`--warmup`)는 import/캐시 예열이라 누수 계산에서 제외한다.

## 리포트 읽기

`cycles[]`의 각 항목은 상태, 소요 시간, 실행 intent 수, 최대 스레드 수, RSS, tracemalloc
현재/피크, 핸들 수, DB 크기를 담는다. 실패한 주기는 `problems`에 이유가 들어 있다
(`status 'done' not in ('timeout',)`, `duplicate intent execution: [...]`,
`unsettled intents: [...]`).

실패 시 우선 볼 곳:

- `hang` → `faulthandler` 트레이스백의 마지막 프레임(대개 store 트랜잭션 또는 `wait`).
- `duplicate intent execution` → `claim_next`/`recover_running` 이후 중복 선점.
- `unsettled intents` → 종료 후에도 `open`/`running`으로 남은 작업.
- `memory_retained_per_cycle`/`rss_growth_bounded` → 주기 간 누적 참조(로그, 캐시, 미해제 Future).
- `database_growth_stable` → intent당 노드/이벤트가 실행할수록 늘어나는지.

## 한계

- 스크립트된 Planner/Worker를 쓰므로 실제 모델 호출, 네트워크, Docker 격리는 다루지 않는다.
- tracemalloc은 Python 할당만 본다. C 확장(예: sqlite3) 내부 누수는 RSS 게이트로만 관찰된다.
- 검증 중 tracemalloc을 켜면 실제보다 느리다. 처리량 수치로 제품 성능을 판단하지 않는다.
