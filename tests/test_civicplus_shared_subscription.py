from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from roomquest.civicplus_subscription import subscription, subscription_page
from roomquest.feed_registration import register
from roomquest.ical_venue_address import civicplus_location_block
from roomquest.registration_formats import source_key
from roomquest.preview_worker import preview_source, PreviewError


def page(category='25'):
    return ('<input type="checkbox" name="chkCalendarID" checked value="' + category + '">'
            '<a id="content_lnkiCal" href="/iCalendar.aspx">Subscribe to iCalendar</a>')


def exports(category='25'):
    return '<a href="/common/modules/iCalendar/iCalendar.aspx?catID=' + category + '&amp;feed=calendar">Library</a>'


@pytest.mark.parametrize('host,category', [('city.example.org', '25'), ('town.example.net', '78')])
def test_shared_discovery_uses_actual_selected_category_link(host, category):
    url = f'https://{host}/calendar.aspx?CID={category}'
    fetch = Mock(return_value=exports('14') + exports(category))
    result = subscription(url, page(category), fetch)
    assert result == f'https://{host}/common/modules/iCalendar/iCalendar.aspx?catID={category}&feed=calendar'
    fetch.assert_called_once_with(f'https://{host}/iCalendar.aspx', 'text/html')


@pytest.mark.parametrize('suffix', ['', '?CID=25&CID=26', '?CID=25,26', '?CID=25&start=2027-01-01', '?CID=25#category', '?EID=25'])
def test_unknown_or_multiple_scope_never_broadened(suffix):
    fetch = Mock()
    assert subscription('https://city.example.org/calendar.aspx' + suffix, page(), fetch) is None
    fetch.assert_not_called()


def test_mismatched_selected_category_and_foreign_subscription_page_held():
    url = 'https://city.example.org/calendar.aspx?CID=25'
    assert subscription_page(url, page('26')) is None
    assert subscription_page(url, page() + '<input name="chkCalendarID" checked value="14">') is None
    assert subscription_page(url, page().replace('/iCalendar.aspx', 'https://other.example/iCalendar.aspx')) is None


@pytest.mark.parametrize('markup', [exports('14'), exports().replace('feed=calendar', 'feed=calendar&token=abc'), exports().replace('/common/', 'https://other.example/common/')])
def test_export_must_match_category_host_and_public_operation(markup):
    assert subscription('https://city.example.org/calendar.aspx?CID=25', page(), lambda *a: markup) is None


def test_normal_registration_discovers_child_and_keeps_transport_policy():
    url = 'https://city.example.org/calendar.aspx?CID=25'
    with patch('roomquest.feed_registration.supabase_rpc', side_effect=[{'url': url}, True]) as rpc, \
         patch('roomquest.feed_registration.fetch_publisher', side_effect=[page(), exports()]) as fetch:
        assert register('ticket') == {'outcome': 'discovered'}
    result = rpc.call_args.args[1]
    assert result['p_type'] == 'ical' and result['p_endpoint'].endswith('?catID=25&feed=calendar')
    assert all(c.kwargs['respect_robots'] for c in fetch.call_args_list)
    assert fetch.call_count == 2


def test_subscription_page_denial_is_not_retried_or_bypassed():
    with patch('roomquest.feed_registration.supabase_rpc', side_effect=[{'url': 'https://city.example.org/calendar.aspx?CID=25'}, True]) as rpc, \
         patch('roomquest.feed_registration.fetch_publisher', side_effect=[page(), PreviewError('robots_denied')]) as fetch:
        assert register('ticket') == {'outcome': 'disabled'}
    assert rpc.call_args.args[1]['p_reason'] == 'robots_denied'
    assert fetch.call_count == 2


LOCATION = '<p>@ Public Library</p><p><img src="/image/123" alt="Not an address" style="width:250px"></p> - 110 SW 4th Street  Lawton OK 73501'


def test_html_location_retains_published_address_before_display_truncation():
    assert civicplus_location_block(LOCATION) == ('Public Library', '110 SW 4th Street, Lawton, OK 73501', 'Lawton')


@pytest.mark.parametrize('raw', [
    LOCATION.replace('Lawton OK 73501', 'Lawton'),
    LOCATION.replace('Public Library', 'Online program'),
    LOCATION.replace('Public Library', 'Library - 50 Main St'),
    LOCATION + ' or 15 Main Street  Lawton OK 73501',
    LOCATION.replace('<img ', '<script '),
    '<p>@ Library</p><img alt="110 SW 4th Street Lawton OK 73501">',
])
def test_incomplete_ambiguous_or_inert_only_locations_remain_held(raw):
    assert civicplus_location_block(raw) is None


def test_worker_addresses_are_stable_and_source_scoped():
    start = (datetime.now(timezone.utc) + timedelta(days=3)).strftime('%Y%m%dT%H%M%SZ')
    body = '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', 'BEGIN:VEVENT', 'UID:123',
                         'SUMMARY:Storytime', 'DTSTART:' + start, 'LOCATION:' + LOCATION,
                         'END:VEVENT', 'END:VCALENDAR'])
    url = 'https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=25&feed=calendar'
    source = {'source_key': source_key(url), 'feed_url': url, 'kind': 'ical', 'platform_adapter': 'ical', 'calendar_subscription_version': 1}
    with patch('roomquest.preview_worker.fetch_publisher', return_value=body):
        first = preview_source(source)['p_events']
        assert preview_source(source)['p_events'] == first
        other = 'https://city.example.org/unrelated.ics'
        ordinary = preview_source({**source, 'feed_url': other, 'source_key': source_key(other)})['p_events']
    assert first[0]['venue_address'] == '110 SW 4th Street, Lawton, OK 73501'
    assert first[0]['lat'] is None and first[0]['lng'] is None
    assert first[0]['id'] == '123'
    assert ordinary[0]['venue_address'] == ''
