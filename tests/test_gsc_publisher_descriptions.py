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
    second = {'id': '124', 'event_url': 'https://calendar.example.org/calendar.aspx?EID=124'}
    rows = [first.copy(), second.copy()]

    def unavailable(url, accept, **opts):
        assert url == second['event_url']
        raise PreviewError('publisher_http_503')

    enrich_missing_descriptions(rows, source, unavailable, None)
    assert rows == [first, second]
