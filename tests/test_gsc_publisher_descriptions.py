from datetime import date
from bs4 import BeautifulSoup
from roomquest import hermitage_programs as museum
from roomquest.iowa_civicplus import enrich_greenbelt


def test_concert_description_is_scoped_to_the_matching_performer():
    page = BeautifulSoup('<p>Performances begin at 7pm and end later.</p>'
                         '<h4>Friday, December 18:</h4><h3>A Singer</h3>'
                         '<p>A <em>singer</em> and pianist.</p>'
                         '<h4>Friday, January 22:</h4><h3>Another Singer</h3>'
                         '<p>Another biography.</p>', 'html.parser')
    assert museum._concert(page, date(2026, 12, 18))[-1] == 'A singer and pianist.'


def test_civicplus_detail_requires_matching_title_and_start():
    url = 'https://www.greenbeltmd.gov/calendar.aspx?EID=2648'
    source = {'timezone': 'America/New_York', 'feed_url':
              'https://www.greenbeltmd.gov/common/modules/iCalendar/iCalendar.aspx?catID=32&feed=calendar'}
    base = {'id': '2648', 'title': 'Workshop', 'event_url': url, 'description': ''}
    rows = [{**base, 'starts_at': f'2026-12-{d}T22:00:00+00:00'} for d in ('18', '19')]
    def fetch(link, accept, **options):
        assert link == url and options['respect_robots']
        return ('<div itemscope itemtype="https://schema.org/Event"><span itemprop="name">'
                '<h2>Workshop</h2></span><time itemprop="startDate">2026-12-18T17:00:00</time>'
                '<div itemprop="description"><p>Build a birdhouse.</p></div></div>')
    enrich_greenbelt(rows, source, fetch, None)
    assert [r['description'] for r in rows] == ['Build a birdhouse.', '']
