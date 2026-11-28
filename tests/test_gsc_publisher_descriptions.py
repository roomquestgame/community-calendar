from datetime import date
from bs4 import BeautifulSoup
from roomquest import hermitage_programs as museum
from roomquest.iowa_civicplus import enrich_missing_descriptions


def test_concert_description_is_scoped_to_the_matching_performer():
    page = BeautifulSoup('<p>Performances begin at 7pm and end later.</p>'
                         '<h4>Friday, December 18:</h4><h3>A Singer</h3>'
                         '<p>A <em>singer</em> and pianist.</p>'
                         '<h4>Friday, January 22:</h4><h3>Another Singer</h3>'
                         '<p>Another biography.</p>', 'html.parser')
    assert museum._concert(page, date(2026, 12, 18))[-1] == 'A singer and pianist.'


def test_civicplus_detail_requires_matching_title_and_start():
    url = 'https://calendar.example.org/calendar.aspx?EID=2648'
    source = {'timezone': None, 'feed_url':
              'https://calendar.example.org/common/modules/iCalendar/iCalendar.aspx?catID=32&feed=calendar'}
    base = {'id': '2648', 'title': 'Workshop', 'timezone': 'America/New_York', 'event_url': url, 'description': ''}
    rows = [{**base, 'starts_at': f'2026-12-{d}T22:00:00+00:00'} for d in ('18', '19')]
    def fetch(link, accept, **options):
        assert link == url and options['respect_robots']
        assert options['allowed_hosts'] == ('calendar.example.org',)
        return ('<div itemscope itemtype="https://schema.org/Event"><span itemprop="name">'
                '<h2>Workshop</h2></span><time itemprop="startDate">2026-12-18T17:00:00</time>'
                '<div itemprop="description"><p>Build a birdhouse.</p></div></div>')
    enrich_missing_descriptions(rows, source, fetch, None)
    assert [r['description'] for r in rows] == ['Build a birdhouse.', '']


def test_optional_detail_failure_preserves_primary_rows_and_existing_copy():
    from roomquest.preview_worker import PreviewError
    source = {'feed_url': 'https://calendar.example.org/common/modules/iCalendar/iCalendar.aspx?catID=3'}
    first = {'id': '123', 'description': 'Publisher feed copy'}
    second = {'id': '124', 'title': 'Workshop', 'starts_at': '2026-12-18T22:00:00+00:00',
              'event_url': 'https://calendar.example.org/calendar.aspx?EID=124'}
    rows = [first.copy(), second.copy()]

    def unavailable(url, accept, **opts):
        assert url == second['event_url']
        raise PreviewError('publisher_http_503')

    enrich_missing_descriptions(rows, source, unavailable, None)
    assert rows == [first, second]


def test_slow_calendar_progresses_across_runs_and_rechecks_permission(monkeypatch):
    from roomquest import iowa_civicplus as cp, preview_worker
    memo = {}
    def cache(feed, entries=None):
        if entries is not None:
            memo.update(entries)
        return dict(memo)
    monkeypatch.setattr(cp, '_detail_cache', cache)
    monkeypatch.setattr(preview_worker, 'robots_allowed', lambda *args, **kw: True)
    feed = 'https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=32'
    source = {'feed_url': feed, 'timezone': None}
    def records():
        return [dict(id=str(i), title='Class', starts_at='2026-12-18T22:00:00+00:00',
                     timezone='America/New_York', event_url=f'https://city.example.org/calendar.aspx?EID={i}')
                for i in (1, 2)]
    fetched = []
    def fetch(url, accept, **opts):
        fetched.append(url)
        if len(fetched) == 2:
            raise preview_worker.PreviewError('publisher_pacing_deferred')
        return ('<div itemscope itemtype="https://schema.org/Event"><span itemprop="name"><h2>Class</h2></span>'
                '<time itemprop="startDate">2026-12-18T17:00:00</time>'
                '<div itemprop="description">Publisher description.</div></div>')
    first = records()
    cp.enrich_missing_descriptions(first, source, fetch, None)
    assert [r.get('description') for r in first] == ['Publisher description.', None]
    second = records()
    cp.enrich_missing_descriptions(second, source, fetch, None)
    assert [r.get('description') for r in second] == ['Publisher description.'] * 2
    assert [u[-1] for u in fetched] == ['1', '2', '2']
    monkeypatch.setattr(preview_worker, 'robots_allowed', lambda *args, **kw: False)
    denied = records()
    cp.enrich_missing_descriptions(denied, source, fetch, None)
    assert all(not r.get('description') for r in denied)


def test_matched_detail_expands_teaser_and_preserves_primary_on_empty_detail():
    from roomquest.iowa_civicplus import _apply_detail
    url = 'https://city.example.org/calendar.aspx?EID=81'
    row = {'description': 'For children under five. ' + url}
    _apply_detail(row, url, '')
    assert row['description'].endswith(url)
    _apply_detail(row, url, 'Join us for songs, books and interactive activities.')
    assert row['description'] == 'For children under five.\n\nJoin us for songs, books and interactive activities.'

def test_audited_calendar_saves_progress_before_paced_retry(monkeypatch):
    import pytest
    from roomquest import iowa_civicplus as cp, preview_worker
    memo = {}
    monkeypatch.setattr(cp, '_detail_cache', lambda feed, entries=None:
                        dict(memo) if entries is None else memo.update(entries))
    monkeypatch.setattr(preview_worker, 'robots_allowed', lambda *args, **kwargs: True)
    source = dict(source_key=next(iter(cp.PACED_DETAIL_SOURCES)),
                  feed_url='https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=3')
    def records():
        return [dict(id=str(i), title='Story Hour', starts_at='2026-12-18T17:00:00+00:00',
                     event_url=f'https://city.example.org/calendar.aspx?EID={i}') for i in (1, 2, 3)]
    calls = []
    def fetch(url, accept, **options):
        calls.append(url[-1])
        if url.endswith('1'):
            raise preview_worker.PreviewError('publisher_http_404')
        if len(calls) == 3:
            raise preview_worker.PreviewError('publisher_pacing_deferred')
        return ('<div itemscope itemtype="https://schema.org/Event"><span itemprop="name">'
                '<h2>Story Hour</h2></span><time itemprop="startDate">2026-12-18T17:00:00Z</time>'
                '<div itemprop="description">Read a story with the author.</div></div>')
    with pytest.raises(preview_worker.PreviewError, match='publisher_pacing_deferred'):
        cp.enrich_missing_descriptions(records(), source, fetch, None)
    rows = records()
    cp.enrich_missing_descriptions(rows, source, fetch, None)
    assert calls == ['1', '2', '3', '3']
    assert [r.get('description') for r in rows] == [None, 'Read a story with the author.', 'Read a story with the author.']


def test_audited_network_failure_leaves_last_snapshot_in_place(monkeypatch):
    import pytest
    from roomquest import iowa_civicplus as cp, preview_worker
    source = dict(source_key=next(iter(cp.PACED_DETAIL_SOURCES)),
                  feed_url='https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=3')
    row = dict(id='1', title='Story Hour', starts_at='2026-12-18T17:00:00+00:00',
               event_url='https://city.example.org/calendar.aspx?EID=1')
    def unavailable(*args, **kwargs):
        raise preview_worker.PreviewError('publisher_http_503')
    monkeypatch.setattr(cp, '_detail_cache', lambda *args: {})
    with pytest.raises(preview_worker.PreviewError, match='publisher_http_503'):
        cp.enrich_missing_descriptions([row], source, unavailable, None)
