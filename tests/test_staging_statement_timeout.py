import io
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from roomquest import preview_worker as w


def test_sqlstate_and_reason_both_required():
    def test(payload):
        return w._staging_statement_timed_out(io.BytesIO(json.dumps(payload).encode()))
    assert test({'code': '57014', 'message': 'canceling statement due to statement timeout'})
    assert not test({'code': '57014', 'message': 'canceling statement due to user request'})
    assert not test({'code': '23505', 'message': 'canceling statement due to statement timeout'})
    assert not test({'code': '57014', 'message': 'x' * 5000})
    assert not w._staging_statement_timed_out(io.BytesIO(b'invalid JSON'))


@pytest.mark.parametrize('incremental', [True, False])
def test_acknowledges_every_original_row_once_and_reuses_smaller_batch(incremental):
    attempted, accepted = [], []
    events = [dict(id=i) for i in range(32)]
    def rpc(path, payload):
        rows = payload['p_events']
        attempted.append(len(rows))
        assert payload['p_registered_native_content_version'] == 1
        if len(rows) > 6:
            raise w.StagingStatementTimeout('database_unavailable')
        accepted.extend(rows)
        return {'accepted': True, 'staged': len(rows)} if incremental else len(rows)
    with patch.object(w, 'supabase_rpc', side_effect=rpc):
        if incremental:
            ctx = SimpleNamespace(collection_context={}, source_key='municipal', policy_context='p', context_hash='h')
            count = w._stage_incremental_events(ctx, {'changed': events}, native_content=True,
                                               deadline=float('inf'), observe_phase=None)
        else:
            count = w._stage_legacy_events({'source_key': 'municipal'}, events, native_content=True,
                                          deadline=float('inf'), observe_phase=None)
    assert count == len(events) and accepted == events
    assert attempted[:3] == [20, 10, 5] and max(attempted[3:]) <= 5


@pytest.mark.parametrize('error,limit', [(w.PreviewError('database_unavailable'), 1),
                                        (w.StagingStatementTimeout('database_unavailable'), 3)])
def test_generic_failure_and_singleton_timeout_propagate_without_ack(error, limit):
    with patch.object(w, 'supabase_rpc', side_effect=error) as rpc, pytest.raises(w.PreviewError):
        list(w._stage_responses('stage', {}, [{'id': i} for i in range(4)],
                               deadline=float('inf'), observe_phase=None))
    assert rpc.call_count == limit


def test_exhausted_lease_cannot_begin_a_smaller_batch():
    with patch.object(w, 'supabase_rpc', side_effect=w.StagingStatementTimeout('database_unavailable')) as rpc, \
         patch.object(w, 'monotonic', side_effect=[1, 8]), pytest.raises(w.PreviewError, match='staging_deadline'):
        list(w._stage_responses('stage', {}, [{'id': 1}, {'id': 2}],
                               deadline=10, observe_phase=None))
    assert rpc.call_count == 1
