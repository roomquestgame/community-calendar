"""Opt-in request accounting for evergreen workers; legacy transports unchanged."""
from contextlib import contextmanager
from contextvars import ContextVar

_admission = ContextVar('activity_request_admission', default=None)


@contextmanager
def admitted_requests(reserve):
    state = {'reserve': reserve, 'primary': 0, 'redirects': 0, 'robots': None}
    token = _admission.set(state)
    try:
        yield state
    finally:
        _admission.reset(token)


def before_request(url, *, auxiliary=False, redirect=False):
    state = _admission.get()
    if state is None:
        return
    if redirect:
        state['redirects'] += 1
        if state['redirects'] > 3:
            raise ValueError('activity_redirect_limit')
    kind = 'auxiliary' if auxiliary or redirect else 'page'
    result = state['reserve'](kind, url)
    if not isinstance(result, dict) or result.get('status') != 'reserved':
        raise ValueError('activity_request_not_admitted')
    if kind == 'page':
        state['primary'] += 1


def robots_observed(host, status, raw):
    """Record a completed robots.txt response for the evergreen daily cache.

    Only ordinary policies are recorded (200 with parsed rules, 404/410 with no
    rules). Denials, unavailable responses and soft-404 shells are never passed
    here, so they can never be persisted as permission.
    """
    state = _admission.get()
    if state is None or status not in (200, 404, 410) or type(raw) is not bytes:
        return
    if (status != 200 and raw) or len(raw) > 128_000:
        return
    state['robots'] = {'host': host, 'status': status, 'raw': raw}
