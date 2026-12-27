from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock

import pytest

from roomquest import eventon


def test_eventon_preserves_occurrence_times_and_maps_reedy_creek():
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0)
    end = start + timedelta(hours=3)
    html = f'''<div class="eventon_list_event" data-event_id="117532" data-time="1-2">
        <meta itemprop="eventStatus" content="https://schema.org/EventScheduled">
        <link itemprop="url" href="{eventon.CALENDAR}invasive-plant-removal-at-reedy-creek/">
        <meta itemprop="startDate" content="{start.isoformat()}">
        <meta itemprop="endDate" content="{end.isoformat()}">
        <span class="evcal_event_title">Invasive Plant Removal at Reedy Creek</span>
        </div>'''
    payload = json.dumps({'cals': {eventon.CALENDAR_ID: {'json': [{}], 'html': html}}})
    [row] = eventon.parse(payload)
    assert row['starts_at'] == start.isoformat()
    assert row['venue_address'] == eventon.REEDY_CREEK
    assert row['id'].startswith('117532:')


def test_generic_eventon_contract_and_collection_use_one_same_host_calendar():
    listing = 'https://nature.example.org/events-calendar/'
    calendar_id = 'evcal_calendar_696'
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    end = start + timedelta(hours=2)
    page = f'''<div id="evo_global_data" data-d='{{"calendars":[]}}'></div>
      <div id="{calendar_id}"><div class="evo_cal_data" data-sc='{{"fixed_month":"12"}}'></div></div>
      <script>var evo_general_params = {{"ajaxurl":"https://nature.example.org/wp-admin/admin-ajax.php","evo_ajax_url":"/?evo-ajax=%%endpoint%%","n":"49da3beaec"}};</script>'''
    occurrence = f'''<div class="eventon_list_event" data-event_id="88" data-time="1-2">
      <meta itemprop="eventStatus" content="https://schema.org/EventScheduled">
      <link itemprop="url" href="https://nature.example.org/program/winter-walk/">
      <meta itemprop="startDate" content="{start.isoformat()}">
      <meta itemprop="endDate" content="{end.isoformat()}">
      <span class="evcal_event_title">Winter Walk</span>
      <span itemprop="location"><span itemprop="name">Nature Center</span></span>
      <span itemprop="streetAddress">100 Forest Road, Example, MD 20000</span></div>'''
    payload = json.dumps({'cals': {calendar_id: {'json': [{}], 'html': occurrence}}})
    fetch = Mock(side_effect=[page, payload])
    source = {'source_key': 'municipal_test', 'feed_url': listing,
              'kind': 'json', 'platform_adapter': 'eventon'}
    [row] = eventon.collect(source, fetch)
    assert row['title'] == 'Winter Walk'
    assert row['event_url'] == 'https://nature.example.org/program/winter-walk/'
    fetch.assert_any_call('https://nature.example.org/?evo-ajax=eventon_init_load',
                          'application/json', calendar_form=eventon.contract(listing, page)['form'])
def test_eventon_nonce_failure_is_a_precise_provider_condition():
    with pytest.raises(ValueError, match='eventon_nonce_unavailable'):
        eventon.parse(json.dumps({'status': 'bad', 'msg': 'Nonce validation failed'}))



STATIC_URL = 'https://choir.example.org/event-calendar/'


def static_card(identity=70, *, title='Spring concert', status='EventScheduled',
                venue='Gowerton School', street='Cecil Rd, Gowerton, Swansea SA4 3DL',
                date_only=False, link=None, attendance=None, conflicting_epoch=False):
    start = (datetime.now(timezone.utc) + timedelta(days=4)).replace(microsecond=0)
    end = start + timedelta(hours=2)
    # Match the older EventON formatting observed in published lists, including
    # single-digit months/days and timezone hours.
    def old_format(value):
        return f'{value.year}-{value.month}-{value.day}T{value:%H:%M:%S}+0:00'
    start_text, end_text = (f'{start.year}-{start.month}-{start.day}',
                            f'{end.year}-{end.month}-{end.day}') if date_only else (
                            old_format(start), old_format(end))
    epochs = f'{int(start.timestamp()) + int(conflicting_epoch)}-{int(end.timestamp())}'
    mode = f'<meta itemprop="eventAttendanceMode" content="https://schema.org/{attendance}">' if attendance else ''
    return f'''<div class="eventon_list_event" data-event_id="{identity}" data-time="{epochs}">
      <meta itemprop="eventStatus" content="https://schema.org/{status}">
      {mode}<link itemprop="url" href="{link or f'https://choir.example.org/events/{identity}/'}">
      <meta itemprop="startDate" content="{start_text}">
      <meta itemprop="endDate" content="{end_text}">
      <span class="evcal_event_title">{title}</span>
      <span itemprop="location" itemtype="https://schema.org/Place"><span itemprop="name">{venue}</span>
      <span itemprop="streetAddress">{street}</span></span></div>'''


def static_list(*cards, tail=''):
    return f'''<div id="evcal_calendar_458" class="list_cal ajde_evcal_calendar sev cev color">
       <div class="sep_month_events">{''.join(cards)}</div>
       <div class="sep_month_events"><div class="eventon_list_event no_events">No events</div></div>
       {tail}</div>'''


