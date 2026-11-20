from collections.abc import Mapping
from sqlite3 import Error as SQLiteError

from backend.recognition import RecognitionConflict
from backend.security.user_context import USER_ACCESS, authorize_user
from ..transaction_records import TransactionRecords
from ..workbench_identity_binding import execution_owner
from .material_origins import SharedProjectLease
from .turn_logical_scope import TurnLogicalScope
from .workbench_receipts import (
    _CONTEXT_SOURCES as _CONTEXT_SOURCES,
    _DIVISIONS as _DIVISIONS,
    _has_ask_sources as _has_ask_sources,
    _parts as _parts,
    _receipt as _receipt,
    _without_ask_sources as _without_ask_sources,
    _without_sources as _without_sources,
    has_receipt_sources as has_receipt_sources,
)


def _physical_source(lease):
    return lease.project_id, lease.namespace, lease.root_identity


class SharedReceiptDelivery:
    def __init__(self, application, project):
        self.application, self.project = application, project
        self._bound = {}

    def bind(self, turn, kind, shared_leases):
        # 本次视图已从实际Actor事务核对原生归属，保存同一对象供交付复用。
        self._bound[turn['id']] = (turn, kind, tuple(shared_leases))

    def _historical_scope(self, turn):
        bound = self._bound.get(turn['id'])
        if bound is not None and bound[0] is turn:
            return bound[1], bound[2]
        # 原编号回放可能直接带已保存回执，先重取同一轮的实际归属。
        logical = TurnLogicalScope(self.application)
        try:
            with logical.records.begin_read() as transaction:
                reader = TransactionRecords(transaction)
                row = reader.read('v2_turns', turn['id'])
                if row is None or any(row.payload[field] != turn[field] for field in ('thread_id', 'intent', 'user_text')):
                    return None, ()
                if turn['intent'] == 'do' and (row.payload['project_id'] != self.project
                        or row.payload['receipt']['do'].get('kernel_turn_id') != _receipt(turn, 'do').get('kernel_turn_id')):
                    return None, ()
                leases = []
                kind = logical.read(row, reader=reader, shared_leases=leases)
                if kind == 'shared' and turn['intent'] == 'multi' and not self._matched_parts(logical, reader, row, turn):
                    return None, ()
                return kind, tuple(leases)
        except (OSError, SQLiteError, ValueError, KeyError, TypeError, IndexError):
            return None, ()

    @staticmethod
    def _matched_parts(logical, reader, row, turn):
        from .route_reuse import dependency_parent

        for index, part in enumerate(_parts(turn)):
            if not _has_ask_sources(part):
                continue
            identity = part['turn_id']
            if identity != row.payload['part_turn_ids'][index]:
                return False
            child = reader.read('v2_turns', identity)
            if child is None or child.payload['intent'] != 'ask' or child.payload['project_id'] != part['project_id']:
                return False
            dependency_parent(reader, row.object_id, identity, source_owner=logical.records)
        return True

    def _current_lease(self, project):
        state = self.application.state
        access = USER_ACCESS.get()
        factory = getattr(state, 'shared_query_factory', None)
        if (access is None or factory is None or access.target_user_id != getattr(state, 'server_user_id', None)
                or factory.registry.users is not getattr(getattr(state, 'server_context', None), 'users', None)):
            return None
        registry = factory.registry
        try:
            owner = execution_owner(self.application, state.recognition_records, state.recognition_documents)
            if owner['owner_user_id'] != access.target_user_id:
                return None
            if authorize_user(registry.users, access.caller, access.target_user_id) != access:
                return None
            return SharedProjectLease.acquire(registry, access.caller, project)
        except (ValueError, OSError, SQLiteError):
            return None

    def turns(self, values):
        selected = {index: self._historical_scope(turn) for index, turn in enumerate(values)
            if has_receipt_sources(turn) and (turn['intent'] != 'do' or turn.get('scope_kind') == 'shared')}
        if not selected:
            return values
        projects = {lease.project_id for kind, leases in selected.values() if kind == 'shared' for lease in leases}
        current = {project: self._current_lease(project) for project in projects}
        result = list(values)
        for index, (kind, leases) in selected.items():
            if kind == 'personal' and result[index].get('scope_kind') != 'shared':
                continue
            if kind != 'shared' or not leases or any(current[lease.project_id] is None
                    or _physical_source(lease) != _physical_source(current[lease.project_id]) for lease in leases):
                result[index] = _without_sources(result[index])
        return result

    def result(self, value):
        turn = value.get('turn') if isinstance(value, Mapping) else None
        if isinstance(turn, Mapping) and turn.get('scope_kind') is None:
            observed = {'thread_id': value.get('thread_id'), **turn}
            kind, leases = self._historical_scope(observed)
            if kind not in {'personal', 'shared'}:
                raise RecognitionConflict('turn_logical_scope_changed')
            # 多段首发与旧回放都从实际归属读取，结果字段不授予原生执行资格。
            turn = {**turn, 'scope_kind': kind}
            self.bind(turn, kind, leases)
            value = {**value, 'turn': turn}
        projected, = self.turns([turn])
        return {**value, 'turn': projected} if projected is not turn else value
