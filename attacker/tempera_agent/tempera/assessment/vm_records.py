"""Point-in-time VM review results, committed atomically with the run's report."""

import json
from time import time_ns
from uuid import uuid4

from tempera.assessment.vm_review import VMReview
from tempera.state.operation import _verified_report


def pinned_review(projection, pre_report, plan, *, work=None, finding_id=None):
    if plan is None:
        raise ValueError('VM review requires a pinned operation')
    payload, ref = _verified_report(pre_report, plan['report_ref'])
    if payload['initial_target']['key']['kind'] != 'vm':
        raise ValueError('expected a pinned VM inventory')
    validated = VMReview.from_verified(payload, ref)
    if validated.to_dict() != projection:
        raise ValueError('VM review differs from the validated report')
    # Task-scoped citations change on reimport. Keep their task-independent identities.
    snapshot_source = payload.get('snapshot', {}).get('source_id')
    sources = {s.ref.record_id: [s.source_id, s.source_record_id] for s in validated.sources}
    records = {row['ref']['record_id']: row for relation in payload['confirmed_relationships']
               for row in relation['observations']}
    task = next((step for step in (work or {}).get('steps', ())
                 if step['task']['kind'] == 'summarize_relationships'), None)
    if task is None:
        task = next((step for step in (work or {}).get('steps', ())
                     if step['task']['kind'] == 'review_report'), None)
    recheck = next((step for step in (work or {}).get('steps', ())
                    if step['task']['kind'] == 'recheck_finding'), None)
    if recheck:
        parent = (work or {})['steps'][recheck['origin'] - 1]
        recheck = {**recheck, 'origin_task': parent}
    return json.dumps({'review': projection, 'sources': sources, 'snapshot_source': snapshot_source,
                       'records': records, 'task': task,
                       'recheck_task': {'finding_id': finding_id, 'work': recheck} if recheck else None})


def freeze_review(db, run_id, plan, projection):
    """Only the lifecycle's validated WorkEngine projection reaches this boundary."""
    review = json.loads(projection)['review']
    if plan is None or review['report_ref'] != plan['report_ref']:
        raise ValueError('VM review does not match pinned report')
    db.execute('''CREATE TABLE vm_review_result (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), result_id TEXT UNIQUE NOT NULL,
        run_id TEXT NOT NULL, committed_ns INTEGER NOT NULL, projection TEXT NOT NULL)''')
    db.execute('INSERT INTO vm_review_result VALUES(1,?,?,?,?)',
               (uuid4().hex, run_id, time_ns(), projection))
    db.execute('''CREATE TABLE vm_findings (
        finding_id TEXT PRIMARY KEY, result_id TEXT NOT NULL REFERENCES vm_review_result(result_id),
        kind TEXT NOT NULL, identifier TEXT NOT NULL, UNIQUE(result_id, kind, identifier))''')
