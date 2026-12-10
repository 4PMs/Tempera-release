"""Long-duration stability verification (soak) for the Tempera agent runtime.

What it does
------------
Runs the real ``TaskCoordinator`` + ``TaskStore`` in repeated cycles, one scenario per cycle,
for as long as asked (minutes/hours) or for a fixed cycle count. No model and no network are
involved: the Planner and Worker are scripted, so a failure here is a runtime failure, not a
model-quality result.

Scenarios exercised through the same paths a real Run takes:

* ``throughput``    - continuous planning/claiming/settling of many intents, several workers.
* ``heartbeat``     - a resident Planner beating while one long action runs.
* ``stop_churn``    - an operator stopping one running intent mid-Run.
* ``pause_resume``  - pause mid-Run, then resume and finish.
* ``timeout``       - a Run that reaches its wall-clock deadline must settle as ``timeout``.
* ``restart``       - work left running by a dead process is reopened once and finished.
* ``stall``         - a Planner that keeps producing nothing must end, not spin.

Measured every cycle: wall time, termination reason, duplicate intent execution, unsettled
intents, thread count, traced Python memory (tracemalloc), RSS, process handle count and
SQLite size/integrity. Gates fail the run on hangs, duplicate execution, unbounded thread
growth, retained-memory slope, RSS growth, superlinear database growth, or a corrupt store.

Usage
-----
    python scripts/soak/long_run_stability.py --minutes 2
    python scripts/soak/long_run_stability.py --minutes 480          # overnight
    python scripts/soak/long_run_stability.py --cycles 40 --workers 4

Exit codes: 0 all gates passed, 1 a gate failed, 2 bad configuration.

The report is written to ``artifacts/soak/<timestamp>/report.json`` (override with
``--report-dir``). ARTEX parallel: its ``scripts/verify.sh --full`` runs the Go race detector
over the engine's loop; this is the Python equivalent for long-lived coordination state.
"""
from __future__ import annotations

import argparse
import ctypes
import faulthandler
import json
import os
import sys
import tempfile
import threading
import time
import tracemalloc
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _entry in (ROOT / "packages" / "tempera-agent" / "src", ROOT):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from tempera.agent.coordination import (  # noqa: E402
    IntentRequest, PlanResult, TaskCoordinator, WorkerResult,
)
from tempera.db.tasks import TaskStore  # noqa: E402

STALL_DISABLED = 1_000_000
MIB = 1024 * 1024
KIB = 1024

SCENARIOS = ("throughput", "heartbeat", "stop_churn", "pause_resume", "timeout", "restart", "stall")


# --------------------------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------------------------
@dataclass
class SoakConfig:
    minutes: float = 0.0
    cycles: int = 120
    warmup: int = 10
    workers: int = 4
    intents: int = 40
    batch: int = 8
    work_ms: float = 2.0
    long_work_ms: float = 300.0
    heartbeat: float = 0.05
    sample_seconds: float = 0.02
    cycle_timeout: float = 120.0
    trace_memory: bool = True
    max_thread_growth: int = 8
    max_retained_kib_per_cycle: float = 192.0
    max_rss_growth_mb: float = 128.0
    max_db_growth_ratio: float = 3.0
    scenarios: tuple[str, ...] = SCENARIOS
    report_dir: str = str(ROOT / "artifacts" / "soak")

    @property
    def work_seconds(self) -> float:
        return self.work_ms / 1000.0

    @property
    def long_work_seconds(self) -> float:
        return self.long_work_ms / 1000.0

    @property
    def min_cycles(self) -> int:
        return self.warmup + 3


