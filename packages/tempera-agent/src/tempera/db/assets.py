"""Global ARTEX assets, task membership, scope and exploration anchors."""
from __future__ import annotations

from ipaddress import ip_address, ip_network
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from tempera.db.tasks import TaskStore

_KINDS = frozenset({'root_domain', 'subdomain', 'ip', 'service', 'endpoint', 'app'})
# 'resolves' is DNS lineage (enrich_domain). The others are semantic: what one asset lets an
# operation do to another, recorded from a mechanically observed effect, never from a guess.
_RELATION_KINDS = frozenset({'resolves', 'enables_access_to'})
_SCOPE_KINDS = frozenset({
    'company', 'root_domain', 'subdomain', 'ip', 'cidr', 'icp', 'keyword',
})
_MULTI_LABEL_SUFFIXES = frozenset({
    'ac.jp', 'co.jp', 'co.kr', 'co.uk', 'com.au', 'com.br', 'com.cn', 'com.sg',
    'edu.au', 'go.jp', 'gov.au', 'gov.cn', 'gov.uk', 'ne.jp', 'net.au', 'net.cn',
    'or.jp', 'org.au', 'org.cn', 'org.uk',
})


def _strip_host_port(value: str) -> str:
    raw = value.strip()
    if raw.startswith('['):
        try:
            return urlsplit('//' + raw).hostname or raw
        except ValueError:
            return raw
    if raw.count(':') == 1:
        host, port = raw.rsplit(':', 1)
        if host and port.isdigit():
            return host
    return raw


def _domain_key(value: str) -> str:
    raw = _strip_host_port(value).strip().rstrip('.').lower()
    if not raw:
        raise ValueError('invalid domain scope')
    try:
        result = raw.encode('idna').decode('ascii')
    except UnicodeError:
        raise ValueError('invalid domain scope') from None
    labels = result.split('.')
    if any(not label or len(label) > 63 or label.startswith('-') or label.endswith('-')
           or any(not (char.isalnum() or char == '-') for char in label)
           for label in labels):
        raise ValueError('invalid domain scope')
    return result


def _root_domain(value: str) -> str:
    host = _domain_key(value)
    labels = host.split('.')
    suffix_size = 2 if '.'.join(labels[-2:]) in _MULTI_LABEL_SUFFIXES else 1
    return host if len(labels) <= suffix_size else '.'.join(labels[-(suffix_size + 1):])


def _normalized_scope(kind: str, value: str) -> tuple[str, str]:
    if kind not in _SCOPE_KINDS or not isinstance(value, str) or not value.strip():
        raise ValueError('invalid task scope')
    raw = value.strip()
    if kind == 'root_domain':
        return kind, _root_domain(raw)
    if kind == 'subdomain':
        return kind, _domain_key(raw)
    if kind in ('ip', 'cidr'):
        candidate = _strip_host_port(raw)
        if '/' not in candidate:
            address = ip_address(candidate)
            return 'ip', f'{address}/{address.max_prefixlen}'
        network = ip_network(candidate, strict=True)
        return 'cidr', str(network)
    if kind == 'icp':
        normalized = ''.join(char for char in raw.lower() if not char.isspace())
    elif kind in ('keyword', 'company'):
        normalized = ' '.join(raw.lower().split())
    else:  # pragma: no cover - _SCOPE_KINDS is exhaustive.
        raise ValueError('invalid task scope')
    if not normalized:
        raise ValueError('invalid task scope')
    return kind, normalized


def _key(kind: str, value: str) -> str:
    if kind not in _KINDS or not isinstance(value, str) or not value.strip():
        raise ValueError('invalid asset identity')
    value = value.strip()
    if kind == 'ip':
        return str(ip_address(value))
    if kind in ('root_domain', 'subdomain'):
        result = value.lower().rstrip('.')
        if not result or any(char.isspace() for char in result) or '/' in result:
            raise ValueError('invalid domain asset')
        return result
    if kind in ('service', 'endpoint'):
        parsed = urlsplit(value)
        if (parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.fragment):
            raise ValueError('invalid URL asset')
        host = parsed.hostname.lower()
        if parsed.port:
            host = f'{host}:{parsed.port}'
        if ':' in parsed.hostname:
            host = f'[{parsed.hostname.lower()}]' + (f':{parsed.port}' if parsed.port else '')
        # Asset identity describes the endpoint shape, not request secrets. Query
        # values remain in the action/evidence boundary and never enter global
        # asset indexes or reports.
        query_names = sorted({name for name, _ in parse_qsl(
            parsed.query, keep_blank_values=True,
        )})
        query_shape = urlencode([(name, '') for name in query_names])
        return urlunsplit((parsed.scheme.lower(), host, parsed.path or '/', query_shape, ''))
    return value


def asset_key(kind: str, value: str) -> str:
    """Return the canonical identity used by persisted ARTEX assets."""
    return _key(kind, value)


