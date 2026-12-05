"""Occurrence-scoped evidence from a registered TEC publisher's event body."""

from datetime import datetime
import re
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from roomquest.venue_resolver import words


# A definitive notice about this occurrence. Conditional weather policies,
# registration cancellations and references to last week's class do not qualify.
CANCELLED = re.compile(
    r"^(?:please (?:be advised|note) (?:that )?)?this (?:event|class|program|workshop|session|meeting)"
    r" (?:has been|is) cancell?ed[.!](?:\s|$)", re.I)
CONFLICT = re.compile(r"\b(?:cancelled|canceled|postponed|outside|online|livestream|"
                      r"at home|from home|meet elsewhere|take[- ]home|via (?:video|phone)|"
                      r"pick[- ]?up|field trip|off[- ]?site|instead of)\b", re.I)
# Preserve punctuation-separated program initialisms (S.T.E.A.M.).
INITIALS = re.compile(r"\b(?:[A-Za-z]\.){2,}[A-Za-z]?\b")
MONTH_DAY = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
                       r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
                       r"nov(?:ember)?|dec(?:ember)?) (\d{1,2})(?:st|nd|rd|th)?"
                       r"(?: (\d{4}))?\b")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def cancelled(narrative, title, poster):
    if re.search(r"\b(?:rescheduled|reinstated|going ahead|will (?:still )?(?:take place|go ahead))\b",
                 narrative, re.I):
        return False
    if CANCELLED.match(" ".join(narrative.split())):
        return True
    if not poster:
        return False
    label, title = program_words(poster[1]), program_words(title)
    return bool(title and any(label in (f"{title} {status}", f"{status} {title}")
                              for status in ("canceled", "cancelled")))


def labels(item, event_url):
    """Only custom ALT on a first-party WordPress upload in the event body."""
    raw = item.get("description")
    categories = item.get("categories") or []
    if not isinstance(raw, str) or len(raw) > 100_000 or "<img" not in raw.lower():
        return None
    origin = urlsplit(event_url)
    soup = BeautifulSoup(raw, "html.parser")
    for node in soup.select("nav, aside, footer, script, style, template, noscript, .sharedaddy, .navigation"):
        node.decompose()
    images = soup.find_all("img", limit=6)
    if len(images) > 5 or not isinstance(categories, list):
        return None
    alts = set()
    for image in images:
        src, alt = image.get("src"), image.get("alt")
        if not isinstance(src, str) or not isinstance(alt, str) or not 1 <= len(alt.strip()) <= 180:
            continue
        try:
            url = urlsplit(urljoin(event_url, src))
        except ValueError:
            continue
        if (url.scheme == origin.scheme and url.netloc == origin.netloc
                and "/wp-content/uploads/" in url.path):
            alts.add(alt.strip())
    if len(alts) == 1:
        return (frozenset(words(c.get("name")) for c in categories if isinstance(c, dict)),
                next(iter(alts)), raw)
    return None


def program_words(label):
    return words(INITIALS.sub(lambda match: match.group().replace(".", ""), label))


def has_other_location(row, branch, name):
    text = " ".join((row["title"], row.get("description") or ""))
    if CONFLICT.search(text):
        return True
    variants = {words(name), branch + " branch library", branch + " library", branch + " branch"}
    same = "(?:" + "|".join(re.escape(v) for v in sorted(variants, key=len, reverse=True)) + ")"
    # Keep address numbers distinguishable from event times during matching.
    raw = re.sub(r"\b(?:call|contact) (?:us )?at\s+(?=[+\d(])", "", text, flags=re.I)
    raw = re.sub(r"\bat\s+\d{1,2}(?::\d{2}\b|\s*[ap]\.?m\.?(?=\W|$))", "", raw, flags=re.I)
    text = re.sub(r"\baimed at\b", "", words(raw.replace("@", " at ")))
    text = re.sub(r"\b(?:at|inside|held in|meets? in|join us in|takes? place in) (?:the )?" + same + r"\b", "", text)
    return bool(re.search(r"\b(?:at|inside|held in|meets? in|join us in|takes? place in|venue|location|hosted by)\b", text))


def matching_place(row, evidence, places, branch_label):
    if not evidence or row["collector_event_content_v1"]["facts"].get("venue_name"):
        return None
    categories, label, _ = evidence
    candidates = [p for p in places if branch_label(p[0]) in categories]
    if len(candidates) != 1:
        return None
    place = candidates[0]
    branch = branch_label(place[0])
    if not branch or has_other_location(row, branch, place[0]):
        return None
    poster = program_words(label)
    title = program_words(row["title"])
    if not title or not re.search(r"\b" + re.escape(branch) + r"\b", poster):
        return None
    # Only a labeled poster for THIS event, distinct from sponsor/branch logos.
    if poster.startswith(branch + " "):
        program = poster[len(branch) + 1:]
    elif poster.endswith(" " + branch):
        program = poster[:-len(branch) - 1]
    else:
        return None
    if program == title:
        return place
    date = MONTH_DAY.search(program)
    if not date:
        return None
    try:
        facts = row["collector_event_content_v1"]["facts"]
        start = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00")).astimezone(
            ZoneInfo(facts["source_timezone"]))
    except (KeyError, ValueError, TypeError):
        return None
    if (start.month != MONTHS.index(date[1][:3]) + 1 or start.day != int(date[2])
            or date[3] is not None and start.year != int(date[3])):
        return None
    program = " ".join((program[:date.start()] + " " + program[date.end():]).split())
    # A dated event poster can use a verb in place of the title's gerund.
    if program == title:
        return place
    title_parts, poster_parts = title.split(), program.split()
    if len(title_parts) < 2 or len(title_parts) != len(poster_parts):
        return None
    paired = list(zip(title_parts, poster_parts))
    return place if (any(a == b for a, b in paired) and all(
        a == b or (len(a) > 5 and a.endswith("ing") and b in (a[:-3], a[:-3] + "e"))
        for a, b in paired)) else None