# --------------------------------------------------------------------------------------------
# process metrics (stdlib only)
# --------------------------------------------------------------------------------------------
def _rss_bytes() -> int | None:
    """Resident set size of this process, in bytes."""
    if sys.platform == "win32":
        try:
            class _ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            counters = _ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                    ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        except Exception:  # noqa: BLE001 - metrics must never break the soak
            return None
        return None
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            pages = int(handle.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return None


def _open_handles() -> int | None:
    """Kernel handles (Windows) or open file descriptors (POSIX)."""
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            count = ctypes.c_ulong()
            if kernel32.GetProcessHandleCount(ctypes.c_void_p(kernel32.GetCurrentProcess()),
                                              ctypes.byref(count)):
                return int(count.value)
        except Exception:  # noqa: BLE001
            return None
        return None
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return None


def _db_bytes(path: Path) -> int:
    total = 0
    for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        try:
            total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _slope(xs: list[float], ys: list[float]) -> float:
    """Least-squares slope of y over x; 0.0 when there are too few points."""
    n = len(xs)
    if n < 3:
        return 0.0
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denominator


class _Sampler:
    """Samples thread count and RSS for the duration of one cycle."""

    def __init__(self, interval: float):
        self.interval = max(0.005, interval)
        self.threads: list[int] = []
        self.rss: list[int] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="soak-sampler", daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.threads.append(threading.active_count())
            rss = _rss_bytes()
            if rss:
                self.rss.append(rss)

    def __enter__(self):
        self.threads.append(threading.active_count())
        rss = _rss_bytes()
        if rss:
            self.rss.append(rss)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=2.0)
        return False

    @property
    def max_threads(self) -> int:
        return max(self.threads, default=threading.active_count())

    @property
    def min_rss(self) -> int:
        return min(self.rss, default=0)

    @property
    def max_rss(self) -> int:
        return max(self.rss, default=0)


# --------------------------------------------------------------------------------------------
# scripted planner / worker
# --------------------------------------------------------------------------------------------
class ScriptedPlanner:
    """Plans in bounded batches, then proves the goal from the first observed fact.

    ``target=0`` means "never plan new work" (used by restart/timeout/stall cycles). ``prove=False``
    keeps a goal open forever, which is what the timeout cycle needs.
    """

    def __init__(self, *, target: int, batch: int, prefix: str, prove: bool = True):
        self.target = target
        self.batch = batch
        self.prefix = prefix
        self.prove = prove
        self.planned = 0
        self.calls = 0
        self.proofs = 0

    def __call__(self, state: dict) -> PlanResult:
        self.calls += 1
        if state.get("closing") or state.get("final"):
            return PlanResult()
        open_goals = [g for g in state.get("goals", ()) if g.get("state") == "open"]
        if not open_goals:
            return PlanResult()
        live = [i for i in state.get("intents", ()) if i.get("state") in ("open", "running")]
        facts = [f for f in state.get("facts", ()) if f.get("state") == "confirmed"]
        if live or self.planned >= self.target:
            # Only claim the goal once the configured work was actually issued, so a cycle
            # exercises its whole intent budget instead of ending after the first fact.
            if not live and facts and self.prove and self.planned >= self.target:
                self.proofs += 1
                return PlanResult(proofs=((open_goals[0]["id"], facts[-1]["id"]),))
            return PlanResult()
        count = min(self.batch, self.target - self.planned)
        first = self.planned
        self.planned += count
        return PlanResult(intents=tuple(
            IntentRequest(f"{self.prefix} probe {first + i}", intent_id=f"{self.prefix}-{first + i}")
            for i in range(count)))


class ScriptedWorker:
    """Records what was claimed, optionally sleeps, and yields one fact (or none for stall tests)."""

    def __init__(self, claims: list[str], work_seconds: float, *, produce_facts: bool = True):
        self.claims = claims
        self.work_seconds = work_seconds
        self.produce_facts = produce_facts

    def __call__(self, state, intent, context=None) -> WorkerResult:
        self.claims.append(intent["intent_id"])
        if self.work_seconds:
            time.sleep(self.work_seconds)
        if not self.produce_facts:
            return WorkerResult()
        return WorkerResult(facts=(f"observed {intent['intent_id']}",))


# --------------------------------------------------------------------------------------------
# scenarios
# --------------------------------------------------------------------------------------------
def _new_task(store: TaskStore, index: int, *, timeout_seconds: int = 0):
    task_id = store.create(f"soak cycle {index}", "soak", timeout_seconds=timeout_seconds)
    store.admit(task_id, ready=True)
    store.bootstrap(task_id, goals=[f"soak goal {index}"])
    return task_id


