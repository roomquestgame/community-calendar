"""Run actual worker control flow with typed RPC/clock/provider boundaries.

AST extraction keeps this focused suite independent of provider SDK imports.
It executes the committed helper and collect_category, not a reimplementation.
No network, database, credentials, or production fixtures are used.
"""
import ast
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


def page(before=0, after=10, **changes):
    return {'outcome': 'continued', 'more': True, 'seen': after-before,
            'cursor_before': before, 'cursor_after': after,
            'time_yielded': False, 'snapshot_at': 'observation-A', **changes}


def completed(before=10, after=18):
    return page(before, after, outcome='completed', more=False)


@pytest.fixture
def worker(monkeypatch):
    source = Path(__file__).parents[1] / 'roomquest/category_worker.py'
    tree = ast.parse(source.read_text())
    constants = {'CATEGORIES', 'PUBLICATION_TIMEOUT_SECONDS', 'FINISH_TIMEOUT_SECONDS',
                 'FINISH_MARGIN_SECONDS', 'INVOCATION_BUDGET_SECONDS', 'MAX_ICAL_PUBLICATION_PAGES'}
    nodes = [n for n in tree.body if (isinstance(n, ast.FunctionDef)
             and n.name in {'_ical_page_can_continue', 'collect_category'}) or (
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name)
             and t.id in constants for t in n.targets))]
    clock = SimpleNamespace(now=0.0)

    class Diagnostics:
        def __init__(self, *_):
            self.started = clock.now

        def observe(self, *_args, **_kwargs):
            pass

        source = report = observe

    package = ModuleType('roomquest')
    for name in ['new_york_sources', 'boston_sources', 'raleigh_direct_sources']:
        setattr(package, name, SimpleNamespace(checkpoint_keys=lambda: ()))
    wasilla = ModuleType('roomquest.anchorage_batch20_wasilla')
    wasilla.KEY = 'wasilla-fixture'
    monkeypatch.setitem(__import__('sys').modules, 'roomquest', package)
    monkeypatch.setitem(__import__('sys').modules, 'roomquest.anchorage_batch20_wasilla', wasilla)
    env = dict(monotonic=lambda: clock.now, _Diagnostics=Diagnostics,
               PreviewError=RuntimeError, national_feed_worker=SimpleNamespace(handles=lambda s: False),
               _observe_incremental_completion=lambda *_: None, _wait_for_html_handoff=lambda *_: None,
               **{name: () for name in ['LINKED_DESCRIPTION_PROFILES', 'ATLANTIC_LIBRARY_CHECKPOINT_KEYS',
                  'ATLANTIC_NIGHTLIFE_CHECKPOINT_KEYS', 'ATLANTIC_STUDIO_CHECKPOINT_KEYS',
                  'ATLANTIC_CARDBOARD_CHECKPOINT_KEYS', 'ATLANTIC_LOCAL_VENUE_CHECKPOINT_KEYS']})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), env)

    def run(receipts, action='publish', category='ical', durations=None,
            collected=None, collect_seconds=0, start_seconds=0, finish_error=None):
        clock.now = start_seconds
        calls, collections = [], []
        remaining = list(receipts)
        times = iter(durations or [0] * len(receipts))

        def process(s, **_):
            collections.append(s)
            clock.now += collect_seconds
            return dict(collected if collected is not None else {'complete': 1, 'failed': 0, 'staged': 18})

        def rpc(path, args, **kwargs):
            calls.append((path, dict(args), kwargs))
            if path.endswith('claim_category'):
                return {'action': action, 'source_id': 1, 'source_key': 'fixture'}
            if path.endswith('publish_category'):
                if not remaining:
                    raise AssertionError('unexpected extra publication transaction')
                clock.now += next(times)
                receipt = remaining.pop(0)
                if isinstance(receipt, BaseException):
                    raise receipt
                return dict(receipt)
            if path.endswith('finish_category'):
                if finish_error:
                    raise finish_error
                return True
            raise AssertionError(path)

        env.update(supabase_rpc=rpc, _process_claimed_source=process)
        state = SimpleNamespace(calls=calls, collections=collections, remaining=remaining)
        try:
            state.result = env['collect_category'](category, 'one-ticket')
        except BaseException as error:
            state.error = error
        state.publications = [c for c in calls if c[0].endswith('publish_category')]
        state.finishes = [c for c in calls if c[0].endswith('finish_category')]
        return state

    return SimpleNamespace(run=run, env=env, clock=clock)


@pytest.mark.parametrize('action', ['collect', 'publish'])
def test_eighteen_events_finish_in_same_claim_with_separate_rpcs(worker, action):
    s = worker.run([page(), completed()], action=action, durations=[1.949, 2.325], collect_seconds=4.607)
    assert not hasattr(s, 'error')
    assert len(s.publications) == 2
    assert s.publications[0] == s.publications[1]
    assert len(s.collections) == (action == 'collect')
    assert len(s.finishes) == 1 and s.finishes[0][1]['p_outcome'] == 'complete'
    assert s.result['publication_page_count'] == 2
    assert s.result['publication_continuation']['outcome'] == 'completed'


