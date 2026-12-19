"""Read Sugar Calendar's publisher-rendered subscription modal as data.

This only discovers a candidate; ordinary robots, transport and complete ICS
validation still determine whether it becomes a registered calendar.
"""
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.parts = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            values = dict(attrs)
            self.active = values.get('id') == 'sc-feeds-terms-js-extra' and not values.get('src')
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.active:
            self.scripts.append(''.join(self.parts))
            self.active = False


class _DirectFeed(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'input' and values.get('name') == 'sc-feed-url-direct':
            if 'readonly' in values and 'sc-feed' in values.get('class', '').split():
                self.values.append(values.get('value', ''))


def subscription(page_url, body):
    """Return one same-origin full subscription explicitly declared by the UI."""
    if not isinstance(body, str) or len(body) > 3_000_000:
        return None
    try:
        page = urlsplit(page_url)
        # A category, date or search view cannot establish publisher-wide scope.
        if (page.scheme != 'https' or not page.hostname or page.username or page.password
                or page.query or page.fragment
                or page.path.strip('/') not in ('events', 'events-list', 'library-events',
                                               'calendar', 'events-calendar')):
            return None
        scripts = _Scripts()
        scripts.feed(body)
        if len(scripts.scripts) != 1:
            return None
        match = re.fullmatch(r'\s*var\s+sc_feeds_vars\s*=\s*(\{.*\})\s*;\s*'
                             r'(?://# sourceURL=sc-feeds-terms-js-extra\s*)?',
                             scripts.scripts[0], re.S)
        if not match:
            return None
        config = json.loads(match[1])
        if not isinstance(config, dict) or set(config) != {'ui'} or not isinstance(config['ui'], str):
            return None
        ui = _DirectFeed()
        ui.feed(config['ui'])
        if len(ui.values) != 1:
            return None
        target = ui.values[0]
        parsed = urlsplit(target)
        if (parsed.scheme != 'https' or parsed.netloc != page.netloc
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not re.fullmatch(r'/[A-Za-z0-9_-]+/ics/', parsed.path)):
            return None
        return target
    except (ValueError, TypeError):
        return None
