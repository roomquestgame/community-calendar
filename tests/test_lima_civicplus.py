from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from roomquest.preview_worker import preview_source
from roomquest.registration_formats import source_key, probe
from roomquest.civicplus_subscription import LIMA_MAIN_FEED as URL

def feed(location, stamp='20261219T000000Z'):
    start = (datetime.now(timezone.utc) + timedelta(days=3)).strftime('%Y%m%dT180000Z')
    return '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:test','BEGIN:VEVENT','UID:stable','DTSTAMP:'+stamp,'DTSTART:'+start,'SUMMARY:Public meeting','LOCATION:'+location,'END:VEVENT','END:VCALENDAR',''])

def preview(raw, url=URL, key=None):
    with patch('roomquest.preview_worker.fetch_publisher',return_value=raw):
        return preview_source(dict(feed_url=url,source_key=key or source_key(url),kind='ical',platform_adapter='ical'))['p_events'][0]

@pytest.mark.parametrize('location,address',[
    ('<p>Council Chambers</p> - 50 Town Square  Lima OH 45801','50 Town Square, Lima, OH 45801'),
    ('<p data-pasted="true">Lima Civic Center &ndash; Exhibit Hall</p> - 7 Town Square  Lima OH 45801','7 Town Square, Lima, OH 45801'),
    ('<p>Winter Wonderfest</p> -   Lima OH 45801',''),
    (' -   Lima OH 45801',''),
    ('<p>Online Zoom</p> - 50 Town Square Lima OH 45801',''),
    ('<script>unreviewed</script> - 50 Town Square Lima OH 45801',''),
])
def test_actual_location_shapes(location,address):
    raw=feed(location);assert probe(URL,raw,'ical')
    a=preview(raw);b=preview(raw.replace('20261219T000000Z','20261220T000000Z'))
    assert a==b and a['id']=='stable' and a['venue_address']==address
    assert a['lat'] is None and a['lng'] is None

def test_wrong_source_does_not_normalize():
    raw=feed('<p>Council Chambers</p> - 50 Town Square Lima OH 45801')
    assert preview(raw,key='wrong')['venue_address']==''
    assert preview(raw,url=URL.replace('catID=14','catID=32'))['venue_address']==''
