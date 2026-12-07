from datetime import datetime,timedelta,timezone
import pytest
from icalendar import Event,Calendar
from roomquest.ical_attendance import explicit_libcal_remote
from roomquest.preview_worker import parse_ics_preview

def event():
    e=Event();e.add('uid','LibCal-123-456');e.add('summary','Virtual Author Talk with Example Author')
    e.add('dtstart',datetime.now(timezone.utc)+timedelta(days=2))
    e.add('url','https://example.libcal.com/event/456')
    e.add('categories',['Authors, Books, and Writing','Virtual Author Talks'])
    e.add('description','Presented by Library Speakers Consortium. Register at https://libraryc.org/examplelibrary/123456')
    return e

def test_publisher_category_and_session_link_reach_ordinary_ics_writer():
    c=Calendar();c.add_component(event())
    row,=parse_ics_preview(c.to_ical().decode())
    assert row['attendance_mode']=='online'
    assert row['lat'] is None and row['lng'] is None
    assert not row['venue_name']

@pytest.mark.parametrize('field,value',[
    ('LOCATION','Main Library Meeting Room'),('GEO',(28,-81)),
    ('SUMMARY','Researching Virtual Worlds'),('URL','https://example.org/event/456'),
    ('UID','another-calendar-456'),('CATEGORIES','Author talks'),
    ('DESCRIPTION','Join us online at https://example.org/watch'),
    ('DESCRIPTION','Library Speakers Consortium information, no session link'),
])
def test_remote_requires_all_explicit_facts_without_physical_conflict(field,value):
    e=event();e.pop(field,None);e.add(field,value)
    assert not explicit_libcal_remote(e)
