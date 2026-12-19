import json

import pytest

from roomquest.sugar_calendar_subscription import subscription

PAGE = 'https://library.example/library-events/'
FEED = 'https://library.example/events/ics/'


def document(target=FEED, *, script_id='sc-feeds-terms-js-extra', extra='', name='sc-feed-url-direct'):
    ui = f'<input name="{name}" readonly="readonly" class="sc-feed" value="{target}">{extra}'
    return f'<script id="{script_id}">var sc_feeds_vars = {json.dumps({"ui": ui})};\n//# sourceURL=sc-feeds-terms-js-extra\n</script>'


def test_publisher_declared_modal_subscription():
    assert subscription(PAGE, document()) == FEED


@pytest.mark.parametrize('target', [
    'https://other.example/events/ics/',
    'http://library.example/events/ics/',
    'https://library.example/events/ics/?event_id=12',
    'https://library.example/events/ics/#event',
    'https://library.example/events/story/ics/',
    'https://user:password@library.example/events/ics/',
    'javascript:alert(1)',
])
def test_rejects_unsafe_or_noncollection_destinations(target):
    assert subscription(PAGE, document(target)) is None


def test_requires_one_direct_readonly_input_and_one_marked_script():
    assert subscription(PAGE, document() + document()) is None
    assert subscription(PAGE, document(script_id='other-script')) is None
    assert subscription(PAGE, document(name='sc-feed-url-download')) is None
    assert subscription(PAGE, document().replace('readonly=', 'data-readonly=')) is None
    assert subscription(PAGE, document(extra=f'<input name="sc-feed-url-direct" readonly class="sc-feed" value="{FEED}">')) is None


def test_never_evaluates_scripts_or_broadens_filtered_page():
    assert subscription(PAGE + '?category=kids', document()) is None
    assert subscription('https://library.example/events/category/kids/', document()) is None
    assert subscription('https://library.example/events/book-club/', document()) is None
    assert subscription(PAGE, document().replace('var sc_feeds_vars =', 'window.sc_feeds_vars =')) is None
    assert subscription(PAGE, document().replace('};', '}; alert(1);')) is None
    assert subscription(PAGE, document().replace('"ui":', '"ui":bad(),"unused":')) is None