class AssetStore:
    """Keep global identity distinct from task provenance and action authority."""

    def __init__(self, tasks: TaskStore):
        self.tasks = tasks

    def upsert(self, kind: str, value: str) -> int:
        key = asset_key(kind, value)
        with self.tasks._connect() as db:
            db.execute('INSERT OR IGNORE INTO assets(kind,asset_key) VALUES(?,?)', (kind, key))
            return db.execute('SELECT id FROM assets WHERE kind=? AND asset_key=?',
                              (kind, key)).fetchone()[0]

    def link(self, task_id: int, asset_id: int, *, source='system', summary='', source_node_id=None) -> bool:
        if not isinstance(source, str) or not source.strip() or not isinstance(summary, str):
            raise ValueError('invalid asset source')
        if len(summary) > 500:
            raise ValueError('asset source summary exceeds 500 characters')
        with self.tasks._connect() as db:
            task = self.tasks._task(db, task_id)
            if not db.execute('SELECT 1 FROM assets WHERE id=?', (asset_id,)).fetchone():
                raise ValueError('unknown asset')
            if source_node_id is not None and not db.execute(
                'SELECT 1 FROM nodes WHERE id=? AND exploration_id=?',
                (source_node_id, task['exploration_id']),
            ).fetchone():
                raise ValueError('source node must belong to task')
            changed = bool(db.execute(
                'INSERT OR IGNORE INTO task_asset_links '
                '(task_id,asset_id,source,source_summary,source_node_id) VALUES(?,?,?,?,?)',
                (task_id, asset_id, source.strip().lower(), summary.strip(), source_node_id),
            ).rowcount)
            if changed and db.execute("SELECT kind FROM assets WHERE id=?", (asset_id,)).fetchone()[0] \
                    in ('root_domain', 'subdomain'):
                db.execute("INSERT OR IGNORE INTO asset_enrichment_jobs(task_id,asset_id,kind) "
                           "VALUES(?,?,'dns')", (task_id, asset_id))
            return changed

    def unlink(self, task_id: int, asset_id: int) -> bool:
        with self.tasks._connect() as db:
            self.tasks._task(db, task_id)
            return bool(db.execute('DELETE FROM task_asset_links WHERE task_id=? AND asset_id=?',
                                   (task_id, asset_id)).rowcount)

    def anchor(self, task_id: int, node_id: int, asset_id: int) -> bool:
        """Link an observation to a task asset without changing the task's scope."""
        with self.tasks._connect() as db:
            task = self.tasks._task(db, task_id)
            if not db.execute('SELECT 1 FROM nodes WHERE id=? AND exploration_id=?',
                              (node_id, task['exploration_id'])).fetchone():
                raise ValueError('node must belong to task')
            if not db.execute('SELECT 1 FROM task_asset_links WHERE task_id=? AND asset_id=?',
                              (task_id, asset_id)).fetchone():
                raise ValueError('asset must be linked to task')
            return bool(db.execute('INSERT OR IGNORE INTO node_assets(node_id,asset_id) VALUES(?,?)',
                                   (node_id, asset_id)).rowcount)

    def add_scope(self, task_id: int, kind: str, value: str, *, source: str, reason='') -> bool:
        """Only an explicit scope mutation can create authority; asset links cannot."""
        kind, value = _normalized_scope(kind, value)
        if source not in ('auto', 'manual', 'agent') or not isinstance(reason, str):
            raise ValueError('scope source must be auto, manual or agent')
        with self.tasks._connect() as db:
            self.tasks._task(db, task_id)
            return bool(db.execute('INSERT OR IGNORE INTO task_scopes '
                                   '(task_id,kind,scope_value,source,reason) VALUES(?,?,?,?,?)',
                                   (task_id, kind, value, source, reason.strip())).rowcount)

    def add_auto_scope(self, task_id: int, asset_type: str, *, domain='', raw_url='', ip='') -> bool:
        """Port ARTEX AddAutoScope for one explicitly configured asset."""
        if type(task_id) is not int or task_id <= 0:
            return False
        try:
            if asset_type in ('root_domain', 'subdomain') and domain:
                return self.add_scope(task_id, asset_type, domain, source='auto')
            if asset_type in ('service', 'endpoint'):
                host = domain
                if not host and raw_url:
                    host = urlsplit(raw_url).hostname or ''
                if host:
                    try:
                        ip_address(host)
                    except ValueError:
                        return self.add_scope(task_id, 'subdomain', host, source='auto')
                if ip:
                    return self.add_scope(task_id, 'ip', ip, source='auto')
            if asset_type == 'ip' and ip:
                return self.add_scope(task_id, 'ip', ip, source='auto')
        except (TypeError, ValueError):
            return False
        return False

    def delete_scope(self, task_id: int, scope_id: int) -> bool:
        if type(scope_id) is not int or scope_id <= 0:
            raise ValueError('scope ID must be positive')
        with self.tasks._connect() as db:
            self.tasks._task(db, task_id)
            return bool(db.execute(
                'DELETE FROM task_scopes WHERE task_id=? AND rowid=?',
                (task_id, scope_id),
            ).rowcount)

    def task_assets(self, task_id: int) -> list[dict]:
        with self.tasks._connect(write=False) as db:
            self.tasks._task(db, task_id)
            return [dict(row) for row in db.execute(
                'SELECT a.id,a.kind,a.asset_key,l.source,l.source_summary,l.source_node_id '
                'FROM task_asset_links l JOIN assets a ON a.id=l.asset_id '
                'WHERE l.task_id=? ORDER BY a.id', (task_id,))]

    def task_scopes(self, task_id: int) -> list[dict]:
        with self.tasks._connect(write=False) as db:
            self.tasks._task(db, task_id)
            result = []
            for row in db.execute(
                'SELECT rowid AS id,task_id,kind,scope_value,source,reason '
                'FROM task_scopes WHERE task_id=? ORDER BY rowid', (task_id,),
            ):
                item = dict(row)
                value = item.pop('scope_value')
                item['company_id'] = int(value) if item['kind'] == 'company' and value.isdigit() else None
                item['domain'] = value if item['kind'] in ('root_domain', 'subdomain') else ''
                item['net'] = value if item['kind'] in ('ip', 'cidr') else ''
                item['value'] = value if item['kind'] in ('company', 'icp', 'keyword') else ''
                result.append(item)
            return result

    def action_in_scope(self, task_id: int, url: str) -> bool:
        """Require an HTTP host to match persisted TaskScope when rows exist."""
        rows = self.task_scopes(task_id)
        if not rows:
            return True
        host = urlsplit(url).hostname or ''
        try:
            address = ip_address(host)
            normalized_host = str(address)
        except ValueError:
            address = None
            try:
                normalized_host = _domain_key(host)
            except ValueError:
                return False
        for row in rows:
            if row['kind'] == 'root_domain' and (
                    normalized_host == row['domain']
                    or normalized_host.endswith('.' + row['domain'])):
                return True
            if row['kind'] == 'subdomain' and normalized_host == row['domain']:
                return True
            if row['kind'] in ('ip', 'cidr') and address is not None:
                if address in ip_network(row['net'], strict=False):
                    return True
        return False

    def link_relation(self, task_id: int, source_asset_id: int, relation: str, target_asset_id: int) -> bool:
        """Record one semantic relation between two of the task's assets: for example, a captured
        session or credential observed at `source_asset_id` was then used to reach
        `target_asset_id` (relation='enables_access_to'). This is provenance for the planner's
        next-step reasoning, not a scope grant: it records what already happened under the
        existing action boundary, and it is never consulted to authorize anything."""
        if relation not in _RELATION_KINDS:
            raise ValueError('unknown asset relation')
        if type(source_asset_id) is not int or type(target_asset_id) is not int:
            raise ValueError('asset ids must be integers')
        if source_asset_id == target_asset_id:
            return False
        with self.tasks._connect() as db:
            self.tasks._task(db, task_id)
            for asset_id in (source_asset_id, target_asset_id):
                if not db.execute('SELECT 1 FROM task_asset_links WHERE task_id=? AND asset_id=?',
                                  (task_id, asset_id)).fetchone():
                    raise ValueError('asset must be linked to task')
            return bool(db.execute(
                'INSERT OR IGNORE INTO asset_edges(source_asset_id,target_asset_id,relation,task_id) '
                'VALUES(?,?,?,?)', (source_asset_id, target_asset_id, relation, task_id),
            ).rowcount)

    def task_asset_edges(self, task_id: int) -> list[dict]:
        """Every recorded relation between this task's assets, source and target identified by
        kind+key so a caller never needs a second round trip to read them."""
        with self.tasks._connect(write=False) as db:
            self.tasks._task(db, task_id)
            return [dict(row) for row in db.execute(
                'SELECT e.relation, e.observed_at, '
                's.id AS source_asset_id, s.kind AS source_kind, s.asset_key AS source_key, '
                't.id AS target_asset_id, t.kind AS target_kind, t.asset_key AS target_key '
                'FROM asset_edges e JOIN assets s ON s.id=e.source_asset_id '
                'JOIN assets t ON t.id=e.target_asset_id '
                'WHERE e.task_id=? ORDER BY e.observed_at', (task_id,))]

    def asset_history(self, asset_id: int) -> dict:
        with self.tasks._connect(write=False) as db:
            asset = db.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
            if asset is None:
                raise ValueError('unknown asset')
            result = dict(asset)
            result['task_ids'] = [row[0] for row in db.execute(
                'SELECT task_id FROM task_asset_links WHERE asset_id=? ORDER BY task_id',
                (asset_id,))]
            result['observations'] = [dict(row) for row in db.execute(
                'SELECT n.id,n.exploration_id,n.kind,n.text FROM node_assets na '
                'JOIN nodes n ON n.id=na.node_id WHERE na.asset_id=? ORDER BY n.id',
                (asset_id,))]
            return result