def test_more_than_two_pages_drain_without_refetch(worker):
    s = worker.run([page(i*10, (i+1)*10) for i in range(4)] + [completed(40, 43)], action='collect')
    assert len(s.publications) == 5 and len(s.collections) == 1
    assert s.result['publication_page_count'] == 5
    assert len({tuple(c[1].items()) for c in s.publications}) == 1


def test_large_calendar_yields_at_fair_turn_bound(worker):
    limit = worker.env['MAX_ICAL_PUBLICATION_PAGES']
    s = worker.run([page(i*10, (i+1)*10) for i in range(limit+1)])
    assert len(s.publications) == limit and len(s.remaining) == 1
    assert s.finishes[0][1]['p_outcome'] == 'complete'


@pytest.mark.parametrize('outcome', ['busy', 'idle'])
def test_later_contention_stops_and_controls_finish(worker, outcome):
    s = worker.run([page(), {'outcome': outcome}, completed()])
    assert len(s.publications) == 2 and len(s.remaining) == 1
    assert s.finishes[0][1]['p_outcome'] == 'busy'


@pytest.mark.parametrize('changes', [
    {'seen': 0}, {'seen': True}, {'cursor_after': 0}, {'cursor_after': '10'},
    {'cursor_after': True}, {'cursor_before': None}, {'time_yielded': True},
    {'time_yielded': None}, {'more': False}, {'outcome': 'completed'},
])
def test_no_progress_invalid_progress_or_soft_yield_stops(worker, changes):
    s = worker.run([page(**changes), completed()])
    assert len(s.publications) == 1


def test_repeated_old_cursor_does_not_spin(worker):
    s = worker.run([page(), page(), completed()])
    assert len(s.publications) == 2 and len(s.remaining) == 1


def test_snapshot_replacement_does_not_drain_new_generation(worker):
    s = worker.run([page(), page(10, 20, snapshot_at='observation-B'), completed(20, 25)])
    assert len(s.publications) == 2 and len(s.remaining) == 1


@pytest.mark.parametrize('collect_seconds,publish_seconds,expected', [(39, 2, 1), (37, 3, 2), (38, 3, 1)])
def test_reserve_full_next_rpc_finish_and_response_budget(worker, collect_seconds, publish_seconds, expected):
    s = worker.run([page(), completed()], action='collect', collect_seconds=collect_seconds,
                   durations=[publish_seconds, 1])
    assert len(s.publications) == expected and len(s.finishes) == 1


def test_upfront_proof_pages_progress_even_if_no_public_renewals(worker):
    proof = {'outcome': 'continued', 'more': True, 'phase': 'upfront_renewal',
             'renewal_checked': 20, 'bulk_renewed': 0, 'seen': 0,
             'snapshot_at': 'observation-A', 'cursor_before': 0, 'cursor_after': 0}
    s = worker.run([proof, proof, page(), completed()], action='collect')
    assert len(s.publications) == 4 and s.result['publication_page_count'] == 4


@pytest.mark.parametrize('checked', [0, None, True, '20'])
def test_no_upfront_proof_progress_stops(worker, checked):
    s = worker.run([page(phase='upfront_renewal', renewal_checked=checked), completed()])
    assert len(s.publications) == 1


def test_bulk_renewal_receipts_can_advance_without_ordinary_cursor(worker):
    renewed = page(0, 0, seen=20, bulk_renewed=20)
    s = worker.run([renewed, renewed, completed()])
    assert len(s.publications) == 3


@pytest.mark.parametrize('fail_at', [0, 1, 3])
def test_any_page_exception_finishes_once_without_refetch(worker, fail_at):
    receipts = [page(i*10, (i+1)*10) for i in range(fail_at)] + [RuntimeError('rpc-failed')]
    s = worker.run(receipts, action='collect')
    assert str(s.error) == 'rpc-failed' and len(s.collections) == 1
    assert len(s.finishes) == 1 and s.finishes[0][1]['p_outcome'] == 'failed'


@pytest.mark.parametrize('result', [
    {'failed': 1}, {'complete': 1, 'failed': 0, 'fetch_pending': True},
    {'complete': 1, 'failed': 0, 'publication_required': False},
])
def test_failed_partial_or_already_completed_collection_does_not_publish(worker, result):
    s = worker.run([], action='collect', collected=result)
    assert not s.publications and len(s.finishes) == 1


def test_missing_collection_success_cannot_enable_drain(worker):
    s = worker.run([page(), completed()], action='collect', collected={'failed': 0})
    assert len(s.publications) == 1


def test_non_ical_retains_existing_one_extra_page(worker):
    s = worker.run([page(), page(10, 20), completed(20, 22)], category='wordpress')
    assert len(s.publications) == 2 and len(s.remaining) == 1


def test_finish_failure_does_not_attempt_finish_twice(worker):
    s = worker.run([page(), completed()], finish_error=RuntimeError('finish-failed'))
    assert str(s.error) == 'finish-failed' and len(s.finishes) == 1
