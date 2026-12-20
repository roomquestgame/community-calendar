"""LiveWhale's public iCalendar contract, preserving declared calendar scope.

https://support.livewhale.com/calendar-onboarding/widgets-and-api/
Only an actual calendar bootstrap supplies the base and widget selectors.
No JavaScript is executed and no publisher/tenant names are special-cased.
"""
import json
import re
from urllib.parse import quote, unquote, urlsplit

from bs4 import BeautifulSoup

FILTERS = frozenset({
    'group', 'exclude_group', 'category', 'exclude_category', 'tag', 'exclude_tag',
    'audience', 'campus', 'location', 'only_starred',
})
PRESENTATION = frozenset({
    'default_view', 'mini_cal_heat_map', 'image_size', 'hide_repeats',
    'show_groups', 'show_locations', 'show_tags', 'month_view_day_limit',
    'use_tag_classes', 'search_all_events_only', 'use_modular_templates',
    'location_char_limit', 'widget_template', 'thumb_width', 'thumb_height',
    'image_width', 'image_height', 'sort_order', 'max', 'modular',
    'disable_timezone',
})


def is_subscription(url):
    try:
        p = urlsplit(url)
        if (p.scheme != 'https' or not p.hostname or p.username or p.password
                or p.port not in (None, 443) or p.query or p.fragment):
            return False
        pieces = p.path.rstrip('/').split('/')
        if pieces[:4] != ['', 'live', 'ical', 'events']:
            return False
        tail = pieces[4:]
        if len(tail) % 2 or len(tail) > 2 * len(FILTERS):
            return False
        keys = tail[::2]
        return (len(set(keys)) == len(keys) and set(keys) <= FILTERS
                and all(_value(unquote(v)) for v in tail[1::2]))
    except (ValueError, TypeError):
        return False


def _value(value):
    return (isinstance(value, str) and 0 < len(value) <= 200
            and value.strip() == value
            and not any(ord(c) < 32 or c in '/\\?#%' for c in value))


def subscription(url, body):
    p = urlsplit(url)
    if p.scheme != 'https' or p.query or p.fragment or len(body) > 3_000_000:
        return None
    soup = BeautifulSoup(body, 'html.parser')
    declarations = []
    for script in soup.find_all('script'):
        if script.get('src') or script.get('type') not in (None, 'text/javascript'):
            continue
        raw = script.get_text()
        match = re.match(r'\s*(?:/\*<!\[CDATA\[\*/\s*)?var livewhale\s*=\s*', raw)
        if not match:
            continue
        try:
            config, _ = json.JSONDecoder().raw_decode(raw[match.end():])
        except (ValueError, RecursionError):
            return None
        declarations.append(config)
    if len(declarations) != 1 or not isinstance(declarations[0], dict):
        return None
    c = declarations[0]
    if (c.get('host') != p.hostname or c.get('liveurl_dir') != '/live'
            or c.get('request') != p.path
            or c.get('has_events_calendar') not in (True, 'true')
            or not isinstance(c.get('calendar'), dict)
            or not isinstance(c['calendar'].get('preload_data'), dict)):
        return None
    args = c.get('calendar_widget_args')
    if not isinstance(args, dict) or set(args) - FILTERS - PRESENTATION:
        return None
    # The actual calendar's navigation and bootstrap must both be present;
    # a copied script fragment in an article is insufficient.
    if not soup.find(id='lw_cal') or not soup.find(id='lw_cal_subscription_menu_template'):
        return None
    endpoint = 'https://' + p.netloc + '/live/ical/events'
    for key in sorted(set(args) & FILTERS):
        values = args[key] if isinstance(args[key], list) else [args[key]]
        if not values or len(values) > 20 or not all(_value(v) for v in values):
            return None
        if any('|' in v for v in values):
            return None
        endpoint += '/' + key + '/' + quote('|'.join(values), safe='')
    return endpoint if is_subscription(endpoint) else None
