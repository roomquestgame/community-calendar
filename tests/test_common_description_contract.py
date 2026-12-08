"""Shared description bounds and same-occurrence HTML alternative."""
from datetime import datetime, timedelta, timezone
from icalendar import Calendar, Event
import pytest
from roomquest.event_description import description, calendar_description
from roomquest.ics_adapter import parse

@pytest.mark.parametrize("n", [0, 600, 2000, 2001, 12000, 12001])
def test_shared_bound_after_sanitizing(n):
    assert description("<nav>menu</nav><p>" + "🎵" * n + "</p>") == "🎵" * min(n, 12000)

def event(primary, alternate, fmt="text/html"):
    e = Event()
    e.add("uid", "same-event")
    e.add("summary", "Workshop")
    e.add("dtstart", datetime.now(timezone.utc) + timedelta(days=2))
    e.add("location", "Workshop hall")
    e.add("geo", (37.5, -78.4))
    e.add("url", "https://publisher.example/event/one")
    if primary is not None:
        e.add("description", primary)
    if alternate is not None:
        e.add("x-alt-desc", alternate, parameters={"FMTTYPE": fmt})
    return e

@pytest.mark.parametrize("primary", [None, "Workshop", "https://publisher.example/event/one", "Bring tools."])
def test_alternate_is_same_occurrence_authentic_prose(primary):
    e = event(primary, "<p>Bring tools. Learn practical woodworking skills.</p>")
    assert calendar_description(e, "Workshop") == "Bring tools. Learn practical woodworking skills."

def test_conflicting_or_non_html_alternate_preserves_primary():
    assert calendar_description(event("Bring tools.", "<p>Different subject.</p>"), "Workshop") == "Bring tools."
    assert calendar_description(event("", "Different subject.", "text/plain"), "Workshop") == ""

def test_ordinary_ics_sanitizes_before_bounding_and_preserves_identity():
    e = event("<nav>" + "x" * 13000 + "</nav><p>" + "y" * 3000 + "</p>", None)
    cal = Calendar()
    cal.add("version", "2.0")
    cal.add_component(e)
    row, = parse(cal.to_ical().decode(), {"source_key": "fixture", "url": "https://publisher.example/calendar.ics"})
    assert row["description"] == "y" * 3000
    assert row["id"] == "same-event"
    assert row["event_url"] == "https://publisher.example/event/one"

@pytest.mark.parametrize("legacy, dedicated", [(True, False), (False, False), (True, True), (False, True)])
def test_every_shared_parser_mode_prefers_richest_compatible_occurrence_text(legacy, dedicated):
    e = event("Build a tiny garden…", "<p>Build a tiny garden with native plants.</p>")
    e.add("styled-description", "<p>Build a tiny garden with native plants. Seeds are provided.</p>",
          parameters={"VALUE": "TEXT", "FMTTYPE": "text/html"})
    cal = Calendar()
    cal.add("version", "2.0")
    cal.add_component(e)
    row, = parse(cal.to_ical().decode(), {"source_key":"fixture", "url":"https://publisher.example/calendar.ics"},
                 legacy=legacy, include_description=dedicated)
    assert row["description"] == "Build a tiny garden with native plants. Seeds are provided."
    assert row["id"] == "same-event"


def test_external_alternate_and_conflicting_language_are_excluded_and_specialist_link_is_preserved():
    e = event(None, None)
    raw = "https://publisher.example/calendar.aspx?EID=930"
    e.add("description", raw, parameters={"LANGUAGE":"en"})
    e.add("styled-description", "https://other.example/page", parameters={"VALUE":"URI","FMTTYPE":"text/html"})
    e.add("x-alt-desc", "<p>Texte du programme</p>", parameters={"LANGUAGE":"fr","FMTTYPE":"text/html"})
    assert calendar_description(e, "Workshop") == ""
    e.add("x-alt-desc", "<p>Program details.</p>", parameters={"FMTTYPE":"text/html"})
    assert calendar_description(e, "Workshop") == "Program details."
    assert calendar_description(e, "Workshop", preserve_primary=True) == raw


def test_recurrence_overrides_keep_their_own_alternative():
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)
    series = event("Workshop", "<p>First session for children.</p>")
    override = event("Workshop", "<p>Second session for adults.</p>")
    for item, when in ((series,start), (override,start+timedelta(days=1))):
        del item["dtstart"]
        item.add("dtstart", when)
    series.add("rrule", {"freq":"daily","count":2})
    override.add("recurrence-id",start+timedelta(days=1))
    cal = Calendar()
    cal.add("version","2.0")
    cal.add_component(series)
    cal.add_component(override)
    rows = parse(cal.to_ical().decode(), {"url":"https://publisher.example/calendar.ics","source_key":"fixture"})
    assert [(r["starts_at"],r["description"]) for r in sorted(rows,key=lambda x:x["starts_at"])] == [
        (start.isoformat(),"First session for children."),((start+timedelta(days=1)).isoformat(),"Second session for adults.")]


def test_distinct_alternatives_without_an_unambiguous_expansion_preserve_the_feed_lead():
    e = event("Workshop", "<p>Teen craft session in room one.</p>")
    e.add("x-alt-desc", "<p>Adult crafts in room two.</p>", parameters={"FMTTYPE": "text/html"})
    assert calendar_description(e, "Workshop") == "Workshop"
