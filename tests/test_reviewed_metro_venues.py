from copy import deepcopy
from hashlib import md5

import pytest

from roomquest.reviewed_metro_venues import MERCED, PROFILES, TRAHC, complete_address


def source(url):
    return {'feed_url': url, 'source_key': 'municipal_' + md5(('feed_registration:' + url).encode()).hexdigest()[:24]}


@pytest.mark.parametrize('url,venue,profile', [(u, v, p) for u, vs in PROFILES.items() for v, p in vs.items()])
def test_exact_completion_preserves_event_identity_and_is_idempotent(url, venue, profile):
    partial, full, city = profile
    row = dict(id='stable-id', title='Concert', starts_at='2027-01-24T20:00:00Z',
               venue_name=venue, venue_address=partial, venue_city=None, lat=None, lng=None)
    before = deepcopy(row)
    complete_address(row, source(url))
    assert row == {**before, 'venue_address': full, 'venue_city': city}
    once = deepcopy(row)
    complete_address(row, source(url))
    assert row == once


@pytest.mark.parametrize('change', [
    {'venue_name': 'Merced Theatre Annex'}, {'venue_name': 'Italo Lodge Annex'},
    {'venue_address': '100 Different Street, Merced, CA'},
    {'venue_city': 'Fresno'}, {'lat': 0}, {'lng': 0},
])
def test_conflicting_or_unknown_venue_is_unchanged(change):
    row = {'venue_name': 'Merced Theatre', 'venue_address': 'Merced Theatre, Merced, CA', **change}
    before = deepcopy(row)
    complete_address(row, source(MERCED))
    assert row == before


@pytest.mark.parametrize('src', [source(TRAHC), source(MERCED + '?other=1'),
                               {'feed_url': MERCED, 'source_key': 'unrelated'}])
def test_source_scope(src):
    row = {'venue_name': 'Merced Theatre', 'venue_address': ''}
    before = deepcopy(row)
    complete_address(row, src)
    assert row == before
