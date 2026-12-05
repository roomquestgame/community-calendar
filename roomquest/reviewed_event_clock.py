"""Organizer-confirmed starts for specific date-only occurrences.

The calling collector supplies a current, scheduled occurrence. The review is
bound to its provider ID, source owner, title, local date, full venue and
publisher description. A changed schedule in prose also invalidates the review.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo


# The organizer lists onsite registration at 8 and the first round at 9.
# The last round's start is not a tournament end time.
_REVIEWED_STARTS = {
    (
        "https://events.patternchess.com/events/11155",
        "nebraskachess",
        "4th Annual Hall of Fame Memorial",
        date(2026, 12, 19),
        "Wyndham Omaha/West Dodge, 655 N 108th Ave, Omaha, NE 68154, USA",
        "Location: Wyndham Omaha/West Dodge, 655 N 108th Ave, Omaha, NE 68154, USA. "
        "The last Nebraska CCC event of the year.",
    ): (
        datetime(2026, 12, 19, 9, tzinfo=ZoneInfo("America/Chicago")),
        "https://www.kingregistration.com/event/4THHOFMemorial",
    ),
}


def confirmed_start(event_url: str, title: str, local_date: date, venue_address: str,
                    *, source_owner: str, status: str,
                    source_description: str) -> tuple[datetime, str] | None:
    """Return a reviewed start and its organizer citation for a live occurrence."""
    if status != "scheduled" or not isinstance(source_description, str):
        return None
    description = " ".join(source_description.split())
    return _REVIEWED_STARTS.get((event_url, source_owner, title, local_date, venue_address, description))
