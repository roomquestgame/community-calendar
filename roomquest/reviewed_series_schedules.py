"""Organizer-reviewed exceptions for an identified, finite edition of a series.

An entry binds the feed, publisher ID, title, venue and opening date. A series
can recur at the same venue in another year without inheriting these dates.
The original listing remains the source for its description, media and venue.
"""
from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class EndExtension:
    published_end: date
    verified_end: date
    published_clock: str
    evidence: str


@dataclass(frozen=True)
class DatedSession:
    title: str
    evidence: str
    audience: str


@dataclass(frozen=True)
class SeriesSchedule:
    closed: frozenset[date]
    closure_evidence: str
    # An extension only replaces the particular end and clock we reviewed.
    # New publisher bounds or hours require their own review.
    extension: EndExtension | None = None
    sessions: dict[date, DatedSession] = field(default_factory=dict)


_VIRGINIA = 'https://www.virginia.org/event/rss/'
SCHEDULES = {
    (_VIRGINIA, '37680', '"Give Me Liberty: Virginia & the Forging of a Nation" Special Exhibition',
     'American Revolution Museum at Yorktown', date(2026, 7, 1)): SeriesSchedule(
        closed=frozenset((date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1))),
        closure_evidence='https://www.jyfmuseums.org/visit/tickets',
        extension=EndExtension(date(2027, 1, 27), date(2027, 1, 31), '9:00 AM to 5:00 PM',
                               'https://www.jyfmuseums.org/events/special-exhibits/give-me-liberty'),
    ),
    (_VIRGINIA, '42494', 'Dominion Energy GardenFest of Lights', 'Lewis Ginter Botanical Garden',
     date(2026, 11, 23)): SeriesSchedule(
        closed=frozenset((date(2026, 11, 26), date(2026, 12, 24), date(2026, 12, 25))),
        closure_evidence=('https://www.lewisginter.org/visit/events/dominion-gardenfest-of-lights/'
                          'tips-for-visiting-dominion-gardenfest-of-lights/'),
        sessions={
            # lewisginter.org/event/member-nights-at-dominion-gardenfest-of-lights-2/
            # says 18+, but lewisginter.org/visit/events/calendar/ says 21+.
            # The ticket for this exact evening offers only adult admission.
            date(2026, 12, 30): DatedSession(
                'GardenFest for Grownups (adults only)', 'https://my.lewisginter.org/6746/6788',
                'Adults only. Confirm the minimum age with the garden before booking.'),
        },
    ),
}
