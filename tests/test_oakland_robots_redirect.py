"""Exact Oakland County robots redirect; all other redirect shapes stay blocked."""
from urllib.request import Request

import pytest

from roomquest import preview_worker as worker

HOST = 'www.oaklandcountymi.gov'
ORIGIN = 'https://www.oaklandcountymi.gov/robots.txt'
DESTINATION = 'https://www.oaklandcountymi.gov/robots.www.oaklandcountymi.gov.txt'
USER_AGENT = 'RoomQuestCommunityCalendar/0.1 (community-event research)'


@pytest.mark.parametrize('code', [301, 302, 307, 308])
def test_oakland_exact_get_redirect_revalidates_dns_and_forwards_no_credentials(monkeypatch, code):
    checked = []
    monkeypatch.setattr(worker, 'validate_public_dns', checked.append)
    original = Request(ORIGIN, headers={'Authorization': 'fixture', 'Cookie': 'fixture'})
    handler = worker.ReviewedRobotsRedirects()
    redirected = handler.redirect_request(original, None, code, '', {}, DESTINATION)
    assert checked == [HOST]
    assert redirected.full_url == DESTINATION
    assert redirected.get_method() == 'GET'
    assert redirected.get_header('User-agent') == USER_AGENT
    assert redirected.get_header('Authorization') is None
    assert redirected.get_header('Cookie') is None
    with pytest.raises(worker.PreviewError, match='^redirect_blocked$'):
        handler.redirect_request(redirected, None, code, '', {}, DESTINATION)


@pytest.mark.parametrize('origin,destination,code,method', [
    ('https://oaklandcountymi.gov/robots.txt', DESTINATION, 301, 'GET'),
    ('https://www.oakgov.com/robots.txt', DESTINATION, 301, 'GET'),
    ('https://www.oaklandcountymi.gov/community/oakland-county-parks/parks-trails', DESTINATION, 301, 'GET'),
    (ORIGIN, 'https://www.oaklandcountymi.gov/robots.other.txt', 301, 'GET'),
    (ORIGIN, 'https://oakgovprod.enqbator.com/robots.www.oaklandcountymi.gov.txt', 301, 'GET'),
    (ORIGIN, 'http://www.oaklandcountymi.gov/robots.www.oaklandcountymi.gov.txt', 301, 'GET'),
    (ORIGIN, DESTINATION + '?x=1', 301, 'GET'),
    (ORIGIN, DESTINATION, 303, 'GET'),
    (ORIGIN, DESTINATION, 301, 'POST'),
])
def test_oakland_unreviewed_redirect_shape_remains_blocked(origin, destination, code, method):
    with pytest.raises(worker.PreviewError, match='^redirect_blocked$'):
        worker.ReviewedRobotsRedirects().redirect_request(
            Request(origin, method=method), None, code, '', {}, destination)
