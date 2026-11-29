"""Offline member findings. Only existing local ledgers can be opened."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from uuid import uuid4

from tempera.assessment.output_paths import local_assessment_database, local_output_path


@contextmanager
def _existing(directory, *, write=False):
    path = local_assessment_database(local_output_path(directory))
    if not path.is_file():
        raise FileNotFoundError('no existing local assessment database')
    mode = 'rw' if write else 'ro'
    with closing(sqlite3.connect(f'{path.as_uri()}?mode={mode}', uri=True, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db, _result(db, path.parent.name)


@dataclass(frozen=True)
class _Result:
    run_id: str
    result_id: str
    committed_ns: int
    review: dict
    sources: dict
    snapshot_source: str | None
    approval_id: str
    task: dict | None = None
    records: dict | None = None
    recheck_task: dict | None = None

    def category(self, kind):
        return [r for r in self.review['relationships'] if r['kind'] == kind]

    def member_refs(self, kind, identifier):
        return [ref for row in self.category(kind) if row['identifier'] == identifier
                for ref in row['source_refs']]

    def decision(self, outcome, refs):
        return {'run_id': self.run_id, 'result_id': self.result_id,
                'operation_id': self.run_id, 'approval_id': self.approval_id, 'task': self.task,
                'report_ref': self.review['report_ref'], 'outcome': outcome, 'source_refs': refs,
                'source_records': [(self.records or {})[ref['record_id']] for ref in refs
                                   if ref['record_id'] in (self.records or {})]}


def _result(db, run_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vm_review_result'").fetchone():
        raise ValueError('no committed VM review result')
    row = db.execute('''SELECT v.*, o.snapshot FROM vm_review_result v CROSS JOIN operation o
                        WHERE o.singleton=1 AND o.reason='completed' AND o.report IS NOT NULL''').fetchone()
    if row is None or row['run_id'] != run_id:
        raise ValueError('no committed VM review for this run identity')
    data = json.loads(row['projection'])
    if data['review']['report_ref'] != json.loads(row['snapshot'])['report_ref']:
        raise ValueError('review does not match the pinned report')
    return _Result(run_id, row['result_id'], row['committed_ns'],
                   approval_id=json.loads(row['snapshot'])['approval_id'], **data)


def _show(db, result, finding_id):
    row = db.execute('SELECT * FROM vm_findings WHERE finding_id=? AND result_id=?',
                     (finding_id, result.result_id)).fetchone()
    if row is None:
        raise ValueError('unknown finding for this run')
    kind, identifier = row['kind'], row['identifier']
    return {'finding_id': finding_id, 'vm_id': result.review['vm_id'], 'kind': kind,
            'identifier': identifier, 'initial': result.decision('observed', result.member_refs(kind, identifier)),
            'rechecks': _rechecks(db, finding_id)}


def _rechecks(db, finding_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='vm_finding_rechecks'").fetchone():
        return []
    return [json.loads(row[0]) for row in db.execute(
        'SELECT decision FROM vm_finding_rechecks WHERE finding_id=? ORDER BY rowid', (finding_id,))]


def member_decision(review, kind, identifier):
    members = [row for row in review['relationships'] if row['kind'] == kind]
    refs = [ref for row in members if row['identifier'] == identifier for ref in row['source_refs']]
    if refs:
        return 'still_observed', refs
    outcome = ('not_observed_in_supplied_records' if kind in review['complete_kinds']
               else 'insufficient_data')
    return outcome, [review['report_ref'], *(ref for row in members for ref in row['source_refs'])]


def prepare_recheck(run_dir, finding_id, plan, inventory):
    with _existing(run_dir) as (db, initial):
        finding = _show(db, initial, finding_id)
        if inventory['initial_target']['key'] != {'kind': 'vm', 'identifier': finding['vm_id']}:
            raise ValueError('follow-up review belongs to a different VM')
        snapshot = inventory.get('snapshot', {}).get('source_id')
        request = [initial.result_id, finding_id, plan.approval_id, plan.report_ref.to_dict()]
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        run_id = f'recheck-{digest}'
        earlier = {row.get('snapshot_source') for row in finding['rechecks'] if row['run_id'] != run_id}
        if (initial.approval_id == plan.approval_id or not snapshot
                or snapshot == initial.snapshot_source or snapshot in earlier):
            raise ValueError('recheck requires a separate approval and distinct inventory submission')
        return {'run_id': run_id, **{key: finding[key] for key in ('finding_id', 'vm_id', 'kind', 'identifier')}}


def recover_recheck(run_dir, finding_id, followup_dir, plan):
    from tempera.assessment.lifecycle import OperationLifecycle

    with _existing(followup_dir) as (_, result):
        if (result.approval_id != plan.approval_id or result.review['report_ref'] != plan.report_ref.to_dict()
                or not result.recheck_task or result.recheck_task['finding_id'] != finding_id):
            raise ValueError('committed review does not match the requested recheck')
    report = OperationLifecycle.republish(followup_dir)
    finding = recheck_finding(run_dir, finding_id, followup_dir, require_task=True)
    decision = next(row for row in finding['rechecks'] if row['result_id'] == result.result_id)
    return {'run_dir': str(followup_dir), 'report': str(report), 'finding_recheck': decision}


def recheck_finding(run_dir, finding_id, followup_dir, *, require_task=False):
    with _existing(followup_dir) as (_, followup):
        pass
    with _existing(run_dir, write=True) as (db, initial):
        finding = _show(db, initial, finding_id)
        if any(row['result_id'] == followup.result_id for row in finding['rechecks']):
            return finding
        if initial.review['vm_id'] != followup.review['vm_id']:
            raise ValueError('follow-up review belongs to a different VM')
        if (initial.run_id == followup.run_id or initial.approval_id == followup.approval_id
                or followup.committed_ns <= initial.committed_ns):
            raise ValueError('recheck requires a separately approved later run')
        earlier = {row.get('snapshot_source') for row in finding['rechecks']}
        if (not followup.snapshot_source or followup.snapshot_source == initial.snapshot_source
                or followup.snapshot_source in earlier):
            raise ValueError('recheck requires a distinct inventory submission')
        kind, identifier = finding['kind'], finding['identifier']
        outcome, refs = member_decision(followup.review, kind, identifier)
        decision = followup.decision(outcome, refs)
        matching_task = followup.recheck_task and followup.recheck_task['finding_id'] == finding_id
        if require_task and not matching_task:
            raise ValueError('follow-up work did not produce a recheck result')
        if matching_task:
            task = followup.recheck_task['work']
            if task['result']['status'] != outcome or task['result']['source_refs'] != refs:
                raise ValueError('recheck task disagrees with the committed inventory')
            decision['task'] = task
        decision['snapshot_source'] = followup.snapshot_source
        db.execute('''CREATE TABLE IF NOT EXISTS vm_finding_rechecks (
            finding_id TEXT NOT NULL REFERENCES vm_findings(finding_id),
            result_id TEXT NOT NULL, decision TEXT NOT NULL, PRIMARY KEY(finding_id, result_id))''')
        db.execute('INSERT INTO vm_finding_rechecks VALUES(?,?,?)',
                   (finding_id, followup.result_id, json.dumps(decision)))
        return _show(db, initial, finding_id)


def show_finding(run_dir, finding_id):
    with _existing(run_dir) as (db, result):
        return _show(db, result, finding_id)


def open_finding(run_dir, kind, identifier):
    with _existing(run_dir, write=True) as (db, result):
        if not result.member_refs(kind, identifier):
            raise ValueError('member was not observed in this review')
        db.execute('''INSERT INTO vm_findings VALUES(?,?,?,?)
                      ON CONFLICT(result_id, kind, identifier) DO NOTHING''',
                   (uuid4().hex, result.result_id, kind, identifier))
        row = db.execute('SELECT finding_id FROM vm_findings WHERE result_id=? AND kind=? AND identifier=?',
                         (result.result_id, kind, identifier)).fetchone()
        return _show(db, result, row[0])


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(prog='tempera finding')
    commands = parser.add_subparsers(dest='command', required=True)
    handlers = {'open': (open_finding, ('run_dir', 'kind', 'identifier')),
                'show': (show_finding, ('run_dir', 'finding_id')),
                'recheck': (recheck_finding, ('run_dir', 'finding_id', 'followup_dir'))}
    for name, (handler, fields) in handlers.items():
        command = commands.add_parser(name)
        for field in fields:
            command.add_argument(field)
        command.set_defaults(handler=handler, fields=fields)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(args.handler(*(getattr(args, field) for field in args.fields)), indent=2))
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, f'error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
