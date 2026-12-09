"""Replay the stored, rejected planner tool calls (state-p6/*/planner-errors) through the current validator.
Read-only on state-p6. Scope/URL checking is stubbed to accept (none of the 78 rejections was a URL or scope problem)."""
import glob, json, os, sys, collections
from types import SimpleNamespace
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "packages", "tempera-agent", "src"), os.path.join(ROOT, "packages", "tempera-contracts", "src")]
from tempera.agents.strategy.planner import AssessmentPlanner, _ToolArgumentsError

def make():
    p = AssessmentPlanner.__new__(AssessmentPlanner)
    p.refusals = []; p.scope_refusals = []; p.capability_refusals = []
    p._check_url = lambda url, method="GET": None
    return p

res = collections.Counter(); per_run = collections.defaultdict(lambda: [0, 0]); detail = []
for f in sorted(glob.glob(os.path.join(HERE, "..", "state-p6", "*", "agent", "runs", "*", "planner-errors", "*.json"))):
    d = json.load(open(f, encoding="utf8")); run = f.split(os.sep)[-6]
    call = SimpleNamespace(name=d["tool_name"], arguments=d["arguments"], id="x")
    try:
        make()._action_tool_call_plan([call], {"intents": []}); ok = True; why = ""
    except _ToolArgumentsError as e:
        ok = False; why = json.dumps(e.field_errors, sort_keys=True)
    except Exception as e:  # other validation (e.g. report_finding needs state)
        ok = None; why = type(e).__name__ + ": " + str(e)[:80]
    key = (d["tool_name"], "accepted_now" if ok else ("still_rejected" if ok is False else "not_replayable"))
    res[key] += 1; per_run[run][0] += 1; per_run[run][1] += 1 if ok else 0
    detail.append({"run": run, "tool": d["tool_name"], "now": key[1], "why": why,
                   "orig_field_errors": d.get("field_errors")})
out = {"total": sum(res.values()), "by_tool_outcome": {"|".join(k): v for k, v in res.items()},
       "runs_with_rejections": len(per_run), "runs_fully_cleared": sum(1 for a, b in per_run.values() if a == b),
       "detail": detail}
json.dump(out, open(os.path.join(HERE, "replay_planner_errors.json"), "w", encoding="utf8"), indent=1)
print(json.dumps({k: v for k, v in out.items() if k != "detail"}, indent=1))
