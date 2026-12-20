import json
from datetime import datetime, timedelta, timezone

import pytest

from roomquest.calendar_subscription import is_calendar_subscription_url
from roomquest.feed_registration import classify
from roomquest.livewhale_subscription import is_subscription, subscription
from roomquest.registration_formats import probe, source_key


def page(host='calendar.example.edu', path='/', args=None, **changes):
    config = {'host': host, 'request': path, 'liveurl_dir': '/live',
              'has_events_calendar': 'true', 'calendar': {'preload_data': {}},
              'calendar_widget_args': args or {'default_view': 'month'}}
    config.update(changes)
    return ('<html><script>var livewhale=' + json.dumps(config) + ';</script>'
            '<div id="lw_cal"></div>'
            '<script type="text/template" id="lw_cal_subscription_menu_template"></script></html>')


@pytest.mark.parametrize('host,path', [('calendar.example.edu', '/'),
                                    ('another.example.org', '/events/calendar/')])
def test_shared_bootstrap_keeps_declared_exclusions(host, path):
    url = 'https://' + host + path
    body = page(host, path, {'exclude_tag': ['non-public', 'blackout'],
                            'exclude_group': 'Tutoring Schedule'})
    expected = ('https://' + host + '/live/ical/events/exclude_group/Tutoring%20Schedule'
                '/exclude_tag/non-public%7Cblackout')
    assert subscription(url, body) == expected
    assert classify(url, body)['p_endpoint'] == expected
    assert is_calendar_subscription_url(expected)


@pytest.mark.parametrize('changes', [
    {'host': 'foreign.example'}, {'request': '/department/'},
    {'liveurl_dir': '//foreign.example/live'}, {'has_events_calendar': False},
    {'calendar': {}}, {'calendar_widget_args': {'unknown_filter': 'private'}},
    {'calendar_widget_args': {'exclude_tag': []}},
    {'calendar_widget_args': {'group': 'one/two'}},
    {'calendar_widget_args': {'exclude_tag': ['private|public']}},
])
def test_ambiguous_or_unrepresented_scope_stays_held(changes):
    assert subscription('https://calendar.example.edu/', page(**changes)) is None


@pytest.mark.parametrize('suffix', ['?group=Music', '#!group/Music'])
def test_interactive_filters_never_widen(suffix):
    assert subscription('https://calendar.example.edu/' + suffix, page()) is None


def test_duplicate_or_copied_bootstraps_are_not_sources():
    body = page()
    assert subscription('https://calendar.example.edu/', body + body) is None
    assert subscription('https://calendar.example.edu/', body.replace('id="lw_cal"', 'id="article"')) is None


@pytest.mark.parametrize('path', [
    '/live/ical/events/id/123', '/live/ical/events/token/secret',
    '/live/ical/events/group/A/group/B', '/live/ical/events/group/%252f',
    '/live/ical/events/group/', '/live/ical/events?token=x',
])
def test_unrecognized_export_operations_rejected(path):
    assert not is_subscription('https://calendar.example.edu' + path)
    assert not is_calendar_subscription_url('https://calendar.example.edu' + path)


def test_normal_probe_worker_and_stable_repeat(monkeypatch):
    from roomquest import preview_worker
    url = subscription('https://calendar.example.edu/', page())
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    body = '\r\n'.join([
        'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Example//EN',
        'BEGIN:VEVENT', 'UID:program-123@example.edu', 'SUMMARY:Public concert',
        'DTSTART:' + start.strftime('%Y%m%dT%H%M%SZ'),
        'DTEND:' + (start + timedelta(hours=1)).strftime('%Y%m%dT%H%M%SZ'),
        'LOCATION:100 Main St.\\, Example City\\, TX 76901',
        'URL:https://calendar.example.edu/live/events/123-public-concert',
        'END:VEVENT', 'END:VCALENDAR',
    ])
    assert probe(url, body, 'ical')
    monkeypatch.setattr(preview_worker, 'fetch_publisher', lambda *a, **k: body)
    source = {'feed_url': url, 'source_key': source_key(url), 'kind': 'ical',
              'platform_adapter': 'ical', 'calendar_subscription_version': 1}
    first = preview_worker.preview_source(source)['p_events']
    assert len(first) == 1
    assert first[0]['venue_address'] == '100 Main St., Example City, TX 76901'
    assert preview_worker.preview_source(source)['p_events'] == first
