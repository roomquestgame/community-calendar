import json
from datetime import date, timedelta

from scrapers.simpleview import SimpleviewScraper


def test_old_rss_timestamp_does_not_expire_an_ongoing_exhibition(monkeypatch):
    base = 'https://example.org'
    detail = base + '/event/exhibition/12/'
    rss = f'''<rss version="2.0"><channel><item><link>{detail}</link>
        <pubDate>Fri, 02 Jan 2004 23:59:59 -0500</pubDate></item></channel></rss>'''
    today = date.today()
    start = today - timedelta(days=7)
    end = today + timedelta(days=7)
    event = {'@context': 'https://schema.org', '@type': 'Event', 'name': 'Exhibition',
             'startDate': start.isoformat(), 'endDate': end.isoformat(), 'url': detail}
    scraper = SimpleviewScraper(base, 'Tourism')
    monkeypatch.setattr(scraper, '_fetch', lambda url: rss if url.endswith('/rss/') else
                        f'<script type="application/ld+json">{json.dumps(event)}</script>')

    items = scraper._discover_items()
    assert [item['url'] for item in items] == [detail]
    row = scraper._parse_detail(items[0])
    assert (row['dtstart'], row['dtend']) == (start, end + timedelta(days=1))

    event['endDate'] = (today - timedelta(days=3)).isoformat()
    assert scraper._parse_detail(items[0]) is None