def cycle_throughput(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    claims: list[str] = []
    planner = ScriptedPlanner(target=cfg.intents, batch=cfg.batch, prefix=f"t{index}")
    worker = ScriptedWorker(claims, cfg.work_seconds)
    coordinator = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)
    status = coordinator.run(task_id, max_steps=cfg.intents + 20, worker_count=cfg.workers, resident=True)
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("done",), "store": store}


def cycle_heartbeat(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    """One long action while a resident Planner keeps beating: the action must not be lost."""
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    claims: list[str] = []
    planner = ScriptedPlanner(target=1, batch=1, prefix=f"h{index}")
    worker = ScriptedWorker(claims, cfg.long_work_seconds)
    coordinator = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)
    status = coordinator.run(task_id, max_steps=20, worker_count=1, resident=True)
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("done",), "store": store,
            "detail": {"heartbeat_planner_calls": planner.calls}}


def _wait_for_running(store: TaskStore, task_id: int, count: int, *, seconds: float = 5.0) -> int:
    """Poll until `count` intents are running/done, so an operator action lands mid-Run."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            state = store.show(task_id)
        except Exception:  # noqa: BLE001 - the Run may already have ended
            return 0
        observed = sum(1 for i in state["intents"] if i["state"] in ("running", "done"))
        if observed >= count:
            return observed
        time.sleep(0.001)
    return 0


def cycle_stop_churn(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    claims: list[str] = []
    planner = ScriptedPlanner(target=cfg.intents, batch=cfg.batch, prefix=f"s{index}")
    worker = ScriptedWorker(claims, max(cfg.work_seconds, 0.01))
    stopped: list[int] = []

    def stop_one():
        try:
            running = [i for i in store.show(task_id)["intents"] if i["state"] == "running"]
            if running and store.stop_running_intent(task_id, running[0]["id"]):
                stopped.append(running[0]["id"])
        except Exception:  # noqa: BLE001 - the Run may already have ended
            pass

    timer = threading.Timer(0.0, lambda: (_wait_for_running(store, task_id, 2), stop_one()))
    timer.daemon = True
    timer.start()
    try:
        coordinator = TaskCoordinator(store, planner, worker,
                                      planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)
        status = coordinator.run(task_id, max_steps=cfg.intents + 20, worker_count=cfg.workers, resident=True)
    finally:
        timer.cancel()
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("done",), "store": store, "detail": {"stopped": len(stopped)}}


def cycle_pause_resume(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    claims: list[str] = []
    planner = ScriptedPlanner(target=cfg.intents, batch=cfg.batch, prefix=f"p{index}")
    worker = ScriptedWorker(claims, max(cfg.work_seconds, 0.01))
    coordinator = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)

    def pause():
        try:
            _wait_for_running(store, task_id, max(2, cfg.workers))
            store.pause(task_id)
        except Exception:  # noqa: BLE001 - the Run may already have ended
            pass

    timer = threading.Timer(0.0, pause)
    timer.daemon = True
    timer.start()
    try:
        first = coordinator.run(task_id, max_steps=cfg.intents + 20, worker_count=cfg.workers, resident=True)
    finally:
        timer.cancel()

    second = None
    if first == "paused":
        store.resume(task_id)
        resumed = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)
        second = resumed.run(task_id, max_steps=cfg.intents + 20, worker_count=cfg.workers, resident=True)
    final = second or first
    return {"task_id": task_id, "status": final, "claims": claims, "planner": planner,
            "expected": ("done",), "store": store,
            "detail": {"first_run": first, "second_run": second}}


def cycle_timeout(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    """The Run must end at its wall-clock deadline, settle its work and report timeout."""
    store = TaskStore(db_path)
    task_id = _new_task(store, index, timeout_seconds=1)
    store.stamp_first_run(task_id)
    claims: list[str] = []
    planner = ScriptedPlanner(target=10_000, batch=cfg.batch, prefix=f"x{index}", prove=False)
    worker = ScriptedWorker(claims, max(cfg.work_seconds, 0.01))
    coordinator = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=0.0, stall_rounds=STALL_DISABLED)
    status = coordinator.run(task_id, max_steps=None, worker_count=2)
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("timeout",), "store": store}


def cycle_restart(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    """A process dies holding one intent; a new store instance must reopen it exactly once."""
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    store.apply_plan(task_id, observed_worker_revision=0,
                     intents=(IntentRequest(f"r{index} crashed probe", intent_id=f"r{index}-crashed"),))
    claimed = store.claim_next(task_id, "worker-dead")

    fresh = TaskStore(db_path)                      # simulates a new process on the same data
    recovered = fresh.recover_running(task_id)

    claims: list[str] = []
    planner = ScriptedPlanner(target=0, batch=1, prefix=f"r{index}")
    worker = ScriptedWorker(claims, cfg.work_seconds)
    coordinator = TaskCoordinator(fresh, planner, worker,
                                  planner_heartbeat_seconds=cfg.heartbeat, stall_rounds=STALL_DISABLED)
    status = coordinator.run(task_id, max_steps=20, worker_count=1, resident=True)
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("done",), "store": fresh,
            "detail": {"crashed_claim": claimed["intent_id"] if claimed else None,
                       "recovered": recovered}}


def cycle_stall(db_path: Path, cfg: SoakConfig, index: int) -> dict:
    """A Planner and Worker that produce nothing new must end the Run, not spin forever."""
    store = TaskStore(db_path)
    task_id = _new_task(store, index)
    claims: list[str] = []
    planner = ScriptedPlanner(target=20, batch=1, prefix=f"z{index}", prove=False)
    worker = ScriptedWorker(claims, cfg.work_seconds, produce_facts=False)
    coordinator = TaskCoordinator(store, planner, worker,
                                  planner_heartbeat_seconds=0.0, stall_rounds=2)
    status = coordinator.run(task_id, max_steps=None, worker_count=1)
    return {"task_id": task_id, "status": status, "claims": claims, "planner": planner,
            "expected": ("stalled", "no_executable_intent", "coverage_incomplete"), "store": store}


CYCLE_FUNCTIONS = {
    "throughput": cycle_throughput,
    "heartbeat": cycle_heartbeat,
    "stop_churn": cycle_stop_churn,
    "pause_resume": cycle_pause_resume,
    "timeout": cycle_timeout,
    "restart": cycle_restart,
    "stall": cycle_stall,
}


# --------------------------------------------------------------------------------------------
# cycle execution and measurement
# --------------------------------------------------------------------------------------------
class _Watchdog:
    """Fires once if a cycle overruns. The cycle runs in the main thread on purpose: running it in a
    second thread together with tracemalloc can block inside sqlite on Windows (seen while building
    this harness), which would look like a product hang."""

    def __init__(self, seconds: float, on_expire):
        self.seconds = seconds
        self.on_expire = on_expire
        self._timer = threading.Timer(seconds, self._fire)
        self._timer.daemon = True

    def _fire(self) -> None:
        self.on_expire()

    def __enter__(self):
        self._timer.start()
        return self

    def __exit__(self, *exc):
        self._timer.cancel()
        return False


def _duplicates(claims: list[str]) -> list[str]:
    seen: set[str] = set()
    repeated: set[str] = set()
    for claim in claims:
        (repeated if claim in seen else seen).add(claim)
    return sorted(repeated)


def _unsettled(store: TaskStore, task_id: int) -> list[str]:
    try:
        state = store.show(task_id)
    except Exception:  # noqa: BLE001 - a corrupt store is reported by the integrity gate
        return ["<unreadable>"]
    return [str(i.get("intent_id") or f"node-{i['id']}") for i in state["intents"]
            if i["state"] in ("open", "running")]


def run_cycle(scenario: str, db_path: Path, cfg: SoakConfig, index: int, *, on_hang=None) -> dict:
    started = time.monotonic()
    traced_peak = 0
    if cfg.trace_memory:
        tracemalloc.reset_peak()
    expire = on_hang or (lambda: (_ for _ in ()).throw(RuntimeError("cycle watchdog expired")))
    with _Sampler(cfg.sample_seconds) as sampler, _Watchdog(cfg.cycle_timeout, expire):
        outcome = CYCLE_FUNCTIONS[scenario](db_path, cfg, index)
    duration = time.monotonic() - started
    if cfg.trace_memory:
        traced_peak = tracemalloc.get_traced_memory()[1]

    claims = outcome.get("claims") or []
    store = outcome["store"]
    task_id = outcome["task_id"]
    status = outcome["status"]
    expected = outcome.get("expected") or ()
    duplicates = _duplicates(claims)
    unsettled = _unsettled(store, task_id)
    traced_current = tracemalloc.get_traced_memory()[0] if cfg.trace_memory else 0
    rss = _rss_bytes() or 0
    handles = _open_handles()

    problems = []
    if status not in expected:
        problems.append(f"status {status!r} not in {expected}")
    if duplicates:
        problems.append(f"duplicate intent execution: {duplicates}")
    if unsettled:
        problems.append(f"unsettled intents: {unsettled}")
    if cfg.trace_memory and traced_peak == 0:
        problems.append("tracemalloc reported no allocation")

    record = {
        "cycle": index,
        "scenario": scenario,
        "status": status,
        "expected": list(expected),
        "ok": not problems,
        "problems": problems,
        "error": None,
        "duration_sec": round(duration, 4),
        "intents_claimed": len(claims),
        "unique_intents": len(set(claims)),
        "duplicate_claims": duplicates,
        "unsettled_intents": unsettled,
        "threads_max": sampler.max_threads,
        "rss_max_mb": round(sampler.max_rss / MIB, 2),
        "traced_current_kib": round(traced_current / KIB, 1),
        "traced_peak_kib": round(traced_peak / KIB, 1),
        "rss_mb": round(rss / MIB, 2),
        "handles": handles,
        "db_mb": round(_db_bytes(db_path) / MIB, 3),
        "task_id": task_id,
        "planner_calls": outcome["planner"].calls,
        "detail": outcome.get("detail") or {},
    }
    return record


# --------------------------------------------------------------------------------------------
# gates
# --------------------------------------------------------------------------------------------
def _gate(name: str, passed: bool, detail: str, **values) -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail,
            **{key: value for key, value in values.items()}}


def evaluate_gates(records: list[dict], cfg: SoakConfig) -> list[dict]:
    gates: list[dict] = []
    failed_cycles = [r for r in records if not r["ok"] or r["error"]]
    gates.append(_gate(
        "cycles_terminated", not failed_cycles,
        f"{len(records) - len(failed_cycles)}/{len(records)} cycles terminated as expected",
        failures=[{"cycle": r["cycle"], "scenario": r["scenario"],
                   "problems": r["problems"] or [r["error"]]} for r in failed_cycles][:10]))

    duplicates = [{"cycle": r["cycle"], "scenario": r["scenario"], "intents": r["duplicate_claims"]}
                  for r in records if r["duplicate_claims"]]
    gates.append(_gate("no_duplicate_work", not duplicates,
                       "every intent was claimed at most once" if not duplicates
                       else f"{len(duplicates)} cycles executed an intent twice",
                       duplicates=duplicates[:10]))

    measured = records[cfg.warmup:]
    if len(measured) >= 3:
        thread_baseline = max(r["threads_max"] for r in records[:max(1, cfg.warmup)]) if cfg.warmup else measured[0]["threads_max"]
        thread_peak = max(r["threads_max"] for r in measured)
        allowed = thread_baseline + cfg.max_thread_growth
        gates.append(_gate(
            "threads_bounded", thread_peak <= allowed,
            f"peak {thread_peak} threads, warmup baseline {thread_baseline}, allowed {allowed}",
            peak=thread_peak, baseline=thread_baseline, allowed=allowed))
    else:
        gates.append(_gate("threads_bounded", True, "skipped: too few measured cycles", skipped=True))

    if cfg.trace_memory and len(measured) >= 3:
        xs = [float(r["cycle"]) for r in measured]
        ys_kib = [float(r["traced_current_kib"]) for r in measured]
        slope = _slope(xs, ys_kib)
        retained = ys_kib[-1] - min(ys_kib)
        gates.append(_gate(
            "memory_retained_per_cycle", slope <= cfg.max_retained_kib_per_cycle,
            f"traced-memory slope {slope:.1f} KiB/cycle (allowed {cfg.max_retained_kib_per_cycle:.0f}), "
            f"end-minus-min {retained:.0f} KiB",
            slope_kib_per_cycle=round(slope, 2), retained_kib=round(retained, 1),
            allowed_kib_per_cycle=cfg.max_retained_kib_per_cycle))
    else:
        gates.append(_gate("memory_retained_per_cycle", True,
                           "skipped: tracing off or too few measured cycles", skipped=True))

    if len(measured) >= 3:
        rss_baseline = min(r["rss_max_mb"] for r in records[:max(1, cfg.warmup)]) if cfg.warmup else measured[0]["rss_max_mb"]
        rss_growth = measured[-1]["rss_mb"] - rss_baseline
        hours = max(measured[-1]["duration_sec"] + measured[0]["duration_sec"], 1e-6) / 3600.0
        per_hour = rss_growth / max(hours, 1e-6)
        gates.append(_gate(
            "rss_growth_bounded", rss_growth <= cfg.max_rss_growth_mb,
            f"RSS grew {rss_growth:.1f} MiB from the warmup baseline "
            f"(allowed {cfg.max_rss_growth_mb:.0f} MiB)",
            growth_mb=round(rss_growth, 2), allowed_mb=cfg.max_rss_growth_mb,
            indicative_mb_per_hour=round(per_hour, 2)))
    else:
        gates.append(_gate("rss_growth_bounded", True, "skipped: too few measured cycles", skipped=True))

    if len(measured) >= 4:
        half = len(measured) // 2
        def bytes_per_intent(rows):
            intents = sum(r["unique_intents"] for r in rows)
            return (rows[-1]["db_mb"] - rows[0]["db_mb"]) * MIB / max(1, intents)
        first, second = bytes_per_intent(measured[:half]), bytes_per_intent(measured[half:])
        ratio = second / first if first > 0 else 0.0
        gates.append(_gate(
            "database_growth_stable", ratio <= cfg.max_db_growth_ratio,
            f"second-half {second:.0f} B/intent vs first-half {first:.0f} B/intent "
            f"(ratio {ratio:.2f}, allowed {cfg.max_db_growth_ratio})",
            ratio=round(ratio, 3), bytes_per_intent_first=round(first, 1),
            bytes_per_intent_second=round(second, 1)))
    else:
        gates.append(_gate("database_growth_stable", True, "skipped: too few measured cycles", skipped=True))

    return gates


def database_integrity(db_path: Path) -> dict:
    import sqlite3
    try:
        connection = sqlite3.connect(str(db_path))
        try:
            result = connection.execute("PRAGMA quick_check").fetchone()
        finally:
            connection.close()
        ok = bool(result and result[0] == "ok")
        return _gate("sqlite_integrity", ok, f"PRAGMA quick_check -> {result[0] if result else 'no result'}")
    except Exception as exc:  # noqa: BLE001
        return _gate("sqlite_integrity", False, f"{type(exc).__name__}: {exc}")


# --------------------------------------------------------------------------------------------
# main soak loop
# --------------------------------------------------------------------------------------------
def _synthetic_record(index: int, scenario: str, status: str, problem: str, db_path: Path) -> dict:
    return {"cycle": index, "scenario": scenario, "status": status, "expected": [],
            "ok": False, "problems": [problem], "error": status,
            "duration_sec": 0.0, "intents_claimed": 0, "unique_intents": 0,
            "duplicate_claims": [], "unsettled_intents": [],
            "threads_max": threading.active_count(), "rss_max_mb": 0.0,
            "traced_current_kib": 0.0, "traced_peak_kib": 0.0,
            "rss_mb": round((_rss_bytes() or 0) / MIB, 2), "handles": _open_handles(),
            "db_mb": round(_db_bytes(db_path) / MIB, 3), "task_id": None,
            "planner_calls": 0, "detail": {}}


def _build_report(cfg: SoakConfig, records: list[dict], started_at: datetime,
                  db_path: Path, *, elapsed: float | None = None,
                  hang: dict | None = None) -> tuple[dict, Path]:
    gates = evaluate_gates(records, cfg)
    gates.append(database_integrity(db_path))
    ok = all(gate["passed"] for gate in gates)
    elapsed = sum(r["duration_sec"] for r in records) if elapsed is None else elapsed
    measured = records[cfg.warmup:]
    summary = {
        "ok": ok and hang is None,
        "hang": hang,
        "cycles": len(records),
        "measured_cycles": len(measured),
        "elapsed_sec": round(elapsed, 2),
        "cycles_per_minute": round(len(records) / max(elapsed, 1e-6) * 60, 2),
        "intents_executed": sum(r["unique_intents"] for r in records),
        "failures": sum(1 for r in records if not r["ok"]),
        "threads_peak": max((r["threads_max"] for r in records), default=0),
        "traced_kib": records[-1]["traced_current_kib"] if records else 0.0,
        "rss_mb": records[-1]["rss_mb"] if records else 0.0,
        "db_mb": records[-1]["db_mb"] if records else 0.0,
        "gates_passed": sum(1 for gate in gates if gate["passed"]),
        "gates_total": len(gates),
    }
    report = {
        "version": 1,
        "kind": "tempera-long-run-stability",
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "environment": {"python": sys.version.split()[0], "platform": sys.platform,
                        "pid": os.getpid(), "cwd": str(ROOT)},
        "config": {**asdict(cfg), "scenarios": list(cfg.scenarios), "db_path": str(db_path)},
        "summary": summary,
        "gates": gates,
        "cycles": records,
    }
    report_dir = Path(cfg.report_dir) / started_at.strftime("%Y%m%dT%H%M%SZ")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(report_path)
    return report, report_path


def _log_gates(report: dict, log) -> None:
    log("")
    for gate in report["gates"]:
        log(f"  {'PASS' if gate['passed'] else 'FAIL'}  {gate['name']:<26} {gate['detail']}")
    summary = report["summary"]
    log("")
    log(f"{'PASS' if summary['ok'] else 'FAIL'}  {summary['gates_passed']}/{summary['gates_total']} gates, "
        f"{summary['cycles']} cycles, {summary['intents_executed']} intents, "
        f"{summary['elapsed_sec']:.1f}s, report: {report['report_path']}")


def run_soak(cfg: SoakConfig, *, log=print) -> dict:
    if not cfg.scenarios:
        raise ValueError("at least one scenario is required")
    unknown = [name for name in cfg.scenarios if name not in CYCLE_FUNCTIONS]
    if unknown:
        raise ValueError(f"unknown scenario(s): {', '.join(unknown)}")

    workdir = Path(tempfile.mkdtemp(prefix="tempera-soak-"))
    db_path = workdir / "soak.sqlite3"
    if cfg.trace_memory:
        tracemalloc.start(1)

    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    records: list[dict] = []
    index = 0
    log(f"Tempera soak: {cfg.workers} workers, {cfg.intents} intents/cycle, "
        f"{'%.1f min' % cfg.minutes if cfg.minutes else '%d cycles' % cfg.cycles}, "
        f"scenarios={','.join(cfg.scenarios)}")

    def hang_handler(hang_index: int, hang_scenario: str):
        def handle() -> None:
            faulthandler.dump_traceback()
            records.append(_synthetic_record(hang_index, hang_scenario, "hang",
                                             f"cycle exceeded {cfg.cycle_timeout:.0f}s (hang)", db_path))
            report, _ = _build_report(cfg, records, started_at, db_path,
                                      elapsed=time.monotonic() - started,
                                      hang={"cycle": hang_index, "scenario": hang_scenario,
                                            "timeout_sec": cfg.cycle_timeout})
            log(f"FAIL cycle {hang_index} ({hang_scenario}) hung; report: {report['report_path']}")
            _log_gates(report, log)
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(3)          # a hung runtime cannot be reasoned about further
        return handle

    try:
        while True:
            elapsed = time.monotonic() - started
            if cfg.minutes:
                if elapsed >= cfg.minutes * 60 and index >= cfg.min_cycles:
                    break
            elif index >= cfg.cycles:
                break
            scenario = cfg.scenarios[index % len(cfg.scenarios)]
            try:
                record = run_cycle(scenario, db_path, cfg, index,
                                   on_hang=hang_handler(index, scenario))
            except Exception as exc:  # noqa: BLE001 - a failed cycle is data, not a crash
                record = _synthetic_record(index, scenario, "error", f"{type(exc).__name__}: {exc}", db_path)
            records.append(record)
            log(f"[{index + 1:>4}] {scenario:<12} {record['status']:<20} "
                f"{record['duration_sec']:>7.3f}s  intents={record['intents_claimed']:<4} "
                f"threads={record['threads_max']:<3} rss={record['rss_mb']:>6.1f}MiB "
                f"traced={record['traced_current_kib']:>8.1f}KiB db={record['db_mb']:>7.2f}MiB"
                + ("" if record["ok"] else "  <- " + "; ".join(record["problems"])))
            index += 1
    finally:
        if cfg.trace_memory:
            tracemalloc.stop()

    report, _ = _build_report(cfg, records, started_at, db_path, elapsed=time.monotonic() - started)
    _log_gates(report, log)
    return report


def parse_args(argv: list[str] | None = None) -> SoakConfig:
    parser = argparse.ArgumentParser(description="Long-duration stability verification for the Tempera agent runtime.")
    parser.add_argument("--minutes", type=float, default=0.0,
                        help="run for this many minutes (0 = use --cycles)")
    parser.add_argument("--cycles", type=int, default=120, help="cycle count when --minutes is 0")
    parser.add_argument("--warmup", type=int, default=10, help="cycles excluded from leak gates")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--intents", type=int, default=40, help="intents per throughput-style cycle")
    parser.add_argument("--batch", type=int, default=8, help="intents per Planner batch")
    parser.add_argument("--work-ms", type=float, default=2.0, help="scripted Worker duration")
    parser.add_argument("--long-work-ms", type=float, default=300.0, help="duration for the heartbeat cycle")
    parser.add_argument("--heartbeat", type=float, default=0.05, help="resident Planner heartbeat seconds")
    parser.add_argument("--sample-ms", type=float, default=20.0, help="metric sampling interval")
    parser.add_argument("--cycle-timeout", type=float, default=120.0, help="a cycle slower than this is a hang")
    parser.add_argument("--no-trace", action="store_true", help="disable tracemalloc (faster, no memory-slope gate)")
    parser.add_argument("--max-thread-growth", type=int, default=8)
    parser.add_argument("--max-retained-kib-per-cycle", type=float, default=192.0)
    parser.add_argument("--max-rss-growth-mb", type=float, default=128.0)
    parser.add_argument("--max-db-growth-ratio", type=float, default=3.0)
    parser.add_argument("--only", default="", help="comma-separated scenarios to run")
    parser.add_argument("--report-dir", default=str(ROOT / "artifacts" / "soak"))
    parser.add_argument("--list-scenarios", action="store_true")
    args = parser.parse_args(argv)

    if args.list_scenarios:
        print("\n".join(SCENARIOS))
        raise SystemExit(0)
    if args.cycles < 0 or args.minutes < 0:
        parser.error("--cycles and --minutes must be nonnegative")
    if not args.minutes and args.cycles < 1:
        parser.error("either --cycles >= 1 or --minutes > 0 is required")
    if args.warmup < 0:
        parser.error("--warmup must be nonnegative")
    if args.workers < 1 or args.intents < 1 or args.batch < 1:
        parser.error("--workers, --intents and --batch must be positive")
    if args.cycle_timeout <= 0:
        parser.error("--cycle-timeout must be positive")
    scenarios = tuple(name.strip() for name in args.only.split(",") if name.strip()) or SCENARIOS
    unknown = [name for name in scenarios if name not in CYCLE_FUNCTIONS]
    if unknown:
        parser.error(f"unknown scenario(s): {', '.join(unknown)}; choose from {', '.join(SCENARIOS)}")

    return SoakConfig(
        minutes=args.minutes, cycles=args.cycles, warmup=args.warmup, workers=args.workers,
        intents=args.intents, batch=args.batch, work_ms=args.work_ms,
        long_work_ms=args.long_work_ms, heartbeat=args.heartbeat,
        sample_seconds=args.sample_ms / 1000.0, cycle_timeout=args.cycle_timeout,
        trace_memory=not args.no_trace, max_thread_growth=args.max_thread_growth,
        max_retained_kib_per_cycle=args.max_retained_kib_per_cycle,
        max_rss_growth_mb=args.max_rss_growth_mb, max_db_growth_ratio=args.max_db_growth_ratio,
        scenarios=scenarios, report_dir=args.report_dir,
    )


def main(argv: list[str] | None = None) -> int:
    cfg = parse_args(argv)
    report = run_soak(cfg)
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
