from datetime import datetime, timedelta, timezone

import pytest
from icalendar import Calendar, Event

from roomquest.ical_venue_address import meeting_location_block
from roomquest.ics_adapter import parse
from roomquest.registration_formats import source_key


NAME = 'Institute of Advanced Learning & Research'
STREET = '150 Slayton Ave, Room 206'
CITY = 'Danville, VA 24540'
BLOCK = ('<h3 class="subhead2"><strong>Meeting Location:</strong></h3><p><br></p>'
         '<h3><strong>Institute of Advanced Learning &amp; Research<br>'
         + STREET + '<br>' + CITY + '</strong></h3>')
REPEAT = ' - ' + NAME + ' ' + STREET + ' Danville VA 24540'


def test_full_location_is_read_through_registered_ics_parser_before_display_truncation():
    feed = 'https://county.example.org/common/modules/iCalendar/iCalendar.aspx?catID=14'
    event, calendar = Event(), Calendar()
    event.add('uid', 'meeting-123')
    event.add('summary', 'Regional meeting')
    event.add('dtstart', datetime.now(timezone.utc) + timedelta(days=2))
    event.add('location', BLOCK + REPEAT)
    calendar.add_component(event)
    row, = parse(calendar.to_ical().decode(), {'url': feed, 'source_key': source_key(feed)}, legacy=True)
    assert row['id'] == 'meeting-123'
    assert (row['venue_name'], row['venue_address'], row['venue_city']) == (
        NAME + ', Room 206', '150 Slayton Ave, Danville, VA 24540', 'Danville')
    assert row['lat'] is None and row['lng'] is None


@pytest.mark.parametrize('value', [
    BLOCK + REPEAT.replace('206', '209'),
    BLOCK.replace('Meeting Location:', 'Ticket pickup:'),
    BLOCK.replace('150 Slayton Ave', 'Post Office Box 150'),
    BLOCK.replace('150 Slayton Ave', '150 Slayton Ave / 61 Cedar St'),
    BLOCK.replace('24540', ''), BLOCK.replace('Research', 'Virtual'),
    BLOCK.replace('Research', 'Research<a href="#elsewhere">more</a>'),
    BLOCK + '<p>Meet instead at a different building.</p>',
])
def test_ambiguous_and_nonphysical_blocks_leave_standard_location_processing_in_place(value):
    assert meeting_location_block(value) is None