def test_rendered_eventon_list_uses_same_adapter_without_an_ajax_request():
    from roomquest import provider_registration
    page = static_list(static_card(), static_card(71, date_only=True),
                       static_card(72, status='EventCancelled'),
                       static_card(73, attendance='OnlineEventAttendanceMode'),
                       static_card(74, title='Schools concert', venue='Brangwyn Hall',
                                   street='Guildhall Rd S, Swansea SA1 4PE'))
    assert provider_registration.family(STATIC_URL, page) == 'eventon'
    fetch = Mock(side_effect=AssertionError('registration must reuse fetched page'))
    rows = provider_registration.collect(STATIC_URL, 'eventon', fetch, deadline=100,
                                         body=page, registration_probe=True)
    fetch.assert_not_called()
    assert [r['title'] for r in rows] == ['Spring concert', 'Schools concert']
    assert rows[0]['venue_name'] == 'Gowerton School'
    assert rows[0]['venue_address'] == 'Cecil Rd, Gowerton, Swansea SA4 3DL'
    assert rows[0]['event_url'] == 'https://choir.example.org/events/70/'
    assert rows[0]['id'].startswith('70:')
    assert not rows[0].get('venue_city')
    assert rows[0].get('lat') is None and rows[0].get('lng') is None
    fetch = Mock(return_value=page)
    assert provider_registration.collect(STATIC_URL, 'eventon', fetch, deadline=100) == rows
    fetch.assert_called_once_with(STATIC_URL, 'text/html,application/xhtml+xml')


@pytest.mark.parametrize('page', [
    static_list(static_card(), tail='<button>Load more events</button>'),
    static_list(static_card(), static_card()),
    static_list(static_card()).replace('list_cal ', ''),
    static_list(static_card()).replace('data-time=', 'data-other='),
    static_list(static_card()).replace('sep_month_events', 'other'),
    static_list(),
    static_list(static_card()) + '<div id="evcal_calendar_459"></div>',
])
def test_static_eventon_rejects_incomplete_or_ambiguous_lists(page):
    assert not eventon.supports_listing(STATIC_URL, page)
    fetch = Mock(return_value=page)
    with pytest.raises(ValueError):
        eventon.collect({'feed_url': STATIC_URL, 'platform_adapter': 'eventon', 'kind': 'json'}, fetch)
    fetch.assert_called_once()


@pytest.mark.parametrize('card', [static_card(link='https://other.example.org/event/70/'),
                                static_card(conflicting_epoch=True)])
def test_static_eventon_rejects_cross_host_or_conflicting_occurrence(card):
    page = static_list(card)
    with pytest.raises(ValueError, match='invalid_eventon_occurrence'):
        eventon.collect({'feed_url': STATIC_URL, 'platform_adapter': 'eventon', 'kind': 'json'},
                        Mock(side_effect=AssertionError('no secondary requests')), body=page)


def test_static_eventon_preserves_only_its_own_postal_address():
    item = static_card(street='125 Example Road').replace(
        '<span itemprop="streetAddress">125 Example Road</span>',
        '<span itemprop="streetAddress">125 Example Road</span>'
        '<span itemprop="addressLocality">Swansea</span>'
        '<meta itemprop="postalCode" content="SA1 4PE">'
        '<meta itemprop="addressCountry" content="GB">')
    item = item.replace('<span itemprop="location"', '<span itemprop="organizer">'
                        '<span itemprop="streetAddress">123 Incorrect Road</span></span>'
                        '<span itemprop="location"')
    unrelated = static_card(75).replace('itemprop="location"', 'itemprop="organizer"')
    page = static_list(item, unrelated)
    fetch = Mock(side_effect=AssertionError('no secondary requests'))
    [row] = eventon.collect({'feed_url': STATIC_URL, 'platform_adapter': 'eventon', 'kind': 'json'},
                            fetch, body=page)
    assert row['venue_address'] == '125 Example Road, Swansea, SA1 4PE, GB'
    assert row['venue_city'] == 'Swansea'
    fetch.assert_not_called()


def test_rendered_eventon_registration_and_recurring_preview_share_transport(monkeypatch):
    from roomquest import feed_registration, preview_worker
    from roomquest.registration_formats import source_key
    page = static_list(static_card())
    requests, receipts = [], []

    def fetch(target, accept, **kwargs):
        assert target == STATIC_URL
        assert kwargs.get('respect_robots') and kwargs.get('deadline_at')
        requests.append(target)
        return page

    def rpc(method, args, **kwargs):
        if method.endswith('claim_registration'):
            return {'url': STATIC_URL}
        receipts.append(args)
        return True

    monkeypatch.setattr(feed_registration, 'fetch_publisher', fetch)
    monkeypatch.setattr(feed_registration, 'supabase_rpc', rpc)
    assert feed_registration.register('test')['outcome'] == 'verified'
    assert receipts[0]['p_endpoint'] == STATIC_URL and receipts[0]['p_type'] == 'eventon'
    assert requests == [STATIC_URL]
    source = {'feed_url': STATIC_URL, 'source_key': source_key(STATIC_URL),
              'platform_adapter': 'eventon', 'kind': 'json'}
    monkeypatch.setattr(preview_worker, 'fetch_publisher', fetch)
    monkeypatch.setattr(preview_worker, 'supabase_rpc', rpc)
    preview = preview_worker.preview_source(source)
    assert preview['p_future_count'] == 1
    assert preview['p_events'][0]['venue_address'] == 'Cecil Rd, Gowerton, Swansea SA4 3DL'
    assert requests == [STATIC_URL, STATIC_URL]
