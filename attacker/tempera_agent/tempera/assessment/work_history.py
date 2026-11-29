"""Read local work checkpoints without opening a writable operation."""

import json
import sqlite3
from contextlib import closing

from tempera.assessment.output_paths import local_assessment_database, local_output_path


def _has_table(db, name):
    return db.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?', ('table', name)).fetchone()


def read_work_history(run_dir, *, job_id=None):
    directory = local_output_path(run_dir)
    path = local_assessment_database(directory)
    if not path.is_file():
        raise FileNotFoundError('no existing local assessment database')
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            if not _has_table(db, 'work_history'):
                raise ValueError('run has no committed work history')
            row = db.execute('''SELECT w.phase, w.payload, o.reason FROM work_history w
                                JOIN operation o ON o.singleton=w.singleton''').fetchone()
            if row is None:
                raise ValueError('run has no committed work history')
            phase, payload, termination = row
            initial_findings = []
            initial_job = None
            if _has_table(db, 'vm_findings') and _has_table(db, 'vm_review_result'):
                projection = db.execute('SELECT projection FROM vm_review_result').fetchone()
                if projection:
                    initial_task = json.loads(projection[0]).get('task')
                    if initial_task:
                        initial_job = initial_task['task']['job']
                        initial_findings = [row[0] for row in db.execute(
                            'SELECT finding_id FROM vm_findings ORDER BY finding_id')]
    except sqlite3.Error as exc:
        raise ValueError('could not read local work history') from exc

    work = json.loads(payload)
    run_id = directory.name
    context = {'run_id': run_id, 'operation_id': run_id, 'operation_reason': termination,
               'work_reason': work['reason'], 'checkpoint': phase, 'report_ref': work['report_ref']}
    if work.get('report_ref_withheld'):
        context['report_ref_withheld'] = True
    jobs = {job['job']: job for job in work['jobs']}
    steps = {}
    for sequence, step in enumerate(work['steps'], 1):
        step.update(sequence=sequence, work_id=f'{run_id}:{sequence}')
        steps[sequence] = step
    for number, job in jobs.items():
        request = job['request']
        if request['kind'] in {'goal', 'mission_intent'}:
            job['request'] = {'kind': request['kind']}
            if request['kind'] == 'mission_intent':
                job['request']['position'] = number
        refs = list(initial_findings) if number == initial_job else []
        if request.get('finding_id'):
            refs.append(request['finding_id'])
        job.update(job_id=f'{run_id}:job:{number}', finding_refs=refs, steps=[])
    for step in steps.values():
        job = jobs[step['task']['job']]
        predecessor = job['steps'][-1] if job['steps'] else steps.get(job.get('origin'))
        if predecessor:
            step['origin_work_id'] = predecessor['work_id']
        job['steps'].append(step)
    active = work['active_assignment'] if phase == 'assigned' and termination is None else None
    if active is not None:
        job = jobs[active['task']['job']]
        active.update(job_id=job['job_id'], work_id=f"{run_id}:{active['sequence']}")
        if phase == 'assigned':
            job['status'] = 'assigned'
    context['active_assignment'] = active
    for job in jobs.values():
        job['dependency_ids'] = [jobs[number]['job_id'] for number in job['depends_on']]
        if job.get('origin'):
            job['origin_work_id'] = steps[job['origin']]['work_id']
    if job_id is None:
        return {**context, 'jobs': list(jobs.values())}
    job = next((job for job in jobs.values() if job['job_id'] == job_id), None)
    if job is None:
        raise ValueError('unknown job for this run')
    return {**context, 'job': job, 'dependencies': [jobs[n] for n in job['depends_on']],
            'origin_result': steps.get(job.get('origin'))}
